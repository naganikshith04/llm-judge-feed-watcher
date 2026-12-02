import asyncio
import json

import pytest

from helpers import FakeJudge, run
from watcher import db, rules
from watcher.config import Settings
from watcher.pipeline import Pipeline, make_webhook_sender
from watcher.netguard import BlockedTarget


def rule(id=1, **kw):
    base = {"id": id, "name": "r", "source_id": None, "label": "significant", "min_confidence": 0.5,
            "include": [], "exclude": [], "numeric_pct": None, "hybrid": False, "enabled": True}
    base.update(kw)
    return base


def change(label="significant", conf=0.8, diff="-Price: $10\n+Price: $20", source_id=1):
    return {"id": 1, "source_id": source_id, "label": label, "confidence": conf, "diff": diff}


def fired(c, rs):
    return [m["rule_id"] for m in rules.evaluate(c, rs)]


CASES = [
    ("confidence exactly at threshold fires", change(conf=0.7), rule(min_confidence=0.7), True),
    ("just below threshold does not", change(conf=0.69), rule(min_confidence=0.7), False),
    ("label mismatch", change(label="noise", conf=0.9), rule(), False),
    ("label any matches noise", change(label="noise", conf=0.9), rule(label="any"), True),
    ("keyword include hit", change(), rule(include=["price"]), True),
    ("keyword include miss", change(), rule(include=["refund"]), False),
    ("keyword exclude blocks", change(), rule(exclude=["$20"]), False),
    ("global scope", change(source_id=7), rule(source_id=None), True),
    ("per-source scope hit", change(source_id=7), rule(source_id=7), True),
    ("per-source scope miss", change(source_id=8), rule(source_id=7), False),
    ("numeric threshold met (100%)", change(), rule(numeric_pct=100), True),
    ("numeric threshold not met", change(), rule(numeric_pct=150), False),
    ("disabled rule", change(), rule(enabled=False), False),
    ("unjudged change with significant rule", change(label=None, conf=None), rule(), False),
]


@pytest.mark.parametrize("name,c,r,expected", CASES, ids=[c[0] for c in CASES])
def test_rule_table(name, c, r, expected):
    assert (fired(c, [r]) == [1]) is expected


def test_hybrid_alerts_on_price_change_judge_called_noise():
    c = change(label="noise", conf=0.9)
    r = rule(id=3, name="price watch", hybrid=True, include=["price"], min_confidence=0.5)
    out = rules.evaluate(c, [r])
    assert len(out) == 1 and out[0]["rule_id"] == 3
    assert "rule #3" in out[0]["reason"] and "price watch" in out[0]["reason"]
    assert "hybrid" in out[0]["reason"] and "noise" in out[0]["reason"]
    # the same rule without hybrid mode stays silent
    assert rules.evaluate(c, [dict(r, hybrid=False)]) == []


def test_hybrid_numeric_override_and_exclude_still_wins():
    c = change(label="noise", conf=0.9)
    r = rule(hybrid=True, numeric_pct=50)
    assert fired(c, [r]) == [1]
    assert fired(c, [dict(r, exclude=["price"])]) == []


def test_hybrid_works_while_unjudged():
    c = change(label=None, conf=None)
    assert fired(c, [rule(hybrid=True, include=["price"])]) == [1]


def test_evaluate_is_deterministic_and_pure():
    c = change()
    rs = [rule(id=2, include=["price"]), rule(id=1)]
    snapshot = json.dumps([c, rs], sort_keys=True)
    first = rules.evaluate(c, rs)
    assert first == rules.evaluate(c, list(reversed(rs)))
    assert [m["rule_id"] for m in first] == [1, 2]
    assert json.dumps([c, rs], sort_keys=True) == snapshot


def test_numeric_change_helper():
    assert rules.max_numeric_change("Price $10", "Price $15") == 50
    assert rules.max_numeric_change("3 projects", "30 projects") == 900
    assert rules.max_numeric_change("same 5", "same 5") == 0
    assert rules.max_numeric_change("", "new 5") == 0


def test_webhook_signature_roundtrip():
    body = b'{"change_id": 1}'
    sig = rules.sign_payload("s3cret", body)
    assert sig.startswith("sha256=") and rules.verify_signature("s3cret", body, sig)
    assert not rules.verify_signature("other", body, sig)
    assert not rules.verify_signature("s3cret", body + b" ", sig)


def test_webhook_sender_uses_ssrf_guard():
    sender = make_webhook_sender(Settings())
    with pytest.raises(BlockedTarget):
        asyncio.run(sender("http://127.0.0.1:9/hook", b"{}", {}))


def build(tmp_path, judge, **settings):
    conn = db.connect(str(tmp_path / "r.db"))
    db.migrate(conn)
    conn.execute("INSERT INTO sources(kind,url,goal,created_at) VALUES ('feed','http://x.test/f','g',0)")
    conn.execute(
        "INSERT INTO changes(source_id,entry_key,diff,status,created_at) VALUES (1,'k','-Price: $10\n+Price: $20','pending_judge',1)"
    )
    sent = []

    async def sender(url, body, headers):
        sent.append((url, body, headers))
        return "HTTP 200"

    p = Pipeline(conn, Settings(webhook_secret="k", **settings), None, judge, clock=lambda: 50.0,
                 judge_factory=lambda m, v: FakeJudge("significant", 0.95, "replayed"), webhook_sender=sender)
    return p, conn, sent


def test_pipeline_alert_has_reason_and_signed_webhook(tmp_path):
    p, conn, sent = build(tmp_path, FakeJudge("noise", 0.9, "cosmetic"))
    conn.execute(
        "INSERT INTO rules(name,label,min_confidence,include_json,hybrid,webhook_url,created_at) "
        "VALUES ('price','significant',0.5,'[\"price\"]',1,'http://hook.test/x',0)"
    )
    run(p.judge_pending())
    alerts = conn.execute("SELECT * FROM alerts").fetchall()
    assert len(alerts) == 1 and "hybrid" in alerts[0]["reason"] and alerts[0]["webhook_status"] == "HTTP 200"
    url, body, headers = sent[0]
    assert rules.verify_signature("k", body, headers["X-Watcher-Signature"])
    run(p.judge_pending())  # idempotent: no duplicate alert
    assert conn.execute("SELECT COUNT(*) FROM alerts").fetchone()[0] == 1


def test_replay_keeps_old_verdict_and_adds_new_one(tmp_path):
    p, conn, _ = build(tmp_path, FakeJudge("noise", 0.6, "first opinion"))
    run(p.judge_pending())
    out = run(p.replay([1], model="other:7b", prompt_version="v1"))
    assert out["replayed"] == 1
    verdicts = conn.execute("SELECT kind,label,reason FROM verdicts ORDER BY id").fetchall()
    assert [(v["kind"], v["label"]) for v in verdicts] == [("initial", "noise"), ("replay", "significant")]
    assert verdicts[0]["reason"] == "first opinion"
    row = conn.execute("SELECT label FROM changes WHERE id=1").fetchone()
    assert row["label"] == "significant"
    assert conn.execute("SELECT COUNT(*) FROM changes").fetchone()[0] == 1
