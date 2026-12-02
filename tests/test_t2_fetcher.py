import httpx

from helpers import FakeClock, run
from watcher.config import Settings
from watcher.fetcher import Fetcher

FEED = b"<rss version='2.0'><channel><title>t</title></channel></rss>"


def make(handler, clock=None, **kw):
    settings = Settings(
        min_host_interval_s=kw.get("interval", 0),
        max_response_bytes=kw.get("max", 1000),
        max_redirects=kw.get("redirects", 5),
        ssrf_allowlist=kw.get("allow", ()),
    )
    clock = clock or FakeClock()
    return Fetcher(settings, transport=httpx.MockTransport(handler), clock=clock), clock


def ok_handler(calls=None, robots=None):
    def handler(request: httpx.Request) -> httpx.Response:
        if calls is not None:
            calls.append(request)
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text=robots) if robots else httpx.Response(404)
        return httpx.Response(200, content=FEED, headers={"etag": '"v1"', "last-modified": "x"})

    return handler


def test_loopback_blocked_without_any_request(resolver):
    calls = []
    f, _ = make(ok_handler(calls))
    res = run(f.fetch("http://127.0.0.1/feed"))
    assert res.outcome == "blocked" and calls == []


def test_non_http_scheme_blocked(resolver):
    f, _ = make(ok_handler())
    assert run(f.fetch("file:///etc/passwd")).outcome == "blocked"
    assert run(f.fetch("ftp://example.test/x")).outcome == "blocked"


def test_public_name_resolving_to_private_blocked(resolver):
    resolver["sneaky.example"] = ["10.1.2.3"]
    calls = []
    f, _ = make(ok_handler(calls))
    res = run(f.fetch("http://sneaky.example/feed"))
    assert res.outcome == "blocked" and "10.1.2.3" in res.detail and calls == []


def test_metadata_and_link_local_blocked(resolver):
    f, _ = make(ok_handler())
    assert run(f.fetch("http://169.254.169.254/latest/meta-data")).outcome == "blocked"


def test_redirect_to_private_blocked(resolver):
    def handler(request):
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        return httpx.Response(302, headers={"location": "http://10.0.0.7/secret"})

    f, _ = make(handler)
    res = run(f.fetch("http://good.example/feed"))
    assert res.outcome == "blocked"


def test_allowlist_overrides_block(resolver):
    f, _ = make(ok_handler(), allow=("127.0.0.1",))
    res = run(f.fetch("http://127.0.0.1/feed"))
    assert res.outcome == "ok" and res.body == FEED


def test_too_many_redirects(resolver):
    def handler(request):
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        return httpx.Response(302, headers={"location": "/loop"})

    f, _ = make(handler, redirects=3)
    assert run(f.fetch("http://good.example/loop")).outcome == "error"


def test_oversize_body_aborts(resolver):
    def handler(request):
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        return httpx.Response(200, content=b"x" * 5000)

    f, _ = make(handler, max=1000)
    res = run(f.fetch("http://good.example/big"))
    assert res.outcome == "too_large" and res.body == b""


def test_conditional_get_304_is_not_modified(resolver):
    seen = {}

    def handler(request):
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        seen["inm"] = request.headers.get("if-none-match")
        seen["ims"] = request.headers.get("if-modified-since")
        return httpx.Response(304)

    f, _ = make(handler)
    res = run(f.fetch("http://good.example/f", etag='"v1"', last_modified="Mon, 01 Jun 2026 10:00:00 GMT"))
    assert res.outcome == "not_modified" and res.body == b""
    assert seen == {"inm": '"v1"', "ims": "Mon, 01 Jun 2026 10:00:00 GMT"}


def test_429_triggers_exponential_backoff(resolver):
    def handler(request):
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        return httpx.Response(429)

    f, clock = make(handler)
    assert run(f.fetch("http://good.example/f")).outcome == "error"
    clock.advance(30)
    assert run(f.fetch("http://good.example/f")).outcome == "throttled"
    clock.advance(31)  # past the first 60s delay
    assert run(f.fetch("http://good.example/f")).outcome == "error"
    clock.advance(61)  # second delay is 120s, so still throttled
    assert run(f.fetch("http://good.example/f")).outcome == "throttled"
    clock.advance(60)
    assert run(f.fetch("http://good.example/f")).outcome == "error"


def test_robots_disallow_blocks_fetch(resolver):
    calls = []
    f, _ = make(ok_handler(calls, robots="User-agent: *\nDisallow: /private"))
    blocked = run(f.fetch("http://good.example/private/feed"))
    assert blocked.outcome == "robots"
    assert all(c.url.path == "/robots.txt" for c in calls)
    assert run(f.fetch("http://good.example/public/feed")).outcome == "ok"


def test_robots_result_is_cached(resolver):
    calls = []
    f, _ = make(ok_handler(calls, robots="User-agent: *\nAllow: /"))
    run(f.fetch("http://good.example/a"))
    run(f.fetch("http://good.example/b"))
    assert sum(1 for c in calls if c.url.path == "/robots.txt") == 1


def test_per_host_interval_enforced_with_fake_clock(resolver):
    f, clock = make(ok_handler(), interval=900)
    assert run(f.fetch("http://good.example/a")).outcome == "ok"
    clock.advance(100)
    assert run(f.fetch("http://good.example/a")).outcome == "throttled"
    assert run(f.fetch("http://other.example/a")).outcome == "ok"  # other hosts are independent
    clock.advance(801)
    assert run(f.fetch("http://good.example/a")).outcome == "ok"


def test_user_agent_is_honest_and_generic(resolver):
    agents = []

    def handler(request):
        agents.append(request.headers["user-agent"])
        return httpx.Response(404) if request.url.path == "/robots.txt" else httpx.Response(200, content=FEED)

    f, _ = make(handler)
    run(f.fetch("http://good.example/a"))
    assert agents and all(a.startswith("llm-judge-feed-watcher/") and "@" not in a for a in agents)
