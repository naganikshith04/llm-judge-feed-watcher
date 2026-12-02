"""RSS/Atom parsing and per-entry change detection (never a whole-document diff)."""
from __future__ import annotations

import hashlib
import sqlite3
from dataclasses import dataclass, field

import feedparser

from .pages import Classification, classify, extract_text
from .store import insert_change


@dataclass
class FeedEntry:
    key: str
    text: str
    meta: str


@dataclass
class ParsedFeed:
    entries: list[FeedEntry] = field(default_factory=list)
    bozo: bool = False
    bozo_message: str = ""


def _sha(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def entry_key(entry: dict) -> str:
    key = entry.get("id") or entry.get("link")
    if key:
        return str(key)
    return "h:" + _sha(f"{entry.get('title', '')}|{entry.get('published', '')}")[:32]


def entry_text(entry: dict) -> str:
    title = extract_text(entry.get("title") or "").strip()
    body = ""
    content = entry.get("content")
    if content:
        body = content[0].get("value", "")
    elif entry.get("summary"):
        body = entry["summary"]
    return (title + "\n" + extract_text(body).strip()).strip()


def parse_feed(body: bytes) -> ParsedFeed:
    parsed = feedparser.parse(body)
    result = ParsedFeed(bozo=bool(parsed.get("bozo")))
    if result.bozo:
        result.bozo_message = str(parsed.get("bozo_exception", "malformed feed"))
    seen: set[str] = set()
    for e in parsed.get("entries", []):
        key = entry_key(e)
        if key in seen:
            continue
        seen.add(key)
        meta = f"{e.get('published', '')}|{e.get('updated', '')}"
        result.entries.append(FeedEntry(key, entry_text(e), meta))
    return result


def detect_changes(
    conn: sqlite3.Connection,
    source_id: int,
    entries: list[FeedEntry],
    now: float,
    baseline: bool,
) -> list[int]:
    """Compare each entry with its stored copy. Reordering and feed-level fields are ignored."""
    change_ids: list[int] = []
    for e in entries:
        h, mh = _sha(e.text), _sha(e.meta)
        row = conn.execute(
            "SELECT * FROM entries WHERE source_id=? AND key=?", (source_id, e.key)
        ).fetchone()
        if row is None:
            conn.execute(
                "INSERT INTO entries(source_id,key,content_hash,meta_hash,text,first_seen,last_seen) "
                "VALUES (?,?,?,?,?,?,?)",
                (source_id, e.key, h, mh, e.text, now, now),
            )
            if not baseline:
                cls = classify("", e.text)
                if cls is not None:
                    change_ids.append(insert_change(conn, source_id, e.key, cls, now))
            continue
        if row["content_hash"] == h:
            if row["meta_hash"] != mh:
                cls = Classification(
                    "prefiltered",
                    "timestamp-only update: published/updated changed, text is identical",
                    "",
                    0.0,
                    e.text,
                    e.text,
                )
                change_ids.append(insert_change(conn, source_id, e.key, cls, now))
        else:
            cls = classify(row["text"], e.text)
            if cls is not None:
                change_ids.append(insert_change(conn, source_id, e.key, cls, now))
        conn.execute(
            "UPDATE entries SET content_hash=?, meta_hash=?, text=?, last_seen=? WHERE id=?",
            (h, mh, e.text, now, row["id"]),
        )
    return change_ids
