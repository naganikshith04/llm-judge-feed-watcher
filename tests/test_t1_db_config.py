import pytest

from watcher import db
from watcher.config import Settings


def test_migrations_apply_idempotently(tmp_path):
    conn = db.connect(str(tmp_path / "a.db"))
    assert db.migrate(conn) == [1]
    assert db.migrate(conn) == []
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    for t in ("sources", "snapshots", "entries", "changes", "rules", "alerts", "fetch_log", "verdicts"):
        assert t in tables
    idx = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='index'")}
    assert "idx_snapshots_source_fetched" in idx


def test_wal_mode_on(tmp_path):
    conn = db.connect(str(tmp_path / "b.db"))
    assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"


def test_change_status_constraint(tmp_path):
    conn = db.connect(str(tmp_path / "c.db"))
    db.migrate(conn)
    conn.execute("INSERT INTO sources(kind,url,created_at) VALUES ('feed','http://x.test/f',0)")
    with pytest.raises(Exception):
        conn.execute("INSERT INTO changes(source_id,status,created_at) VALUES (1,'dropped_as_noise',0)")
    for status in ("prefiltered", "pending_judge", "judged", "judge_failed"):
        conn.execute("INSERT INTO changes(source_id,status,created_at) VALUES (1,?,0)", (status,))


def test_retention_removes_only_old_and_keeps_latest(tmp_path):
    conn = db.connect(str(tmp_path / "d.db"))
    db.migrate(conn)
    now = 100 * 86400.0
    for sid in (1, 2):
        conn.execute("INSERT INTO sources(kind,url,created_at) VALUES ('feed','http://x.test/f',0)")
    rows = [  # (source, age in days)
        (1, 90), (1, 50), (1, 5), (2, 80), (2, 70),
    ]
    for sid, age in rows:
        conn.execute(
            "INSERT INTO snapshots(source_id,fetched_at,content_hash,text) VALUES (?,?,?,?)",
            (sid, now - age * 86400, "h", "t"),
        )
    conn.execute("INSERT INTO changes(source_id,status,created_at) VALUES (1,'judged',0)")
    removed = db.prune_snapshots(conn, 30, now=now)
    kept = [(r["source_id"], round((now - r["fetched_at"]) / 86400)) for r in conn.execute("SELECT * FROM snapshots ORDER BY id")]
    assert removed == 3
    assert kept == [(1, 5), (2, 70)]  # source 2's only-old latest snapshot survives
    assert conn.execute("SELECT COUNT(*) FROM changes").fetchone()[0] == 1


def test_config_defaults():
    s = Settings.from_env({})
    assert s.min_host_interval_s == 900
    assert s.max_response_bytes == 2 * 1024 * 1024
    assert s.max_redirects == 5
    assert s.ssrf_allowlist == ()
    assert s.ollama_host.startswith("http://127.0.0.1")
    assert "@" not in s.user_agent


def test_config_env_overrides():
    s = Settings.from_env(
        {
            "WATCHER_DB_PATH": "x.db",
            "OLLAMA_HOST": "http://127.0.0.1:9999",
            "WATCHER_MODEL": "gemma3:12b",
            "WATCHER_MIN_HOST_INTERVAL_S": "60",
            "WATCHER_MAX_RESPONSE_BYTES": "1000",
            "WATCHER_MAX_REDIRECTS": "2",
            "WATCHER_SSRF_ALLOWLIST": "nas.lan, 192.168.1.5",
            "WATCHER_SCHEDULER": "0",
        }
    )
    assert (s.db_path, s.model, s.min_host_interval_s) == ("x.db", "gemma3:12b", 60)
    assert s.max_response_bytes == 1000 and s.max_redirects == 2
    assert s.ssrf_allowlist == ("nas.lan", "192.168.1.5")
    assert s.scheduler_enabled is False


def test_config_rejects_bad_int():
    with pytest.raises(ValueError):
        Settings.from_env({"WATCHER_MAX_REDIRECTS": "many"})
