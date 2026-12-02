import httpx
import pytest
from fastapi.testclient import TestClient

from helpers import FakeClock, FakeJudge, run
from watcher.api import create_app
from watcher.config import Settings
from watcher.fetcher import Fetcher

FEED_V1 = """<?xml version="1.0"?><rss version="2.0"><channel><title>t</title>
<item><title>Pricing</title><guid>p1</guid><description>The plan costs $19 per month.</description></item>
</channel></rss>"""
FEED_V2 = FEED_V1.replace("$19", "$29")


@pytest.fixture
def env(tmp_path, resolver):
    state = {"feed": FEED_V1, "robots": None}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        return httpx.Response(200, content=state["feed"].encode())

    settings = Settings(db_path=str(tmp_path / "api.db"), min_host_interval_s=0, scheduler_enabled=False)
    clock = FakeClock()
    fetcher = Fetcher(settings, transport=httpx.MockTransport(handler), clock=clock)
    judge = FakeJudge("significant", 0.9, "price went up")
    app = create_app(settings, fetcher=fetcher, judge=judge, clock=clock,
                     ollama_probe=lambda: (False, []))
    return {"app": app, "client": TestClient(app), "state": state, "clock": clock, "judge": judge}


def add_source(client, **kw):
    body = {"kind": "feed", "url": "https://feeds.example/rss", "goal": "watch prices", "interval_s": 60}
    body.update(kw)
    return client.post("/sources", json=body)


def test_end_to_end_tick_baseline_then_detected_judged_alerted(env):
    c, app = env["client"], env["app"]
    assert add_source(c).status_code == 201
    assert c.post("/rules", json={"name": "sig", "label": "significant", "min_confidence": 0.5}).status_code == 201

    first = run(app.state.pipeline.tick())
    assert first[0]["outcome"] == "ok" and first[0]["changes"] == []
    assert c.get("/changes").json()["total"] == 0  # baseline emits nothing

    env["clock"].advance(120)
    env["state"]["feed"] = FEED_V2
    run(app.state.pipeline.tick())

    items = c.get("/changes").json()["items"]
    assert len(items) == 1 and items[0]["label"] == "significant" and items[0]["alerted"] is True
    detail = c.get(f"/changes/{items[0]['id']}").json()
    assert detail["status"] == "judged" and detail["model"] == "fake-model"
    assert len(detail["verdicts"]) == 1 and len(detail["alerts"]) == 1
    assert "$29" in detail["diff"]
    alerts = c.get("/alerts").json()
    assert alerts["total"] == 1 and "rule #1" in alerts["items"][0]["reason"]


def test_run_endpoint_and_log(env):
    c = env["client"]
    sid = add_source(c).json()["id"]
    out = c.post(f"/sources/{sid}/run").json()
    assert out["outcome"] == "ok"
    src = c.get(f"/sources/{sid}").json()
    assert src["last_check"]["outcome"] == "ok"
    assert c.post("/sources/999/run").status_code == 404


def test_validation_and_private_urls(env):
    c = env["client"]
    assert add_source(c, kind="video").status_code == 422
    assert add_source(c, interval_s=5).status_code == 422
    assert add_source(c, url="ftp://x.example/feed").status_code == 422
    assert add_source(c, kind="page").status_code == 422  # owned_ack required for pages
    assert add_source(c, kind="page", owned_ack=True).status_code == 201
    assert add_source(c, url="http://127.0.0.1/feed").status_code == 400
    assert add_source(c, url="http://192.168.1.10/feed").status_code == 400
    env_resolver_hit = add_source(c, url="https://feeds.example/rss")
    assert env_resolver_hit.status_code == 201


def test_name_resolving_to_private_rejected(env, resolver):
    resolver["internal.example"] = ["10.0.0.9"]
    assert add_source(env["client"], url="https://internal.example/rss").status_code == 400


def seed_changes(env, n=5):
    c = env["client"]
    sid = add_source(c).json()["id"]
    conn = env["app"].state.conn
    for i in range(n):
        status, label, conf = (("judged", "significant", 0.9) if i % 2 == 0 else ("judged", "noise", 0.6))
        conn.execute(
            "INSERT INTO changes(source_id,entry_key,diff,norm_ratio,status,label,confidence,reason,created_at) "
            "VALUES (?,?,?,?,?,?,?,?,?)",
            (sid, f"k{i}", f"-old {i}\n+needle {i}", 0.1 * i, status, label, conf, f"reason {i}", 100 + i),
        )
    conn.execute("INSERT INTO changes(source_id,entry_key,diff,status,created_at) VALUES (?,?,?,?,?)",
                 (sid, "q", "", "pending_judge", 200))
    return sid


def test_changes_pagination_and_filters(env):
    c = env["client"]
    sid = seed_changes(env)
    page = c.get("/changes", params={"limit": 2, "offset": 0}).json()
    assert page["total"] == 6 and len(page["items"]) == 2 and page["items"][0]["entry_key"] == "q"
    page2 = c.get("/changes", params={"limit": 2, "offset": 2}).json()
    assert [i["entry_key"] for i in page2["items"]] == ["k3", "k2"]
    assert c.get("/changes", params={"label": "noise"}).json()["total"] == 2
    assert c.get("/changes", params={"label": "unjudged"}).json()["total"] == 1
    assert c.get("/changes", params={"status": "pending_judge"}).json()["total"] == 1
    assert c.get("/changes", params={"source_id": sid + 1}).json()["total"] == 0
    assert c.get("/changes", params={"q": "needle 3"}).json()["total"] == 1
    assert c.get("/changes", params={"q": "%"}).json()["total"] == 0  # LIKE wildcards are escaped
    assert c.get("/changes", params={"alerted": "false"}).json()["total"] == 6
    assert c.get("/changes", params={"alerted": "true"}).json()["total"] == 0
    assert c.get("/changes", params={"limit": 0}).status_code == 422
    assert c.get("/changes", params={"label": "bogus"}).status_code == 422


def test_correct_endpoint_keeps_judge_verdict(env):
    c = env["client"]
    seed_changes(env, 1)
    cid = c.get("/changes").json()["items"][-1]["id"]
    out = c.post(f"/changes/{cid}/correct", json={"user_label": "noise"}).json()
    assert out["user_label"] == "noise" and out["label"] == "significant"
    assert c.get(f"/changes/{cid}").json()["user_label"] == "noise"
    assert c.post(f"/changes/{cid}/correct", json={"user_label": "maybe"}).status_code == 422
    assert c.post("/changes/9999/correct", json={"user_label": "noise"}).status_code == 404
    assert c.post(f"/changes/{cid}/correct", json={"user_label": None}).json()["user_label"] is None


def test_series_shape_and_bucketing(env):
    c = env["client"]
    sid = seed_changes(env)
    data = c.get(f"/series/{sid}").json()
    assert set(data) == {"source_id", "bucket_s", "points"} and len(data["points"]) == 6
    p = data["points"][0]
    assert set(p) == {"id", "t", "magnitude", "label", "confidence", "score", "status"}
    assert p["score"] == 0.9 and data["points"][1]["score"] == -0.6
    pending = data["points"][-1]
    assert pending["score"] == 0.0 and pending["label"] is None
    bucketed = c.get(f"/series/{sid}", params={"bucket_s": 50}).json()["points"]
    assert len(bucketed) == 2  # t=100..104 share a bucket; t=200 is separate
    assert bucketed[0]["score"] == 0.9  # the strongest point of a bucket wins
    assert c.get("/series/999").status_code == 404


def test_health_reports_ollama_down_and_queue(env):
    seed_changes(env, 1)
    h = env["client"].get("/health").json()
    assert h["db"] is True and h["ollama"]["reachable"] is False and h["ollama"]["model_present"] is False
    assert h["queued"] == 1


def test_health_model_present(tmp_path):
    settings = Settings(db_path=str(tmp_path / "h.db"), model="llama3.1:8b", scheduler_enabled=False)
    app = create_app(settings, judge=FakeJudge(), ollama_probe=lambda: (True, ["llama3.1:8b"]))
    assert TestClient(app).get("/health").json()["ollama"]["model_present"] is True


def test_cors_limited_to_dashboard_origin(env):
    c = env["client"]
    ok = c.get("/health", headers={"Origin": "http://localhost:3000"})
    assert ok.headers.get("access-control-allow-origin") == "http://localhost:3000"
    bad = c.get("/health", headers={"Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in bad.headers


def test_rules_crud_and_validation(env):
    c = env["client"]
    r = c.post("/rules", json={"name": "a", "include": [" price "], "min_confidence": 0.4}).json()
    assert r["include"] == ["price"]
    assert c.put(f"/rules/{r['id']}", json={"name": "b", "label": "noise"}).json()["label"] == "noise"
    assert c.post("/rules", json={"min_confidence": 2}).status_code == 422
    assert c.post("/rules", json={"source_id": 404}).status_code == 404
    assert c.post("/rules", json={"webhook_url": "http://127.0.0.1/x"}).status_code == 422  # no secret set
    assert c.delete(f"/rules/{r['id']}").status_code == 204
    assert c.get("/rules").json() == []


def test_replay_endpoint_validation(env):
    c = env["client"]
    assert c.post("/replay", json={}).status_code == 422
    assert c.post("/replay", json={"change_ids": [1], "prompt_version": "v99"}).status_code == 422


def test_source_delete_and_update(env):
    c = env["client"]
    sid = add_source(c).json()["id"]
    assert c.put(f"/sources/{sid}", json={"kind": "feed", "url": "https://feeds.example/other", "interval_s": 120}).json()["interval_s"] == 120
    assert c.delete(f"/sources/{sid}").status_code == 204
    assert c.get(f"/sources/{sid}").status_code == 404


def test_scheduler_starts_and_stops_with_lifespan(tmp_path):
    settings = Settings(db_path=str(tmp_path / "s.db"), scheduler_enabled=True, tick_s=1)
    app = create_app(settings, judge=FakeJudge(), ollama_probe=lambda: (False, []))
    with TestClient(app) as c:
        assert c.get("/health").status_code == 200
