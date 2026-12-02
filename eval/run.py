"""Run the real judge over the labeled diffs.

    python -m eval.run --model llama3.1:8b --split heldout --runs 3

Needs a reachable Ollama with the model pulled. If not, it exits with a message and writes nothing.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from watcher.judge import PROMPT_VERSION, Judge, JudgeUnavailable, OllamaJudge
from watcher.pages import classify

from . import metrics
from .report import RESULTS_DIR, RESULTS_MD, result_filename, write_results_md
from .schema import DATA_PATH, load, validate_dataset


def featurize(row: dict) -> dict:
    """Same normalization and pre-filter as production."""
    cls = classify(row["before"], row["after"])
    if cls is None:
        return {"status": "prefiltered", "ratio": 0.0, "diff": "", "note": "identical"}
    return {"status": cls.status, "ratio": cls.ratio, "diff": cls.diff, "note": cls.reason or ""}


def judge_rows(rows: list[dict], judge: Judge, runs: int) -> dict[str, Any]:
    """Returns per-run predictions plus reasons. Prefiltered rows never reach the judge."""
    all_runs: list[list[str]] = []
    reasons: list[list[str]] = []
    failures = 0
    feats = [featurize(r) for r in rows]
    for _ in range(runs):
        preds, rs = [], []
        for row, f in zip(rows, feats):
            if f["status"] == "prefiltered":
                preds.append("noise")
                rs.append(f"[pre-filtered] {f['note']}")
                continue
            res = judge.judge(row["goal"], f["diff"])
            if res.verdict is None:
                failures += 1
                preds.append("noise")
                rs.append(f"[judge failed: {res.error}]")
            else:
                preds.append(res.verdict.label)
                rs.append(res.verdict.reason)
        all_runs.append(preds)
        reasons.append(rs)
    return {"runs": all_runs, "reasons": reasons, "failures": failures, "feats": feats}


def evaluate(rows: list[dict], dev_rows: list[dict], judge: Judge, runs: int) -> dict[str, Any]:
    labels = [r["label"] for r in rows]
    out = judge_rows(rows, judge, runs)
    final = [metrics.majority([run[i] for run in out["runs"]]) for i in range(len(rows))]
    feat_rows = [{"ratio": f["ratio"], "status": f["status"], "label": r["label"]} for f, r in zip(out["feats"], rows)]
    dev_feat = [{"ratio": f["ratio"], "label": r["label"]} for r, f in zip(dev_rows, (featurize(x) for x in dev_rows))]
    threshold = metrics.tune_threshold(dev_feat)  # dev rows only
    return {
        "n": len(rows),
        "agreement": metrics.agreement(out["runs"]),
        "judge_failures": out["failures"],
        "judge": metrics.summarize(labels, final),
        "baselines": {
            "always_significant": metrics.summarize(labels, metrics.baseline_always(feat_rows)),
            "ratio_threshold": {
                **metrics.summarize(labels, metrics.baseline_ratio(feat_rows, threshold)),
                "threshold": threshold,
            },
            "normalize_flag_any": metrics.summarize(labels, metrics.baseline_normalized_any(feat_rows)),
        },
        "per_category": metrics.per_category([r["category"] for r in rows], labels, final),
        "_final": final,
        "_reasons": out["reasons"][0],
    }


def preflight(host: str, model: str) -> str | None:
    try:
        import ollama

        names = [m["model"] for m in ollama.Client(host=host, timeout=5).list()["models"]]
    except Exception as exc:
        return (
            f"Cannot reach Ollama at {host} ({type(exc).__name__}). Start it with `ollama serve`, "
            f"then `ollama pull {model}`. No results were written."
        )
    if model not in names and f"{model}:latest" not in names:
        return f"Model {model!r} is not pulled. Run `ollama pull {model}`. No results were written."
    return None


def ollama_version(host: str) -> str:
    try:
        import httpx

        return str(httpx.get(host.rstrip("/") + "/api/version", timeout=5).json().get("version", "unknown"))
    except Exception:
        return "unknown"


def main(
    argv: list[str] | None = None,
    *,
    judge: Judge | None = None,
    results_dir: Path = RESULTS_DIR,
    md_path: Path = RESULTS_MD,
    data_path: Path = DATA_PATH,
) -> int:
    p = argparse.ArgumentParser(prog="python -m eval.run")
    p.add_argument("--model", required=True)
    p.add_argument("--split", choices=["heldout", "dev", "all"], default="heldout")
    p.add_argument("--runs", type=int, default=3)
    p.add_argument("--spot-check", action="store_true", help="print reasons next to labels")
    p.add_argument("--force", action="store_true", help="overwrite an existing held-out result")
    p.add_argument("--host", default=os.environ.get("OLLAMA_HOST", "http://127.0.0.1:11434"))
    args = p.parse_args(argv)
    if args.runs < 1:
        print("--runs must be at least 1")
        return 2

    records = load(data_path)
    errs = validate_dataset(records)
    if errs:
        print("dataset invalid:\n" + "\n".join(errs))
        return 2
    dev = [r for r in records if r["split"] == "dev"]
    rows = records if args.split == "all" else [r for r in records if r["split"] == args.split]

    stub = judge is not None
    if judge is None:
        problem = preflight(args.host, args.model)
        if problem:
            print(problem)
            return 2
        judge = OllamaJudge(args.host, args.model, PROMPT_VERSION)
    pv = judge.prompt_version
    out_path = results_dir / result_filename(args.model, pv, args.split)
    if args.split == "heldout" and out_path.exists() and not args.force:
        print(f"{out_path.name} already exists: the held-out split runs once per prompt version. Use --force to override.")
        return 2

    try:
        res = evaluate(rows, dev, judge, args.runs)
    except JudgeUnavailable as exc:
        print(f"Ollama became unavailable during the run ({exc}). No results were written.")
        return 2

    if args.spot_check:
        for r, pred, why in zip(rows, res["_final"], res["_reasons"]):
            flag = "ok " if pred == r["label"] else "BAD"
            print(f"[{flag}] {r['id']} {r['category']:<20} label={r['label']:<11} judge={pred:<11} | {why}")
    final, reasons = res.pop("_final"), res.pop("_reasons")
    del final, reasons
    result = {
        "model": args.model,
        "prompt_version": pv,
        "ollama_version": "n/a (stub judge)" if stub else ollama_version(args.host),
        "split": args.split,
        "runs": args.runs,
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "dataset_sha256": hashlib.sha256(data_path.read_bytes()).hexdigest(),
        **res,
    }
    results_dir.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(result, indent=2, sort_keys=True), encoding="utf-8")
    write_results_md(results_dir, md_path)
    j = result["judge"]
    print(
        f"{args.model} ({pv}) on {args.split}, n={result['n']}: precision {j['precision']:.3f}, "
        f"recall {j['recall']:.3f}, F1 {j['f1']:.3f}, false-alert rate {j['false_alert_rate']:.3f}; "
        f"wrote {out_path}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
