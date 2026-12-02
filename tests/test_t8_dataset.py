import copy

from eval import schema


def test_dataset_is_valid_and_meets_spec():
    records = schema.load()
    assert schema.validate_dataset(records) == []
    assert len(records) == 50
    assert len({r["id"] for r in records}) == 50


def test_split_is_10_dev_40_heldout():
    records = schema.load()
    assert sum(r["split"] == "dev" for r in records) == 10
    assert sum(r["split"] == "heldout" for r in records) == 40


def test_at_least_40_percent_hard_cases():
    records = schema.load()
    hard = sum(r["category"] in schema.HARD_CATEGORIES for r in records)
    assert hard / len(records) >= 0.4
    assert schema.category_mix(records)  # documented mix is derivable


def test_goal_flip_pairs_have_opposite_labels():
    assert schema.goal_flip_groups(schema.load()) >= 5


def test_every_wikipedia_item_has_a_revision_id():
    for r in schema.load():
        if r["source"]["type"] == "wikipedia":
            assert isinstance(r["source"]["old_revid"], int) and isinstance(r["source"]["new_revid"], int)
            assert r["source"]["permalink"].startswith("https://en.wikipedia.org/")


def test_validator_rejects_wikipedia_without_revision_and_bad_fields():
    rec = copy.deepcopy(schema.load()[0])
    rec["source"] = {"type": "wikipedia"}
    assert any("revision" in e or "permalink" in e for e in schema.validate_record(rec))
    rec = copy.deepcopy(schema.load()[0])
    rec["label"] = "maybe"
    assert schema.validate_record(rec)
    assert schema.validate_record({"id": "x"})


def test_validator_rejects_wrong_counts():
    records = schema.load()[:49]
    assert schema.validate_dataset(records)


def test_provenance_and_license_files_exist():
    from pathlib import Path

    root = Path(schema.__file__).parent
    text = (root / "DATA_LICENSE.md").read_text(encoding="utf-8")
    assert "CC BY-SA" in text and "author's own judgment" in text
    assert (root / "tools" / "mine_wikipedia.py").exists()
