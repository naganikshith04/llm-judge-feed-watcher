"""httpx fetcher with SSRF checks on every hop, robots.txt, size cap and per-host pacing."""
from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Callable
from urllib.parse import urljoin, urlsplit

import httpx
from protego import Protego

from . import netguard
from .config import ROBOTS_TOKEN, Settings
from .netguard import BlockedTarget

REDIRECT_CODES = {301, 302, 303, 307, 308}
ROBOTS_TTL_S = 3600


class TooLarge(Exception):
    pass


class TooManyRedirects(Exception):
    pass


class RobotsDenied(Exception):
    pass


@dataclass
class FetchResult:
    outcome: str  # ok | not_modified | blocked | robots | too_large | throttled | error
    status_code: int | None = None
    body: bytes = b""
    etag: str | None = None
    last_modified: str | None = None
    detail: str = ""
    encoding: str | None = None


@dataclass
class _Raw:
    status: int
    headers: httpx.Headers
    body: bytes
    encoding: str | None


class Fetcher:
    def __init__(
        self,
        settings: Settings,
        transport: httpx.AsyncBaseTransport | None = None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.settings = settings
        self.transport = transport
        self.clock = clock
        self._next_ok: dict[str, float] = {}
        self._fails: dict[str, int] = {}
        self._robots: dict[str, tuple[float, Protego]] = {}

    # -- pacing ---------------------------------------------------------
    def _succeed(self, host: str) -> None:
        self._fails[host] = 0
        self._next_ok[host] = self.clock() + self.settings.min_host_interval_s

    def _fail(self, host: str, retry_after: float = 0.0) -> None:
        fails = self._fails.get(host, 0) + 1
        self._fails[host] = fails
        base = max(self.settings.min_host_interval_s, 60)
        delay = min(86400.0, base * (2 ** (fails - 1)))
        self._next_ok[host] = self.clock() + max(delay, retry_after)

    # -- robots ---------------------------------------------------------
    async def _robots_allows(self, client: httpx.AsyncClient, url: str) -> bool:
        parts = urlsplit(url)
        origin = f"{parts.scheme}://{parts.netloc}"
        cached = self._robots.get(origin)
        now = self.clock()
        if cached is None or now - cached[0] > ROBOTS_TTL_S:
            raw = await self._get(client, origin + "/robots.txt", {}, check_robots=False)
            if raw.status == 200:
                parser = Protego.parse(raw.body.decode("utf-8", "replace"))
            elif raw.status >= 500:
                parser = Protego.parse("User-agent: *\nDisallow: /")
            else:
                parser = Protego.parse("")
            self._robots[origin] = (now, parser)
            cached = self._robots[origin]
        return bool(cached[1].can_fetch(url, ROBOTS_TOKEN))

    # -- low level GET with manual redirects ------------------------------
    async def _get(
        self, client: httpx.AsyncClient, url: str, headers: dict[str, str], check_robots: bool = True
    ) -> _Raw:
        current = url
        limit = self.settings.max_response_bytes
        for hop in range(self.settings.max_redirects + 1):
            netguard.check_url(current, self.settings.ssrf_allowlist)
            if check_robots and not await self._robots_allows(client, current):
                raise RobotsDenied(f"robots.txt disallows {current}")
            async with client.stream("GET", current, headers=headers) as resp:
                location = resp.headers.get("location")
                if resp.status_code in REDIRECT_CODES and location:
                    if hop >= self.settings.max_redirects:
                        raise TooManyRedirects(f"more than {self.settings.max_redirects} redirects")
                    current = urljoin(current, location)
                    continue
                declared = resp.headers.get("content-length", "")
                if declared.isdigit() and int(declared) > limit:
                    raise TooLarge(f"declared size {declared} exceeds {limit} bytes")
                chunks: list[bytes] = []
                total = 0
                async for chunk in resp.aiter_bytes():
                    total += len(chunk)
                    if total > limit:
                        raise TooLarge(f"body exceeds {limit} bytes")
                    chunks.append(chunk)
                return _Raw(resp.status_code, resp.headers, b"".join(chunks), resp.charset_encoding)
        raise TooManyRedirects(f"more than {self.settings.max_redirects} redirects")

    # -- public ----------------------------------------------------------
    async def fetch(
        self, url: str, etag: str | None = None, last_modified: str | None = None
    ) -> FetchResult:
        try:
            netguard.check_url(url, self.settings.ssrf_allowlist)
        except BlockedTarget as exc:
            return FetchResult("blocked", detail=str(exc))
        host = netguard.host_of(url)
        now = self.clock()
        wait = self._next_ok.get(host, 0.0) - now
        if wait > 0:
            return FetchResult("throttled", detail=f"per-host interval: retry in {int(wait) + 1}s")
        headers = {"Accept": "application/rss+xml, application/atom+xml, text/html;q=0.8, */*;q=0.5"}
        if etag:
            headers["If-None-Match"] = etag
        if last_modified:
            headers["If-Modified-Since"] = last_modified
        timeout = httpx.Timeout(self.settings.fetch_timeout_s)
        try:
            async with httpx.AsyncClient(
                transport=self.transport,
                timeout=timeout,
                follow_redirects=False,
                headers={"User-Agent": self.settings.user_agent},
            ) as client:
                raw = await self._get(client, url, headers)
        except BlockedTarget as exc:
            return FetchResult("blocked", detail=str(exc))
        except RobotsDenied as exc:
            return FetchResult("robots", detail="robots.txt disallows this URL")
        except TooLarge as exc:
            self._succeed(host)
            return FetchResult("too_large", detail=str(exc))
        except TooManyRedirects as exc:
            self._fail(host)
            return FetchResult("error", detail=str(exc))
        except httpx.HTTPError as exc:
            self._fail(host)
            return FetchResult("error", detail=f"{type(exc).__name__}: {exc}")

        if raw.status == 304:
            self._succeed(host)
            return FetchResult("not_modified", 304, etag=etag, last_modified=last_modified)
        if raw.status == 429 or raw.status >= 500:
            retry = raw.headers.get("retry-after", "")
            self._fail(host, float(retry) if retry.isdigit() else 0.0)
            return FetchResult("error", raw.status, detail=f"HTTP {raw.status}; backing off")
        if raw.status >= 400:
            self._succeed(host)
            return FetchResult("error", raw.status, detail=f"HTTP {raw.status}")
        self._succeed(host)
        return FetchResult(
            "ok",
            raw.status,
            body=raw.body,
            etag=raw.headers.get("etag"),
            last_modified=raw.headers.get("last-modified"),
            encoding=raw.encoding,
        )
