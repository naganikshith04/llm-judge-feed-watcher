"""Stdlib sqlite3 layer: WAL mode, numbered migrations, snapshot retention."""
from __future__ import annotations

import sqlite3
import time

_M1 = """
CREATE TABLE IF NOT EXISTS sources(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  kind TEXT NOT NULL CHECK(kind IN ('feed','page')),
  url TEXT NOT NULL,
  goal TEXT NOT NULL DEFAULT '',
  interval_s INTEGER NOT NULL DEFAULT 3600,
  enabled INTEGER NOT NULL DEFAULT 1,
  owned_ack INTEGER NOT NULL DEFAULT 0,
  demo INTEGER NOT NULL DEFAULT 0,
  created_at REAL NOT NULL DEFAULT 0,
  last_run_at REAL
);
CREATE TABLE IF NOT EXISTS snapshots(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  source_id INTEGER NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
  fetched_at REAL NOT NULL,
  etag TEXT,
  last_modified TEXT,
  content_hash TEXT NOT NULL,
  text TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_snapshots_source_fetched ON snapshots(source_id, fetched_at);
CREATE TABLE IF NOT EXISTS entries(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  source_id INTEGER NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
  key TEXT NOT NULL,
  content_hash TEXT NOT NULL,
  meta_hash TEXT NOT NULL DEFAULT '',
  text TEXT NOT NULL,
  first_seen REAL NOT NULL,
  last_seen REAL NOT NULL,
  UNIQUE(source_id, key)
);
CREATE TABLE IF NOT EXISTS changes(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  source_id INTEGER NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
  entry_key TEXT NOT NULL DEFAULT '',
  before TEXT NOT NULL DEFAULT '',
  after TEXT NOT NULL DEFAULT '',
  diff TEXT NOT NULL DEFAULT '',
  norm_ratio REAL NOT NULL DEFAULT 0,
  status TEXT NOT NULL CHECK(status IN ('prefiltered','pending_judge','judged','judge_failed')),
  prefilter_reason TEXT,
  label TEXT CHECK(label IN ('significant','noise')),
  reason TEXT,
  confidence REAL,
  model TEXT,
  prompt_version TEXT,
  raw_output TEXT,
  judged_at REAL,
  user_label TEXT CHECK(user_label IN ('significant','noise')),
  attempts INTEGER NOT NULL DEFAULT 0,
  next_retry_at REAL,
  created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_changes_source_created ON changes(source_id, created_at);
CREATE INDEX IF NOT EXISTS idx_changes_status ON changes(status);
CREATE TABLE IF NOT EXISTS verdicts(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  change_id INTEGER NOT NULL REFERENCES changes(id) ON DELETE CASCADE,
  kind TEXT NOT NULL DEFAULT 'initial',
  label TEXT,
  reason TEXT,
  confidence REAL,
  model TEXT,
  prompt_version TEXT,
  raw_output TEXT,
  judged_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS rules(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT NOT NULL DEFAULT '',
  source_id INTEGER REFERENCES sources(id) ON DELETE CASCADE,
  label TEXT NOT NULL DEFAULT 'any' CHECK(label IN ('significant','noise','any')),
  min_confidence REAL NOT NULL DEFAULT 0,
  include_json TEXT NOT NULL DEFAULT '[]',
  exclude_json TEXT NOT NULL DEFAULT '[]',
  numeric_pct REAL,
  hybrid INTEGER NOT NULL DEFAULT 0,
  webhook_url TEXT,
  enabled INTEGER NOT NULL DEFAULT 1,
  created_at REAL NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS alerts(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  change_id INTEGER NOT NULL REFERENCES changes(id) ON DELETE CASCADE,
  rule_id INTEGER NOT NULL REFERENCES rules(id) ON DELETE CASCADE,
  reason TEXT NOT NULL,
  created_at REAL NOT NULL,
  webhook_status TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_alerts_change_rule ON alerts(change_id, rule_id);
CREATE TABLE IF NOT EXISTS fetch_log(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  source_id INTEGER REFERENCES sources(id) ON DELETE CASCADE,
  url TEXT NOT NULL,
  fetched_at REAL NOT NULL,
  status_code INTEGER,
  outcome TEXT NOT NULL,
  detail TEXT NOT NULL DEFAULT '',
  bytes INTEGER NOT NULL DEFAULT 0
);
"""

MIGRATIONS: list[tuple[int, str, str]] = [(1, "initial schema", _M1)]


def connect(path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=5000")
    return conn


def migrate(conn: sqlite3.Connection) -> list[int]:
    """Apply missing numbered migrations in order. Safe to call repeatedly."""
    conn.execute(
        "CREATE TABLE IF NOT EXISTS schema_migrations("
        "version INTEGER PRIMARY KEY, name TEXT NOT NULL, applied_at REAL NOT NULL)"
    )
    done = {r[0] for r in conn.execute("SELECT version FROM schema_migrations")}
    applied: list[int] = []
    for version, name, sql in sorted(MIGRATIONS):
        if version in done:
            continue
        conn.executescript(sql)
        conn.execute(
            "INSERT OR IGNORE INTO schema_migrations(version, name, applied_at) VALUES(?,?,?)",
            (version, name, time.time()),
        )
        applied.append(version)
    return applied


def prune_snapshots(conn: sqlite3.Connection, retention_days: float, now: float | None = None) -> int:
    """Delete snapshots older than retention_days, always keeping each source's latest one.

    Only the snapshots table is touched: change rows are never deleted by retention.
    """
    cutoff = (time.time() if now is None else now) - retention_days * 86400
    cur = conn.execute(
        "DELETE FROM snapshots WHERE fetched_at < ? "
        "AND id NOT IN (SELECT MAX(id) FROM snapshots GROUP BY source_id)",
        (cutoff,),
    )
    return cur.rowcount
