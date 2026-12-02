"""Pure metric functions. Positive class is 'significant'."""
from __future__ import annotations

import math
from collections import defaultdict
from typing import Iterable, Sequence

POS = "significant"


def confusion(labels: Sequence[str], preds: Sequence[str]) -> dict[str, int]:
    c = {"tp": 0, "fp": 0, "fn": 0, "tn": 0}
    for y, p in zip(labels, preds):
        if p == POS and y == POS:
            c["tp"] += 1
        elif p == POS:
            c["fp"] += 1
        elif y == POS:
            c["fn"] += 1
        else:
            c["tn"] += 1
    return c


def _div(a: float, b: float) -> float:
    return a / b if b else 0.0


def prf(c: dict[str, int]) -> dict[str, float]:
    p = _div(c["tp"], c["tp"] + c["fp"])
    r = _div(c["tp"], c["tp"] + c["fn"])
    return {"precision": p, "recall": r, "f1": _div(2 * p * r, p + r)}


def false_alert_rate(c: dict[str, int]) -> float:
    return _div(c["fp"], c["fp"] + c["tn"])


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return (0.0, 1.0)
    p = k / n
    denom = 1 + z * z / n
    center = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return (max(0.0, center - half), min(1.0, center + half))


def agreement(runs: Sequence[Sequence[str]]) -> float:
    """Fraction of items on which every run produced the same label. runs[run][item]."""
    if not runs or not runs[0]:
        return 0.0
    n = len(runs[0])
    same = sum(1 for i in range(n) if len({r[i] for r in runs}) == 1)
    return same / n


def majority(preds: Sequence[str]) -> str:
    sig = sum(1 for p in preds if p == POS)
    if sig * 2 > len(preds):
        return POS
    if sig * 2 < len(preds):
        return "noise"
    return preds[0]


def summarize(labels: Sequence[str], preds: Sequence[str]) -> dict:
    c = confusion(labels, preds)
    m = prf(c)
    far = false_alert_rate(c)
    n = len(labels)
    return {
        "n": n,
        "confusion": c,
        **m,
        "false_alert_rate": far,
        "accuracy": _div(c["tp"] + c["tn"], n),
        "ci": {
            "precision": list(wilson(c["tp"], c["tp"] + c["fp"])),
            "recall": list(wilson(c["tp"], c["tp"] + c["fn"])),
            "false_alert_rate": list(wilson(c["fp"], c["fp"] + c["tn"])),
        },
    }


def per_category(categories: Iterable[str], labels: Sequence[str], preds: Sequence[str]) -> dict[str, dict[str, int]]:
    buckets: dict[str, tuple[list[str], list[str]]] = defaultdict(lambda: ([], []))
    for cat, y, p in zip(categories, labels, preds):
        buckets[cat][0].append(y)
        buckets[cat][1].append(p)
    return {cat: confusion(*buckets[cat]) for cat in sorted(buckets)}


def tune_threshold(rows: Sequence[dict]) -> float:
    """Pick the changed-character-ratio threshold with the best F1 on the rows given.

    Callers must pass dev rows only. Ties go to the larger threshold (fewer alerts).
    """
    labels = [r["label"] for r in rows]
    best_t, best_key = 0.0, (-1.0, -1.0)
    for t in sorted({0.0, *[r["ratio"] for r in rows]}):
        preds = [POS if r["ratio"] >= t and r["ratio"] > 0 else "noise" for r in rows]
        key = (prf(confusion(labels, preds))["f1"], t)
        if key > best_key:
            best_key, best_t = key, t
    return best_t


def baseline_always(rows: Sequence[dict]) -> list[str]:
    return [POS for _ in rows]


def baseline_ratio(rows: Sequence[dict], threshold: float) -> list[str]:
    return [POS if r["ratio"] >= threshold and r["ratio"] > 0 else "noise" for r in rows]


def baseline_normalized_any(rows: Sequence[dict]) -> list[str]:
    """Flag any change that survives normalization (status == pending_judge)."""
    return [POS if r["status"] == "pending_judge" else "noise" for r in rows]
