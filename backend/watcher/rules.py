"""Alert rules: a pure, deterministic function of (change, rules), plus webhook signing."""
from __future__ import annotations

import hashlib
import hmac
import json
import math
import re
from typing import Any, Iterable

_NUM = re.compile(r"\d+(?:,\d{3})*(?:\.\d+)?")


def split_diff(diff: str) -> tuple[str, str]:
    """Return (added_text, removed_text) from a unified diff."""
    added: list[str] = []
    removed: list[str] = []
    for line in diff.splitlines():
        if line in ("--- before", "+++ after") or line.startswith("@@"):
            continue
        if line.startswith("+"):
            added.append(line[1:])
        elif line.startswith("-"):
            removed.append(line[1:])
    return "\n".join(added), "\n".join(removed)


def _numbers(text: str) -> list[float]:
    return [float(m.replace(",", "")) for m in _NUM.findall(text)]


def max_numeric_change(removed: str, added: str) -> float:
    """Largest percentage change between positionally paired numbers."""
    best = 0.0
    for a, b in zip(_numbers(removed), _numbers(added)):
        if a == b:
            continue
        pct = math.inf if a == 0 else abs(b - a) / abs(a) * 100.0
        best = max(best, pct)
    return best


def rule_from_row(row: Any) -> dict:
    return {
        "id": row["id"],
        "name": row["name"],
        "source_id": row["source_id"],
        "label": row["label"],
        "min_confidence": row["min_confidence"],
        "include": json.loads(row["include_json"]),
        "exclude": json.loads(row["exclude_json"]),
        "numeric_pct": row["numeric_pct"],
        "hybrid": bool(row["hybrid"]),
        "webhook_url": row["webhook_url"],
        "enabled": bool(row["enabled"]),
    }


def evaluate(change: dict, rules: Iterable[dict]) -> list[dict]:
    """Return [{rule_id, reason}] for every rule that fires. No I/O, no randomness."""
    added, removed = split_diff(change.get("diff") or "")
    low = added.lower()
    label = change.get("label")
    conf = change.get("confidence")
    judged = label is not None and conf is not None
    matches: list[dict] = []
    for rule in sorted(rules, key=lambda r: r["id"]):
        if not rule.get("enabled", True):
            continue
        sid = rule.get("source_id")
        if sid is not None and sid != change.get("source_id"):
            continue
        include = [k for k in rule.get("include", []) if k]
        exclude = [k for k in rule.get("exclude", []) if k]
        if any(k.lower() in low for k in exclude):
            continue
        hits = [k for k in include if k.lower() in low]
        pct = rule.get("numeric_pct")
        num = max_numeric_change(removed, added) if pct is not None else 0.0
        num_hit = pct is not None and num > 0 and num >= pct
        wanted = rule.get("label", "any")
        min_conf = rule.get("min_confidence", 0.0) or 0.0
        if judged:
            judge_ok = (wanted == "any" or label == wanted) and conf >= min_conf
        else:
            judge_ok = wanted == "any" and min_conf <= 0
        name = f"rule #{rule['id']} '{rule.get('name', '')}'"
        judge_part = f"judge said {label} at {conf:.2f}" if judged else "change not judged yet"
        if rule.get("hybrid"):
            det_hit = bool(hits) or num_hit
            if judge_ok:
                matches.append({"rule_id": rule["id"], "reason": f"{name} fired: {judge_part}"})
            elif det_hit:
                why = []
                if hits:
                    why.append("keyword " + ", ".join(repr(h) for h in hits))
                if num_hit:
                    why.append(f"numeric change {num:.0f}% >= {pct:g}%")
                matches.append(
                    {
                        "rule_id": rule["id"],
                        "reason": f"{name} fired in hybrid mode on {' and '.join(why)} ({judge_part})",
                    }
                )
            continue
        if not judge_ok:
            continue
        if include and not hits:
            continue
        if pct is not None and not num_hit:
            continue
        parts = [judge_part]
        if hits:
            parts.append("keywords " + ", ".join(repr(h) for h in hits))
        if num_hit:
            parts.append(f"numeric change {num:.0f}%")
        matches.append({"rule_id": rule["id"], "reason": f"{name} fired: " + "; ".join(parts)})
    return matches


def count_min_confidence_alerts(points: Iterable[dict], threshold: float) -> int:
    """Alerts a `label=significant, min_confidence=threshold` rule would raise on judged points.

    The dashboard has the same function in web/lib/threshold.ts; both are tested against
    shared/threshold_vectors.json so they cannot drift.
    """
    return sum(
        1
        for p in points
        if p.get("status") == "judged"
        and p.get("label") == "significant"
        and p.get("confidence") is not None
        and p["confidence"] >= threshold
    )


def sign_payload(secret: str, body: bytes) -> str:
    return "sha256=" + hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()


def verify_signature(secret: str, body: bytes, header: str) -> bool:
    return hmac.compare_digest(sign_payload(secret, body), header)
