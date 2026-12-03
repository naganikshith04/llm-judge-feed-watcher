"""FastAPI app. JSON only: nothing here renders HTML."""
from __future__ import annotations

import asyncio
import json
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Callable, Literal

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field, field_validator, model_validator

from . import db, netguard
from .config import Settings
from .fetcher import Fetcher
from .judge import PROMPTS, PROMPT_VERSION, Judge, OllamaJudge
from .pipeline import Pipeline, WebhookSender
from .scheduler import Scheduler

ROOT = Path(__file__).resolve().parents[2]
Status = Literal["prefiltered", "pending_judge", "judged", "judge_failed"]


class SourceIn(BaseModel):
    kind: Literal["feed", "page"]
    url: str = Field(min_length=8, max_length=2000)
    goal: str = Field(default="", max_length=500)
    interval_s: int = Field(default=3600, ge=60, le=604800)
    enabled: bool = True
    owned_ack: bool = False

    @field_validator("url")
    @classmethod
    def _scheme(cls, v: str) -> str:
        if not v.lower().startswith(("http://", "https://")):
            raise ValueError("url must start with http:// or https://")
        return v.strip()


class RuleIn(BaseModel):
    name: str = Field(default="", max_length=100)
    source_id: int | None = None
    label: Literal["significant", "noise", "any"] = "any"
    min_confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    include: list[str] = Field(default_factory=list, max_length=20)
    exclude: list[str] = Field(default_factory=list, max_length=20)
    numeric_pct: float | None = Field(default=None, ge=0.0)
    hybrid: bool = False
    webhook_url: str | None = Field(default=None, max_length=2000)
    enabled: bool = True

    @field_validator("include", "exclude")
    @classmethod
    def _kw(cls, v: list[str]) -> list[str]:
        out = [k.strip() for k in v if k.strip()]
        if any(len(k) > 100 for k in out):
            raise ValueError("keywords are limited to 100 characters")
        return out


class CorrectionIn(BaseModel):
    user_label: Literal["significant", "noise"] | None


class ReplayIn(BaseModel):
    change_ids: list[int] | None = Field(default=None, max_length=500)
    source_id: int | None = None
    model: str | None = Field(default=None, max_length=100)
    prompt_version: str | None = Field(default=None, max_length=20)

    @model_validator(mode="after")
    def _need_target(self) -> "ReplayIn":
        if not self.change_ids and self.source_id is None:
            raise ValueError("provide change_ids or source_id")
        return self


def _score(label: str | None, conf: float | None) -> float:
    if label is None or conf is None:
        return 0.0
    return conf if label == "significant" else -conf


def _default_probe(settings: Settings) -> Callable[[], tuple[bool, list[str]]]:
    def probe() -> tuple[bool, list[str]]:
        try:
            import ollama

            resp = ollama.Client(host=settings.ollama_host, timeout=3).list()
            return True, [m["model"] for m in resp["models"]]
        except Exception:
            return False, []

    return probe


def create_app(
    settings: Settings | None = None,
    *,
    fetcher: Fetcher | None = None,
    judge: Judge | None = None,
    judge_factory: Callable[[str, str], Judge] | None = None,
    clock: Callable[[], float] = time.time,
    ollama_probe: Callable[[], tuple[bool, list[str]]] | None = None,
    webhook_sender: WebhookSender | None = None,
) -> FastAPI:
    settings = settings or Settings.from_env()
    conn = db.connect(settings.db_path)
    db.migrate(conn)
    fetcher = fetcher or Fetcher(settings, clock=clock)
    factory = judge_factory or (
        lambda model, pv: OllamaJudge(settings.ollama_host, model, prompt_version=pv)
    )
    judge = judge or factory(settings.model, PROMPT_VERSION)
    pipeline = Pipeline(conn, settings, fetcher, judge, clock, factory, webhook_sender)
    scheduler = Scheduler(pipeline, settings.tick_s)
    probe = ollama_probe or _default_probe(settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        task = asyncio.create_task(scheduler.run()) if settings.scheduler_enabled else None
        try:
            yield
        finally:
            scheduler.stop()
            if task is not None:
                try:
                    await asyncio.wait_for(task, timeout=10)
                except asyncio.TimeoutError:
                    task.cancel()

    app = FastAPI(title="llm-judge-feed-watcher", lifespan=lifespan)
    app.state.settings = settings
    app.state.conn = conn
    app.state.pipeline = pipeline
    app.state.scheduler = scheduler
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(
            dict.fromkeys(
                [
                    settings.dashboard_origin,
                    # `next dev -H 127.0.0.1` prints this URL, so accept it too.
                    settings.dashboard_origin.replace("//localhost:", "//127.0.0.1:"),
                ]
            )
        ),
        allow_methods=["GET", "POST", "PUT", "DELETE"],
        allow_headers=["Content-Type"],
    )

    # ---------------------------------------------------------------- helpers
    def q1(sql: str, *args: Any):
        return conn.execute(sql, args).fetchone()

    def source_dict(r) -> dict:
        d = dict(r)
        for k in ("enabled", "owned_ack", "demo"):
            d[k] = bool(d[k])
        lc = q1("SELECT fetched_at, outcome, detail FROM fetch_log WHERE source_id=? ORDER BY id DESC LIMIT 1", r["id"])
        d["last_check"] = dict(lc) if lc else None
        d["change_count"] = q1("SELECT COUNT(*) FROM changes WHERE source_id=?", r["id"])[0]
        return d

    def need_source(source_id: int):
        r = q1("SELECT * FROM sources WHERE id=?", source_id)
        if r is None:
            raise HTTPException(404, "source not found")
        return r

    def guard_source(body: SourceIn) -> None:
        if body.kind == "page" and not body.owned_ack:
            raise HTTPException(422, "owned_ack must be true for pages: confirm you own the page or have permission to check it")
        try:
            netguard.check_url(body.url, settings.ssrf_allowlist)
        except netguard.BlockedTarget as exc:
            raise HTTPException(400, f"URL refused: {exc}") from exc

    def change_summary(r) -> dict:
        d = {k: r[k] for k in (
            "id", "source_id", "entry_key", "status", "label", "confidence", "reason", "user_label",
            "norm_ratio", "created_at", "prefilter_reason", "model", "prompt_version")}
        d["alerted"] = bool(r["alerted"])
        d["diff_preview"] = (r["diff"] or "")[:240]
        return d

    def change_detail(change_id: int) -> dict:
        r = q1("SELECT c.*, EXISTS(SELECT 1 FROM alerts a WHERE a.change_id=c.id) AS alerted FROM changes c WHERE c.id=?", change_id)
        if r is None:
            raise HTTPException(404, "change not found")
        d = dict(r)
        d["alerted"] = bool(d["alerted"])
        d["verdicts"] = [dict(v) for v in conn.execute("SELECT * FROM verdicts WHERE change_id=? ORDER BY id", (change_id,))]
        d["alerts"] = [dict(a) for a in conn.execute("SELECT * FROM alerts WHERE change_id=? ORDER BY id", (change_id,))]
        src = q1("SELECT goal, url, kind, demo FROM sources WHERE id=?", r["source_id"])
        d["source"] = {"goal": src["goal"], "url": src["url"], "kind": src["kind"], "demo": bool(src["demo"])}
        return d

    def rule_dict(r) -> dict:
        return {
            "id": r["id"], "name": r["name"], "source_id": r["source_id"], "label": r["label"],
            "min_confidence": r["min_confidence"], "include": json.loads(r["include_json"]),
            "exclude": json.loads(r["exclude_json"]), "numeric_pct": r["numeric_pct"],
            "hybrid": bool(r["hybrid"]), "webhook_url": r["webhook_url"], "enabled": bool(r["enabled"]),
        }

    def guard_rule(body: RuleIn) -> None:
        if body.source_id is not None:
            need_source(body.source_id)
        if body.webhook_url:
            if not settings.webhook_secret:
                raise HTTPException(422, "set WATCHER_WEBHOOK_SECRET before using a webhook_url")
            try:
                netguard.check_url(body.webhook_url, settings.ssrf_allowlist)
            except netguard.BlockedTarget as exc:
                raise HTTPException(400, f"webhook URL refused: {exc}") from exc

    # ----------------------------------------------------------------- health
    @app.get("/health")
    async def health() -> dict:
        try:
            q1("SELECT 1")
            db_ok = True
        except Exception:
            db_ok = False
        reachable, models = await asyncio.to_thread(probe)
        want = settings.model
        present = reachable and (want in models or f"{want}:latest" in models)
        queued = q1("SELECT COUNT(*) FROM changes WHERE status='pending_judge'")[0]
        return {
            "db": db_ok,
            "ollama": {"reachable": reachable, "model": want, "model_present": present, "host": settings.ollama_host},
            "queued": queued,
        }

    # ---------------------------------------------------------------- sources
    @app.get("/sources")
    async def list_sources() -> list[dict]:
        return [source_dict(r) for r in conn.execute("SELECT * FROM sources ORDER BY id")]

    @app.post("/sources", status_code=201)
    async def create_source(body: SourceIn) -> dict:
        guard_source(body)
        cur = conn.execute(
            "INSERT INTO sources(kind,url,goal,interval_s,enabled,owned_ack,created_at) VALUES (?,?,?,?,?,?,?)",
            (body.kind, body.url, body.goal, body.interval_s, int(body.enabled), int(body.owned_ack), clock()),
        )
        return source_dict(need_source(cur.lastrowid))

    @app.get("/sources/{source_id}")
    async def get_source(source_id: int) -> dict:
        return source_dict(need_source(source_id))

    @app.put("/sources/{source_id}")
    async def update_source(source_id: int, body: SourceIn) -> dict:
        need_source(source_id)
        guard_source(body)
        conn.execute(
            "UPDATE sources SET kind=?, url=?, goal=?, interval_s=?, enabled=?, owned_ack=? WHERE id=?",
            (body.kind, body.url, body.goal, body.interval_s, int(body.enabled), int(body.owned_ack), source_id),
        )
        return source_dict(need_source(source_id))

    @app.delete("/sources/{source_id}", status_code=204)
    async def delete_source(source_id: int) -> None:
        need_source(source_id)
        conn.execute("DELETE FROM sources WHERE id=?", (source_id,))

    @app.post("/sources/{source_id}/run")
    async def run_source(source_id: int) -> dict:
        need_source(source_id)
        return await pipeline.run_source(source_id)

    # ---------------------------------------------------------------- changes
    @app.get("/changes")
    async def list_changes(
        source_id: int | None = None,
        label: Literal["significant", "noise", "unjudged"] | None = None,
        status: Status | None = None,
        alerted: bool | None = None,
        q: str | None = Query(default=None, max_length=200),
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
    ) -> dict:
        where, args = ["1=1"], []
        if source_id is not None:
            where.append("c.source_id=?"); args.append(source_id)
        if label == "unjudged":
            where.append("c.label IS NULL")
        elif label:
            where.append("c.label=?"); args.append(label)
        if status:
            where.append("c.status=?"); args.append(status)
        if alerted is not None:
            where.append(("" if alerted else "NOT ") + "EXISTS(SELECT 1 FROM alerts a WHERE a.change_id=c.id)")
        if q:
            esc = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            like = f"%{esc}%"
            where.append("(c.diff LIKE ? ESCAPE '\\' OR c.reason LIKE ? ESCAPE '\\' OR c.entry_key LIKE ? ESCAPE '\\')")
            args += [like, like, like]
        clause = " AND ".join(where)
        total = q1(f"SELECT COUNT(*) FROM changes c WHERE {clause}", *args)[0]
        rows = conn.execute(
            f"SELECT c.*, EXISTS(SELECT 1 FROM alerts a WHERE a.change_id=c.id) AS alerted "
            f"FROM changes c WHERE {clause} ORDER BY c.id DESC LIMIT ? OFFSET ?",
            (*args, limit, offset),
        ).fetchall()
        return {"items": [change_summary(r) for r in rows], "total": total, "limit": limit, "offset": offset}

    @app.get("/changes/{change_id}")
    async def get_change(change_id: int) -> dict:
        return change_detail(change_id)

    @app.post("/changes/{change_id}/correct")
    async def correct_change(change_id: int, body: CorrectionIn) -> dict:
        change_detail(change_id)
        conn.execute("UPDATE changes SET user_label=? WHERE id=?", (body.user_label, change_id))
        return change_detail(change_id)

    @app.get("/export/corrections", response_class=PlainTextResponse)
    async def export_corrections() -> PlainTextResponse:
        rows = conn.execute(
            "SELECT c.*, s.goal FROM changes c JOIN sources s ON s.id=c.source_id "
            "WHERE c.user_label IS NOT NULL ORDER BY c.id"
        ).fetchall()
        lines = []
        for r in rows:
            lines.append(json.dumps({
                "id": f"user-{r['id']}",
                "before": r["before"],
                "after": r["after"],
                "goal": r["goal"] or "Alert me about substantive changes.",
                "label": r["user_label"],
                "reason": f"Corrected by the user (judge said {r['label'] or 'nothing'}).",
                "category": "user_correction",
                "split": "unassigned",
                "source": {"type": "user_correction", "change_id": r["id"]},
            }, ensure_ascii=False))
        return PlainTextResponse("\n".join(lines) + ("\n" if lines else ""), media_type="application/x-ndjson")

    # ----------------------------------------------------------------- replay
    @app.post("/replay")
    async def replay(body: ReplayIn) -> dict:
        if body.prompt_version and body.prompt_version not in PROMPTS:
            raise HTTPException(422, f"unknown prompt_version; known: {sorted(PROMPTS)}")
        ids = body.change_ids or [
            r["id"] for r in conn.execute("SELECT id FROM changes WHERE source_id=? ORDER BY id", (body.source_id,))
        ]
        return await pipeline.replay(ids, body.model, body.prompt_version)

    # ------------------------------------------------------------------ rules
    @app.get("/rules")
    async def list_rules() -> list[dict]:
        return [rule_dict(r) for r in conn.execute("SELECT * FROM rules ORDER BY id")]

    @app.post("/rules", status_code=201)
    async def create_rule(body: RuleIn) -> dict:
        guard_rule(body)
        cur = conn.execute(
            "INSERT INTO rules(name,source_id,label,min_confidence,include_json,exclude_json,numeric_pct,hybrid,webhook_url,enabled,created_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (body.name, body.source_id, body.label, body.min_confidence, json.dumps(body.include),
             json.dumps(body.exclude), body.numeric_pct, int(body.hybrid), body.webhook_url, int(body.enabled), clock()),
        )
        return rule_dict(q1("SELECT * FROM rules WHERE id=?", cur.lastrowid))

    @app.put("/rules/{rule_id}")
    async def update_rule(rule_id: int, body: RuleIn) -> dict:
        if q1("SELECT id FROM rules WHERE id=?", rule_id) is None:
            raise HTTPException(404, "rule not found")
        guard_rule(body)
        conn.execute(
            "UPDATE rules SET name=?,source_id=?,label=?,min_confidence=?,include_json=?,exclude_json=?,"
            "numeric_pct=?,hybrid=?,webhook_url=?,enabled=? WHERE id=?",
            (body.name, body.source_id, body.label, body.min_confidence, json.dumps(body.include),
             json.dumps(body.exclude), body.numeric_pct, int(body.hybrid), body.webhook_url, int(body.enabled), rule_id),
        )
        return rule_dict(q1("SELECT * FROM rules WHERE id=?", rule_id))

    @app.delete("/rules/{rule_id}", status_code=204)
    async def delete_rule(rule_id: int) -> None:
        if q1("SELECT id FROM rules WHERE id=?", rule_id) is None:
            raise HTTPException(404, "rule not found")
        conn.execute("DELETE FROM rules WHERE id=?", (rule_id,))

    @app.get("/alerts")
    async def list_alerts(limit: int = Query(default=50, ge=1, le=200), offset: int = Query(default=0, ge=0)) -> dict:
        rows = conn.execute(
            "SELECT a.id, a.change_id, a.rule_id, a.reason, a.created_at, a.webhook_status, "
            "c.source_id, c.label, c.confidence, c.entry_key FROM alerts a JOIN changes c ON c.id=a.change_id "
            "ORDER BY a.id DESC LIMIT ? OFFSET ?",
            (limit, offset),
        ).fetchall()
        total = q1("SELECT COUNT(*) FROM alerts")[0]
        return {"items": [dict(r) for r in rows], "total": total}

    # ----------------------------------------------------------------- series
    @app.get("/series/{source_id}")
    async def series(source_id: int, bucket_s: int = Query(default=0, ge=0, le=604800)) -> dict:
        need_source(source_id)
        rows = conn.execute(
            "SELECT id, created_at, norm_ratio, label, confidence, status FROM changes WHERE source_id=? ORDER BY created_at, id",
            (source_id,),
        ).fetchall()
        points = [
            {"id": r["id"], "t": r["created_at"], "magnitude": r["norm_ratio"], "label": r["label"],
             "confidence": r["confidence"], "score": _score(r["label"], r["confidence"]), "status": r["status"]}
            for r in rows
        ]
        if bucket_s > 0:
            best: dict[int, dict] = {}
            for p in points:
                k = int(p["t"] // bucket_s)
                if k not in best or abs(p["score"]) > abs(best[k]["score"]):
                    best[k] = p
            points = [best[k] for k in sorted(best)]
        return {"source_id": source_id, "bucket_s": bucket_s, "points": points}

    # ------------------------------------------------------------------- eval
    @app.get("/eval/results")
    async def eval_results() -> dict:
        folder = Path(settings.eval_results_dir) if settings.eval_results_dir else ROOT / "eval" / "results"
        out = []
        if folder.is_dir():
            for f in sorted(folder.glob("*.json")):
                try:
                    data = json.loads(f.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    continue
                if data.get("split") == "heldout":
                    data["file"] = f.name
                    out.append(data)
        return {"results": out}

    return app
