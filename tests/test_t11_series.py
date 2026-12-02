import json
from pathlib import Path

import pytest

from watcher import rules

VECTORS = json.loads((Path(__file__).resolve().parents[1] / "shared" / "threshold_vectors.json").read_text())
CASES = VECTORS["cases"]


@pytest.mark.parametrize("case", CASES, ids=[c["name"] for c in CASES])
def test_counting_matches_shared_vectors(case):
    assert rules.count_min_confidence_alerts(case["points"], case["threshold"]) == case["expected"]


@pytest.mark.parametrize("case", CASES, ids=[c["name"] for c in CASES])
def test_counting_matches_the_rules_engine(case):
    """The chart counter and the backend rules engine must agree for min-confidence rules."""
    rule = {"id": 1, "name": "chart", "source_id": None, "label": "significant",
            "min_confidence": case["threshold"], "include": [], "exclude": [], "numeric_pct": None,
            "hybrid": False, "enabled": True}
    fired = 0
    for p in case["points"]:
        change = {"source_id": 1, "diff": "", "label": p["label"], "confidence": p["confidence"]}
        if p["status"] == "judged" and rules.evaluate(change, [rule]):
            fired += 1
    assert fired == case["expected"]
