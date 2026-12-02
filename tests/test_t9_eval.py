import json
import math

import pytest

from eval import metrics, run as eval_run, schema
from eval.report import result_filename
from helpers import FakeJudge
from watcher.judge import JudgeResult, Verdict


def test_confusion_and_prf_hand_computed():
    labels = ["significant"] * 3 + ["noise"] * 4
    preds = ["significant", "significant", "noise", "significant", "noise", "noise", "noise"]
    c = metrics.confusion(labels, preds)
    assert c == {"tp": 2, "fp": 1, "fn": 1, "tn": 3}
    m = metrics.prf(c)
    assert m["precision"] == pytest.approx(2 / 3) and m["recall"] == pytest.approx(2 / 3)
    assert m["f1"] == pytest.approx(2 / 3)
    assert metrics.false_alert_rate(c) == pytest.approx(0.25)


def test_prf_handles_zero_division():
    assert metrics.prf({"tp": 0, "fp": 0, "fn": 0, "tn": 5}) == {"precision": 0.0, "recall": 0.0, "f1": 0.0}


def test_wilson_interval_values():
    lo, hi = metrics.wilson(8, 10)
    assert lo == pytest.approx(0.4902, abs=2e-3) and hi == pytest.approx(0.9433, abs=2e-3)
    assert metrics.wilson(0, 0) == (0.0, 1.0)
    lo, hi = metrics.wilson(10, 10)
    assert hi == pytest.approx(1.0) and lo == pytest.approx(0.7225, abs=2e-3)
    lo0, hi0 = metrics.wilson(0, 10)
    assert lo0 == pytest.approx(0.0, abs=1e-9) and hi0 == pytest.approx(0.2775, abs=2e-3)


def test_agreement_calculation():
    runs = [["s", "s", "n"], ["s", "n", "n"], ["s", "s", "n"]]
    assert metrics.agreement(runs) == pytest.approx(2 / 3)
    assert metrics.agreement([["s", "n"]]) == 1.0


def test_majority_vote():
    assert metrics.majority(["significant", "noise", "significant"]) == "significant"
    assert metrics.majority(["noise", "noise", "significant"]) == "noise"


def test_per_category_confusion():
    out = metrics.per_category(["a", "a", "b"], ["significant", "noise", "noise"], ["significant", "significant", "noise"])
    assert out["a"] == {"tp": 1, "fp": 1, "fn": 0, "tn": 0} and out["b"]["tn"] == 1


def test_threshold_tuner_uses_only_rows_it_is_given_and_is_deterministic():
    dev = [
        {"ratio": 0.05, "label": "noise"},
        {"ratio": 0.10, "label": "noise"},
        {"ratio": 0.40, "label": "significant"},
        {"ratio": 0.60, "label": "significant"},
    ]
    t = metrics.tune_threshold(dev)
    assert t == pytest.approx(0.40)
    # adding a heldout-looking row must change the answer only if it is passed in
    assert metrics.tune_threshold(dev) == t
    assert metrics.tune_threshold(dev + [{"ratio": 0.9, "label": "noise"}]) == pytest.approx(0.40)


def test_baselines_on_tiny_fixture():
    rows = [
        {"ratio": 0.0, "status": "prefiltered", "label": "noise"},
        {"ratio": 0.5, "status": "pending_judge", "label": "significant"},
        {"ratio": 0.1, "status": "pending_judge", "label": "noise"},
    ]
    assert metrics.baseline_always(rows) == ["significant"] * 3
    assert metrics.baseline_ratio(rows, 0.3) == ["noise", "significant", "noise"]
    assert metrics.baseline_normalized_any(rows) == ["noise", "significant", "significant"]


def test_harness_tunes_threshold_on_dev_rows_only(monkeypatch):
    seen = []
    real = metrics.tune_threshold
    monkeypatch.setattr(metrics, "tune_threshold", lambda rows: (seen.append(len(rows)), real(rows))[1])
    records = schema.load()
    dev = [r for r in records if r["split"] == "dev"]
    held = [r for r in records if r["split"] == "heldout"]
    eval_run.evaluate(held, dev, FakeJudge(), 1)
    assert seen == [10]


class StubJudge:
    """Offline stand-in: significant when the diff touches a digit or a negation."""

    model = "stub-model"
    prompt_version = "v1"

    def judge(self, goal, diff):
        sig = any(ch.isdigit() for ch in diff) or " not " in diff
        v = Verdict(label="significant" if sig else "noise", reason="stub", confidence=0.8)
        return JudgeResult(v, v.model_dump_json(), self.model, self.prompt_version)


def test_harness_end_to_end_offline(tmp_path, capsys):
    md = tmp_path / "RESULTS.md"
    code = eval_run.main(
        ["--model", "stub-model", "--split", "heldout", "--runs", "3", "--spot-check"],
        judge=StubJudge(), results_dir=tmp_path, md_path=md,
    )
    assert code == 0
    out = tmp_path / result_filename("stub-model", "v1")
    data = json.loads(out.read_text())
    assert data["n"] == 40 and data["runs"] == 3 and data["agreement"] == 1.0
    assert set(data["baselines"]) == {"always_significant", "ratio_threshold", "normalize_flag_any"}
    assert all(0 <= v <= 1 for v in data["judge"]["ci"]["precision"])
    assert sum(sum(c.values()) for c in data["per_category"].values()) == 40
    text = md.read_text()
    assert "## stub-model (prompt v1)" in text and "Wilson" in text
    assert "label=" in capsys.readouterr().out  # spot-check output
    # the held-out split runs once per prompt version
    assert eval_run.main(["--model", "stub-model"], judge=StubJudge(), results_dir=tmp_path, md_path=md) == 2


def test_no_ollama_exits_cleanly_and_writes_nothing(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(eval_run, "preflight", lambda host, model: "Cannot reach Ollama. No results were written.")
    code = eval_run.main(["--model", "x"], results_dir=tmp_path, md_path=tmp_path / "R.md")
    assert code == 2 and list(tmp_path.iterdir()) == []
    assert "No results were written" in capsys.readouterr().out


def test_preflight_reports_unreachable_host():
    msg = eval_run.preflight("http://127.0.0.1:9", "nope")
    assert msg and "No results were written" in msg


def test_prefiltered_rows_never_reach_the_judge():
    rows = [r for r in schema.load() if r["id"] in ("d002", "d003", "d007")]  # whitespace, counters, timestamp
    judge = FakeJudge()
    out = eval_run.judge_rows(rows, judge, 1)
    assert judge.calls == [] and out["runs"] == [["noise", "noise", "noise"]]


def test_math_sanity_for_ci_bounds():
    for k, n in [(0, 5), (3, 5), (5, 5)]:
        lo, hi = metrics.wilson(k, n)
        assert 0 <= lo <= k / n <= hi <= 1 and not math.isnan(lo)
