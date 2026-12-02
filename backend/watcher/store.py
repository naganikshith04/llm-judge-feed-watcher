from __future__ import annotations

import sqlite3

from .pages import Classification


def insert_change(
    conn: sqlite3.Connection,
    source_id: int,
    entry_key: str,
    cls: Classification,
    now: float,
) -> int:
    """Every change is stored, whatever its status. Nothing is dropped as noise."""
    cur = conn.execute(
        "INSERT INTO changes(source_id, entry_key, before, after, diff, norm_ratio, status, "
        "prefilter_reason, created_at) VALUES (?,?,?,?,?,?,?,?,?)",
        (
            source_id,
            entry_key,
            cls.before_norm,
            cls.after_norm,
            cls.diff,
            cls.ratio,
            cls.status,
            cls.reason,
            now,
        ),
    )
    return int(cur.lastrowid)
