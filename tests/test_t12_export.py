import json

import pytest
from fastapi.testclient import TestClient

from eval import schema
from helpers import FakeJudge
from watcher.api import create_app
from watcher.config import Settings


@pytest.fixture
def client(tmp_path):
    settings = Settings(db_path=str(tmp_path / "x.db"), scheduler_enabled=False, ssrf_allowlist=("feeds.test",))
    app = create_app(settings, judge=FakeJudge(), ollama_probe=lambda: (False, []))
    c = TestClient(app)
    sid = c.post("/sources", json={"kind": "feed", "url": "http://feeds.test/f", "goal": "watch prices"}).json()["id"]
    conn = app.state.conn
    for i, (label, conf) in enumerate([("significant", 0.9), ("noise", 0.7), ("noise", 0.5)]):
        conn.execute(
            "INSERT INTO changes(source_id,entry_key,before,after,diff,status,label,reason,confidence,raw_output,model,prompt_version,created_at) "
            "VALUES (?,?,?,?,?,'judged',?,?,?,?,?,?,?)",
            (sid, f"k{i}", f"old {i}", f"new {i}", f"-old {i}\n+new {i}", label, "why", conf, '{"raw":1}', "m", "v1", i),
        )
        conn.execute("INSERT INTO verdicts(change_id,kind,label,reason,confidence,model,prompt_version,raw_output,judged_at) "
                     "VALUES (?,?,?,?,?,?,?,?,?)", (i + 1, "initial", label, "why", conf, "m", "v1", '{"raw":1}', i))
    return c


def test_correction_persists_and_shows_in_detail_and_list(client):
    out = client.post("/changes/2/correct", json={"user_label": "significant"}).json()
    assert out["user_label"] == "significant" and out["label"] == "noise"  # stored separately from the verdict
    detail = client.get("/changes/2").json()
    assert detail["user_label"] == "significant"
    assert detail["raw_output"] == '{"raw":1}' and detail["model"] == "m" and detail["prompt_version"] == "v1"
    assert len(detail["verdicts"]) == 1
    listed = {i["id"]: i for i in client.get("/changes").json()["items"]}
    assert listed[2]["user_label"] == "significant" and listed[1]["user_label"] is None


def test_export_validates_against_eval_schema(client):
    client.post("/changes/1/correct", json={"user_label": "noise"})
    client.post("/changes/3/correct", json={"user_label": "significant"})
    resp = client.get("/export/corrections")
    assert resp.status_code == 200 and "ndjson" in resp.headers["content-type"]
    lines = [json.loads(x) for x in resp.text.splitlines()]
    assert [r["label"] for r in lines] == ["noise", "significant"]
    for rec in lines:
        assert schema.validate_record(rec) == []
        assert rec["goal"] == "watch prices" and rec["category"] == "user_correction"


def test_export_is_empty_without_corrections(client):
    assert client.get("/export/corrections").text == ""
