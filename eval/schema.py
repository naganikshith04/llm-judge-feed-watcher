"""Schema and dataset-level checks for eval/data/diffs.jsonl. Run: python -m eval.schema"""
from __future__ import annotations

import json
import sys
from collections import defaultdict
from pathlib import Path

DATA_PATH = Path(__file__).resolve().parent / "data" / "diffs.jsonl"

HARD_CATEGORIES = {
    "price_or_date_typo", "boilerplate_rewrite", "counter_churn", "reordered_items",
    "markup_only", "number_change", "negation_flip",
}
EASY_CATEGORIES = {
    "trivial_typo", "whitespace", "timestamp_churn", "new_content", "content_removal",
    "wording_tweak", "user_correction",
}
CATEGORIES = HARD_CATEGORIES | EASY_CATEGORIES
LABELS = {"significant", "noise"}
SPLITS = {"dev", "heldout", "unassigned"}
SOURCE_TYPES = {"wikipedia", "author_snapshot", "user_correction"}
FIELDS = ("id", "before", "after", "goal", "label", "reason", "category", "split", "source")


def validate_record(rec: object) -> list[str]:
    if not isinstance(rec, dict):
        return ["record is not an object"]
    errs: list[str] = []
    rid = rec.get("id", "?")
    for f in FIELDS:
        if f not in rec:
            errs.append(f"{rid}: missing field {f}")
    if errs:
        return errs
    for f in ("id", "before", "after", "goal", "reason"):
        if not isinstance(rec[f], str):
            errs.append(f"{rid}: {f} must be a string")
    if errs:
        return errs
    if not rec["id"]:
        errs.append("empty id")
    if not rec["after"].strip():
        errs.append(f"{rid}: after is empty")
    if not rec["goal"].strip():
        errs.append(f"{rid}: goal is empty")
    if not rec["reason"].strip():
        errs.append(f"{rid}: reason is empty")
    if rec["label"] not in LABELS:
        errs.append(f"{rid}: bad label {rec['label']!r}")
    if rec["category"] not in CATEGORIES:
        errs.append(f"{rid}: bad category {rec['category']!r}")
    if rec["split"] not in SPLITS:
        errs.append(f"{rid}: bad split {rec['split']!r}")
    src = rec["source"]
    if not isinstance(src, dict) or src.get("type") not in SOURCE_TYPES:
        errs.append(f"{rid}: source.type must be one of {sorted(SOURCE_TYPES)}")
    elif src["type"] == "wikipedia":
        if not isinstance(src.get("old_revid"), int) or not isinstance(src.get("new_revid"), int):
            errs.append(f"{rid}: wikipedia items need integer old_revid and new_revid")
        if not str(src.get("permalink", "")).startswith("https://en.wikipedia.org/"):
            errs.append(f"{rid}: wikipedia items need a permalink")
    return errs


def load(path: Path = DATA_PATH) -> list[dict]:
    rows = []
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if line.strip():
            try:
                rows.append(json.loads(line))
            except ValueError as exc:
                raise ValueError(f"{path.name}:{n}: invalid JSON ({exc})") from exc
    return rows


def goal_flip_groups(records: list[dict]) -> int:
    """Number of (before, after) pairs that appear with two goals and opposite labels."""
    groups: dict[tuple[str, str], dict[str, str]] = defaultdict(dict)
    for r in records:
        groups[(r["before"], r["after"])][r["goal"]] = r["label"]
    return sum(1 for g in groups.values() if len(g) >= 2 and set(g.values()) == LABELS)


def validate_dataset(records: list[dict]) -> list[str]:
    errs: list[str] = []
    for r in records:
        errs += validate_record(r)
    if errs:
        return errs
    ids = [r["id"] for r in records]
    if len(ids) != len(set(ids)):
        errs.append("ids are not unique")
    if len(records) != 50:
        errs.append(f"expected 50 records, found {len(records)}")
    dev = sum(r["split"] == "dev" for r in records)
    held = sum(r["split"] == "heldout" for r in records)
    if (dev, held) != (10, 40):
        errs.append(f"expected split 10 dev / 40 heldout, found {dev}/{held}")
    hard = sum(r["category"] in HARD_CATEGORIES for r in records)
    if hard * 100 < 40 * len(records):
        errs.append(f"hard cases below 40% ({hard}/{len(records)})")
    if goal_flip_groups(records) < 5:
        errs.append("fewer than 5 goal-flip pairs with opposite labels")
    seen: dict[tuple[str, str], str] = {}
    for r in records:
        pair = (r["before"], r["after"])
        if pair in seen and seen[pair] != r["split"]:
            errs.append(f"{r['id']}: same delta appears in both dev and heldout")
        seen[pair] = r["split"]
    return errs


def category_mix(records: list[dict]) -> dict[str, int]:
    mix: dict[str, int] = defaultdict(int)
    for r in records:
        mix[r["category"]] += 1
    return dict(sorted(mix.items()))


def main() -> int:
    records = load()
    errs = validate_dataset(records)
    if errs:
        print("\n".join(errs))
        return 1
    print(f"ok: {len(records)} records; category mix: {category_mix(records)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
