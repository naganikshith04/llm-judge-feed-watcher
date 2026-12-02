from helpers import FIXTURES
from watcher import db
from watcher.feeds import detect_changes, parse_feed


def read(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


def setup(tmp_path):
    conn = db.connect(str(tmp_path / "f.db"))
    db.migrate(conn)
    conn.execute("INSERT INTO sources(kind,url,created_at) VALUES ('feed','http://feed.test/f',0)")
    return conn


def changes(conn):
    return [dict(r) for r in conn.execute("SELECT * FROM changes ORDER BY id")]


def baseline(conn, name="rss_base.xml"):
    parsed = parse_feed(read(name))
    assert detect_changes(conn, 1, parsed.entries, 1.0, baseline=True) == []
    return parsed


def test_rss_first_run_stores_baseline_and_no_changes(tmp_path):
    conn = setup(tmp_path)
    parsed = baseline(conn)
    assert [e.key for e in parsed.entries] == ["g1", "g2", "g3"]
    assert conn.execute("SELECT COUNT(*) FROM entries").fetchone()[0] == 3
    assert changes(conn) == []


def test_atom_entries_and_html_stripping(tmp_path):
    parsed = parse_feed(read("atom_base.xml"))
    assert [e.key for e in parsed.entries] == ["urn:entry:1", "urn:entry:2"]
    assert parsed.entries[1].text == "Second post\nBody of the second post."


def test_missing_guid_falls_back_to_link_then_hash():
    parsed = parse_feed(read("rss_noguid.xml"))
    keys = [e.key for e in parsed.entries]
    assert keys[0] == "http://feed.test/post-1"
    assert keys[1].startswith("h:") and len(keys) == 2


def test_malformed_feed_is_logged_not_fatal():
    parsed = parse_feed(read("rss_malformed.xml"))
    assert parsed.bozo is True
    assert any(e.key == "ok1" for e in parsed.entries)


def test_reordered_feed_yields_zero_changes(tmp_path):
    conn = setup(tmp_path)
    baseline(conn)
    parsed = parse_feed(read("rss_reordered.xml"))
    assert detect_changes(conn, 1, parsed.entries, 2.0, baseline=False) == []
    assert changes(conn) == []


def test_editing_one_entry_yields_exactly_one_change(tmp_path):
    conn = setup(tmp_path)
    baseline(conn)
    parsed = parse_feed(read("rss_edited.xml"))
    ids = detect_changes(conn, 1, parsed.entries, 2.0, baseline=False)
    rows = changes(conn)
    assert len(ids) == 1 and len(rows) == 1
    assert rows[0]["entry_key"] == "g2" and rows[0]["status"] == "pending_judge"
    assert "cancelled" in rows[0]["diff"] and rows[0]["before"] != rows[0]["after"]


def test_timestamp_only_update_is_prefiltered_and_stored(tmp_path):
    conn = setup(tmp_path)
    baseline(conn)
    parsed = parse_feed(read("rss_timestamp_only.xml"))
    detect_changes(conn, 1, parsed.entries, 2.0, baseline=False)
    rows = changes(conn)
    assert len(rows) == 1
    assert rows[0]["entry_key"] == "g1" and rows[0]["status"] == "prefiltered"
    assert "timestamp" in rows[0]["prefilter_reason"]


def test_new_entry_has_empty_before(tmp_path):
    conn = setup(tmp_path)
    baseline(conn, "rss_base.xml")
    parsed = parse_feed(read("rss_base.xml"))
    extra = parse_feed(read("atom_base.xml")).entries[:1]
    detect_changes(conn, 1, parsed.entries + extra, 3.0, baseline=False)
    rows = changes(conn)
    assert len(rows) == 1 and rows[0]["entry_key"] == "urn:entry:1"
    assert rows[0]["before"] == "" and rows[0]["status"] == "pending_judge"
