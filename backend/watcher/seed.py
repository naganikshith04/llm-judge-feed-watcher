"""Load demo data: python -m watcher.seed [--judge fake|ollama] [--serve | --serve-only]."""
from __future__ import annotations

import argparse
import asyncio
import time

from . import db
from .config import Settings
from .demo import DemoServer, HeuristicJudge
from .fetcher import Fetcher
from .judge import OllamaJudge
from .pipeline import Pipeline

DEMO_PORT = 8765


class StepClock:
    def __init__(self, start: float) -> None:
        self.t = start

    def __call__(self) -> float:
        return self.t

    def advance(self, seconds: float) -> None:
        self.t += seconds


async def seed(settings: Settings, judge_kind: str, server: DemoServer) -> dict[str, int]:
    conn = db.connect(settings.db_path)
    db.migrate(conn)
    if conn.execute("SELECT 1 FROM sources WHERE demo=1").fetchone():
        return {"skipped": 1}
    clock = StepClock(time.time() - 4 * 3600)
    judge = HeuristicJudge() if judge_kind == "fake" else OllamaJudge(settings.ollama_host, settings.model)
    base = f"http://127.0.0.1:{server.port}"
    pipeline = Pipeline(conn, settings, Fetcher(settings, clock=clock), judge, clock)
    ids = []
    for kind, path, goal, acked in (
        ("feed", "/feed.xml", "Alert me when prices or maintenance plans change", 0),
        ("page", "/page.html", "Alert me about outages or degraded service", 1),
    ):
        cur = conn.execute(
            "INSERT INTO sources(kind,url,goal,interval_s,enabled,owned_ack,demo,created_at) VALUES (?,?,?,?,?,?,1,?)",
            (kind, base + path, goal, 3600, 1, acked, clock()),
        )
        ids.append(cur.lastrowid)
    conn.execute(
        "INSERT INTO rules(name,source_id,label,min_confidence,hybrid,created_at,include_json,exclude_json) "
        "VALUES ('significant at 0.7+',NULL,'significant',0.7,0,?,'[]','[]')",
        (clock(),),
    )
    for step in range(3):
        server.step = step
        clock.advance(3600)
        for sid in ids:
            await pipeline.run_source(sid)
    total = conn.execute("SELECT COUNT(*) FROM changes").fetchone()[0]
    return {"sources": len(ids), "changes": total}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Seed demo data from a local scripted feed server.")
    p.add_argument("--judge", choices=["fake", "ollama"], default="fake")
    p.add_argument("--db", default=None, help="database path (default: WATCHER_DB_PATH)")
    p.add_argument("--port", type=int, default=DEMO_PORT)
    p.add_argument("--serve", action="store_true", help="keep serving the demo feed after seeding")
    p.add_argument("--serve-only", action="store_true", help="only serve the demo feed (final scripted state)")
    args = p.parse_args(argv)
    base = Settings.from_env()
    settings = Settings(
        **{**base.__dict__, "db_path": args.db or base.db_path, "min_host_interval_s": 0, "ssrf_allowlist": ("127.0.0.1",)}
    )
    try:
        server = DemoServer(args.port)
    except OSError as exc:
        # Port already taken (often a demo server from an earlier run).
        if args.serve_only:
            print(f"demo port {args.port} is already in use ({exc}); assuming a demo feed is already running")
            return 0
        print(f"demo port {args.port} is in use ({exc}); seeding on a free port instead")
        server = DemoServer(0)
    server.start()
    try:
        if args.serve_only:
            server.step = 2
        else:
            result = asyncio.run(seed(settings, args.judge, server))
            print(f"seed: {result} (judge={args.judge}); demo feed at http://127.0.0.1:{server.port}/feed.xml")
            server.step = 2
        if args.serve or args.serve_only:
            print("serving demo feed; press Ctrl+C to stop")
            while True:
                time.sleep(3600)
    except KeyboardInterrupt:
        pass
    finally:
        server.stop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
