import json

from eval import check_results, metrics
from eval.report import render_results_md, result_filename


def fake_result(model="m:1", pv="v1"):
    s = metrics.summarize(["significant", "noise"], ["significant", "noise"])
    return {
        "model": model, "prompt_version": pv, "ollama_version": "x", "split": "heldout", "runs": 3, "n": 2,
        "generated_at": "2026-01-01T00:00:00Z", "dataset_sha256": "a" * 64, "agreement": 1.0, "judge_failures": 0,
        "judge": s, "baselines": {"always_significant": s, "ratio_threshold": {**s, "threshold": 0.2}, "normalize_flag_any": s},
        "per_category": {"x": s["confusion"]},
    }


def write(tmp_path, result):
    name = result_filename(result["model"], result["prompt_version"])
    (tmp_path / name).write_text(json.dumps(result))
    return name


def test_consistent_results_pass(tmp_path):
    write(tmp_path, fake_result())
    from eval.report import load_results

    md = tmp_path / "RESULTS.md"
    md.write_text(render_results_md(load_results(tmp_path)))
    assert check_results.check(md, tmp_path) == []


def test_doctored_results_md_fails(tmp_path):
    write(tmp_path, fake_result())
    from eval.report import load_results

    md = tmp_path / "RESULTS.md"
    good = render_results_md(load_results(tmp_path))
    md.write_text(good + "\n## invented-model:99b (prompt v1)\n\nPrecision 0.99\n")
    problems = check_results.check(md, tmp_path)
    assert any("invented-model:99b" in p for p in problems)


def test_unlisted_results_json_fails(tmp_path):
    write(tmp_path, fake_result())
    md = tmp_path / "RESULTS.md"
    md.write_text("# Evaluation results\n\nnothing\n")
    assert any("not listed" in p for p in check_results.check(md, tmp_path))


def test_committed_results_are_consistent():
    assert check_results.check() == []


def test_empty_state_renders_honestly():
    assert "No results have been committed yet" in render_results_md([])
