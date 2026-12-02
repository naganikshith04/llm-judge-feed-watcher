"""Canned local feed/page server with scripted edits, plus a deterministic demo judge.

Everything served here is demo data. The HeuristicJudge is a keyword/number rule used only
when no Ollama model is available; it is not an LLM and its labels are not evaluation results.
"""
from __future__ import annotations

import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .judge import JudgeResult, Verdict
from .rules import max_numeric_change, split_diff

ITEMS = {
    "g1": ("Pricing update", "The Pro plan costs $19 per month.", "Mon, 01 Jun 2026 10:00:00 GMT"),
    "g2": ("Maintenance window", "Scheduled maintenance on Sunday.", "Mon, 01 Jun 2026 11:00:00 GMT"),
    "g3": ("Release 1.2", "Release 1.2 adds dark mode.", "Mon, 01 Jun 2026 12:00:00 GMT"),
}


def render_feed(step: int) -> str:
    items = dict(ITEMS)
    order = ["g1", "g2", "g3"]
    build = "Mon, 01 Jun 2026 13:00:00 GMT"
    if step >= 1:
        order = ["g3", "g2", "g1"]  # reordered, new lastBuildDate
        build = "Mon, 01 Jun 2026 13:30:00 GMT"
        title, body, _ = items["g3"]
        items["g3"] = (title, body, "Mon, 01 Jun 2026 12:45:00 GMT")  # timestamp-only update
    if step >= 2:
        title, _, pub = items["g1"]
        items["g1"] = (title, "The Pro plan costs $29 per month.", pub)
        title, _, pub = items["g2"]
        items["g2"] = (title, "We have scheduled maintenance on Sunday.", pub)
    parts = []
    for guid in order:
        title, body, pub = items[guid]
        parts.append(
            f"<item><title>{title}</title><guid>{guid}</guid>"
            f"<link>http://demo.invalid/{guid}</link><description>{body}</description>"
            f"<pubDate>{pub}</pubDate></item>"
        )
    return (
        '<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel>'
        f"<title>Demo changelog</title><link>http://demo.invalid/</link><description>Demo data</description>"
        f"<lastBuildDate>{build}</lastBuildDate>{''.join(parts)}</channel></rss>"
    )


def render_page(step: int) -> str:
    stamp = ["2026-01-01T10:00:00Z", "2026-01-01T10:30:00Z", "2026-01-01T11:00:00Z"][min(step, 2)]
    views = ["1,204", "1,310", "1,377"][min(step, 2)]
    status = "All systems operational." if step < 2 else "Degraded performance on the API."
    return (
        "<html><body><nav>Home | Docs</nav><h1>Status</h1>"
        f"<p>{status}</p><p>Updated {stamp}</p><p>{views} views</p>"
        "<footer>Demo page</footer></body></html>"
    )


def respond(path: str, step: int) -> tuple[int, str, bytes]:
    if path == "/feed.xml":
        return 200, "application/rss+xml; charset=utf-8", render_feed(step).encode()
    if path == "/page.html":
        return 200, "text/html; charset=utf-8", render_page(step).encode()
    if path == "/robots.txt":
        return 200, "text/plain", b"User-agent: *\nAllow: /\n"
    return 404, "text/plain", b"not found"


class DemoServer:
    def __init__(self, port: int = 0) -> None:
        self.step = 0
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802
                status, ctype, body = respond(self.path.split("?")[0], outer.step)
                self.send_response(status)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args) -> None:  # silence request logging
                pass

        self.httpd = ThreadingHTTPServer(("127.0.0.1", port), Handler)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    @property
    def port(self) -> int:
        return int(self.httpd.server_address[1])

    def start(self) -> "DemoServer":
        self.thread.start()
        return self

    def stop(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()


_NEG = re.compile(r"\b(degraded|outage|down|not|cancelled|canceled|deprecated|removed)\b", re.I)


class HeuristicJudge:
    """Deterministic stand-in for the LLM (demo flag only)."""

    model = "demo-heuristic"
    prompt_version = "demo"

    def judge(self, goal: str, diff: str) -> JudgeResult:
        added, removed = split_diff(diff)
        numeric = max_numeric_change(removed, added) > 0
        negation = bool(_NEG.search(added)) and not bool(_NEG.search(removed))
        if numeric or negation:
            v = Verdict(label="significant", reason="A number or an availability keyword changed.", confidence=0.9)
        else:
            v = Verdict(label="noise", reason="Wording changed but no number or status keyword did.", confidence=0.8)
        return JudgeResult(v, v.model_dump_json(), self.model, self.prompt_version)
