"""fetch -> detect -> pre-filter -> judge queue -> rules. All DB writes happen on the event loop."""
from __future__ import annotations

import asyncio
import json
import logging
import sqlite3
import time
from typing import Any, Awaitable, Callable

import httpx

from . import db, feeds, netguard, rules as rules_mod
from .config import Settings
from .fetcher import Fetcher
from .judge import Judge, JudgeResult, JudgeUnavailable
from .pages import classify, content_hash
from .store import insert_change

log = logging.getLogger("watcher")

WebhookSender = Callable[[str, bytes, dict[str, str]], Awaitable[str]]
JudgeFactory = Callable[[str, str], Judge]
MAX_JUDGE_ATTEMPTS = 8


def make_webhook_sender(settings: Settings, transport: httpx.AsyncBaseTransport | None = None) -> WebhookSender:
    async def send(url: str, body: bytes, headers: dict[str, str]) -> str:
        netguard.check_url(url, settings.ssrf_allowlist)  # same SSRF guard as the fetcher
        async with httpx.AsyncClient(transport=transport, timeout=5.0, follow_redirects=False) as client:
            resp = await client.post(url, content=body, headers=headers)
        return f"HTTP {resp.status_code}"

    return send


class Pipeline:
    def __init__(
        self,
        conn: sqlite3.Connection,
        settings: Settings,
        fetcher: Fetcher | None,
        judge: Judge,
        clock: Callable[[], float] = time.time,
        judge_factory: JudgeFactory | None = None,
        webhook_sender: WebhookSender | None = None,
    ) -> None:
        self.conn = conn
        self.settings = settings
        self.fetcher = fetcher
        self.judge = judge
        self.clock = clock
        self.judge_factory = judge_factory
        self.webhook_sender = webhook_sender or make_webhook_sender(settings)
        self._judge_lock = asyncio.Lock()

    # ------------------------------------------------------------------ fetch
    async def run_source(self, source_id: int) -> dict[str, Any]:
        src = self.conn.execute("SELECT * FROM sources WHERE id=?", (source_id,)).fetchone()
        if src is None:
            raise KeyError(source_id)
        assert self.fetcher is not None
        prev = self.conn.execute(
            "SELECT * FROM snapshots WHERE source_id=? ORDER BY id DESC LIMIT 1", (source_id,)
        ).fetchone()
        res = await self.fetcher.fetch(
            src["url"], prev["etag"] if prev else None, prev["last_modified"] if prev else None
        )
        now = self.clock()
        summary: dict[str, Any] = {"source_id": source_id, "outcome": res.outcome, "detail": res.detail, "changes": []}
        if res.outcome == "throttled":
            return summary
        self.conn.execute(
            "INSERT INTO fetch_log(source_id,url,fetched_at,status_code,outcome,detail,bytes) VALUES (?,?,?,?,?,?,?)",
            (source_id, src["url"], now, res.status_code, res.outcome, res.detail, len(res.body)),
        )
        self.conn.execute("UPDATE sources SET last_run_at=? WHERE id=?", (now, source_id))
        if res.outcome != "ok":
            return summary  # a 304 means no diff and no LLM call

        text = res.body.decode(res.encoding or "utf-8", "replace")
        digest = content_hash(text)
        baseline = prev is None
        self.conn.execute(
            "INSERT INTO snapshots(source_id,fetched_at,etag,last_modified,content_hash,text) VALUES (?,?,?,?,?,?)",
            (source_id, now, res.etag, res.last_modified, digest, text),
        )
        change_ids: list[int] = []
        if not baseline and prev["content_hash"] == digest:
            pass
        elif src["kind"] == "feed":
            parsed = feeds.parse_feed(res.body)
            if parsed.bozo:
                self.conn.execute(
                    "UPDATE fetch_log SET detail=? WHERE id=(SELECT MAX(id) FROM fetch_log WHERE source_id=?)",
                    (f"feed is malformed (bozo): {parsed.bozo_message}; {len(parsed.entries)} entries recovered", source_id),
                )
            change_ids = feeds.detect_changes(self.conn, source_id, parsed.entries, now, baseline)
        elif not baseline:
            cls = classify(prev["text"], text)
            if cls is not None:
                change_ids.append(insert_change(self.conn, source_id, "", cls, now))
        summary["changes"] = change_ids
        for cid in change_ids:
            await self._alert(cid)  # deterministic hybrid rules do not wait for the judge
        await self.judge_pending()
        return summary

    # ------------------------------------------------------------------ judge
    async def judge_pending(self, limit: int = 50) -> int:
        async with self._judge_lock:
            now = self.clock()
            rows = self.conn.execute(
                "SELECT c.id, c.diff, s.goal FROM changes c JOIN sources s ON s.id=c.source_id "
                "WHERE c.status='pending_judge' AND (c.next_retry_at IS NULL OR c.next_retry_at <= ?) "
                "ORDER BY c.id LIMIT ?",
                (now, limit),
            ).fetchall()
            done = 0
            for r in rows:
                try:
                    res = await asyncio.to_thread(self.judge.judge, r["goal"], r["diff"])
                except JudgeUnavailable as exc:
                    self._defer(r["id"], now, str(exc))
                    break  # daemon is down: leave the rest queued untouched
                self._store_verdict(r["id"], res, "initial", update_change=True)
                await self._alert(r["id"])
                done += 1
            return done

    def _defer(self, change_id: int, now: float, why: str) -> None:
        row = self.conn.execute("SELECT attempts FROM changes WHERE id=?", (change_id,)).fetchone()
        attempts = row["attempts"] + 1
        if attempts >= MAX_JUDGE_ATTEMPTS:
            self.conn.execute(
                "UPDATE changes SET status='judge_failed', attempts=?, raw_output=? WHERE id=?",
                (attempts, f"judge unavailable after {attempts} attempts: {why}", change_id),
            )
            return
        retry = now + min(60 * 2 ** (attempts - 1), 3600)
        self.conn.execute(
            "UPDATE changes SET attempts=?, next_retry_at=? WHERE id=?", (attempts, retry, change_id)
        )

    def _store_verdict(self, change_id: int, res: JudgeResult, kind: str, update_change: bool) -> None:
        now = self.clock()
        v = res.verdict
        self.conn.execute(
            "INSERT INTO verdicts(change_id,kind,label,reason,confidence,model,prompt_version,raw_output,judged_at) "
            "VALUES (?,?,?,?,?,?,?,?,?)",
            (
                change_id,
                kind,
                v.label if v else None,
                v.reason if v else f"judge output invalid ({res.error})",
                v.confidence if v else None,
                res.model,
                res.prompt_version,
                res.raw,
                now,
            ),
        )
        if v is not None:
            self.conn.execute(
                "UPDATE changes SET status='judged', label=?, reason=?, confidence=?, model=?, "
                "prompt_version=?, raw_output=?, judged_at=? WHERE id=?",
                (v.label, v.reason, v.confidence, res.model, res.prompt_version, res.raw, now, change_id),
            )
        elif update_change:
            self.conn.execute(
                "UPDATE changes SET status='judge_failed', model=?, prompt_version=?, raw_output=?, judged_at=? WHERE id=?",
                (res.model, res.prompt_version, res.raw, now, change_id),
            )

    # ----------------------------------------------------------------- replay
    async def replay(
        self, change_ids: list[int], model: str | None = None, prompt_version: str | None = None
    ) -> dict[str, Any]:
        judge = self.judge
        if (model or prompt_version) and self.judge_factory is not None:
            judge = self.judge_factory(model or self.judge.model, prompt_version or self.judge.prompt_version)
        replayed = failed = 0
        unavailable = False
        for cid in change_ids:
            row = self.conn.execute(
                "SELECT c.id, c.diff, c.status, s.goal FROM changes c JOIN sources s ON s.id=c.source_id WHERE c.id=?",
                (cid,),
            ).fetchone()
            if row is None or row["status"] == "prefiltered":
                continue
            try:
                res = await asyncio.to_thread(judge.judge, row["goal"], row["diff"])
            except JudgeUnavailable:
                unavailable = True
                break
            # old verdict rows are kept; the change row simply points at the newest good verdict
            self._store_verdict(cid, res, "replay", update_change=True if res.verdict else False)
            if res.verdict:
                replayed += 1
            else:
                failed += 1
        return {"replayed": replayed, "failed": failed, "unavailable": unavailable}

    # ----------------------------------------------------------------- alerts
    async def _alert(self, change_id: int) -> None:
        row = self.conn.execute("SELECT * FROM changes WHERE id=?", (change_id,)).fetchone()
        if row is None or row["status"] == "prefiltered":
            return
        rule_rows = self.conn.execute("SELECT * FROM rules WHERE enabled=1").fetchall()
        rules = [rules_mod.rule_from_row(r) for r in rule_rows]
        by_id = {r["id"]: r for r in rules}
        for m in rules_mod.evaluate(dict(row), rules):
            cur = self.conn.execute(
                "INSERT OR IGNORE INTO alerts(change_id, rule_id, reason, created_at) VALUES (?,?,?,?)",
                (change_id, m["rule_id"], m["reason"], self.clock()),
            )
            rule = by_id[m["rule_id"]]
            if cur.rowcount and rule.get("webhook_url") and self.settings.webhook_secret:
                payload = json.dumps(
                    {
                        "change_id": change_id,
                        "source_id": row["source_id"],
                        "label": row["label"],
                        "confidence": row["confidence"],
                        "reason": m["reason"],
                    },
                    sort_keys=True,
                ).encode("utf-8")
                headers = {
                    "Content-Type": "application/json",
                    "X-Watcher-Signature": rules_mod.sign_payload(self.settings.webhook_secret, payload),
                }
                try:
                    status = await self.webhook_sender(rule["webhook_url"], payload, headers)
                except Exception as exc:  # a failing webhook never loses the alert itself
                    status = f"failed: {type(exc).__name__}"
                self.conn.execute(
                    "UPDATE alerts SET webhook_status=? WHERE change_id=? AND rule_id=?",
                    (status, change_id, m["rule_id"]),
                )

    # ------------------------------------------------------------------- tick
    async def tick(self) -> list[dict[str, Any]]:
        now = self.clock()
        due = [
            r["id"]
            for r in self.conn.execute(
                "SELECT id FROM sources WHERE enabled=1 AND (last_run_at IS NULL OR last_run_at + interval_s <= ?)",
                (now,),
            )
        ]
        sem = asyncio.Semaphore(self.settings.concurrency)

        async def one(sid: int) -> dict[str, Any]:
            async with sem:
                try:
                    return await self.run_source(sid)
                except Exception as exc:
                    log.exception("run_source failed for %s", sid)
                    return {"source_id": sid, "outcome": "error", "detail": str(exc), "changes": []}

        results = await asyncio.gather(*(one(s) for s in due))
        await self.judge_pending()
        db.prune_snapshots(self.conn, self.settings.retention_days, now)
        return list(results)
