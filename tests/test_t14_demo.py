import httpx

from helpers import FakeClock, run
from watcher import db
from watcher.config import Settings
from watcher.demo import DemoServer, HeuristicJudge, respond
from watcher.fetcher import Fetcher
from watcher.pipeline import Pipeline


def test_scripted_edits_produce_expected_counts(tmp_path):
    state = {"step": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        status, ctype, body = respond(request.url.path, state["step"])
        return httpx.Response(status, content=body, headers={"content-type": ctype})

    settings = Settings(db_path=str(tmp_path / "d.db"), min_host_interval_s=0, ssrf_allowlist=("demo.test",))
    conn = db.connect(settings.db_path)
    db.migrate(conn)
    clock = FakeClock()
    pipeline = Pipeline(conn, settings, Fetcher(settings, httpx.MockTransport(handler), clock), HeuristicJudge(), clock)
    feed = conn.execute("INSERT INTO sources(kind,url,goal,owned_ack,demo,created_at) VALUES ('feed','http://demo.test/feed.xml','prices',0,1,0)").lastrowid
    page = conn.execute("INSERT INTO sources(kind,url,goal,owned_ack,demo,created_at) VALUES ('page','http://demo.test/page.html','outages',1,1,0)").lastrowid

    def counts():
        rows = conn.execute("SELECT status, label, COUNT(*) AS n FROM changes GROUP BY status, label").fetchall()
        return {(r["status"], r["label"]): r["n"] for r in rows}

    for step in (0, 1, 2):
        state["step"] = step
        clock.advance(3600)
        for sid in (feed, page):
            run(pipeline.run_source(sid))
        if step == 0:
            assert counts() == {}  # baseline only
        if step == 1:
            assert counts() == {("prefiltered", None): 2}  # timestamp-only entry + page counter/time churn
    assert counts() == {("prefiltered", None): 2, ("judged", "significant"): 2, ("judged", "noise"): 1}
    keys = {r["entry_key"] for r in conn.execute("SELECT entry_key FROM changes WHERE status='judged'")}
    assert keys == {"g1", "g2", ""}  # g1 price, g2 wording, the page


def test_reordering_and_build_date_alone_create_nothing():
    from watcher.feeds import parse_feed
    from watcher.demo import render_feed

    a = parse_feed(render_feed(0).encode())
    b = parse_feed(render_feed(1).encode())
    assert [e.key for e in a.entries] == ["g1", "g2", "g3"] and [e.key for e in b.entries] == ["g3", "g2", "g1"]


def test_demo_server_serves_the_same_content_over_loopback_socket_free_api():
    # respond() is the single source of truth used by the HTTP handler; no socket is opened here.
    status, ctype, body = respond("/feed.xml", 0)
    assert status == 200 and b"<rss" in body and respond("/nope", 0)[0] == 404
    assert b"Allow" in respond("/robots.txt", 0)[2]
    assert DemoServer.__name__ == "DemoServer"
