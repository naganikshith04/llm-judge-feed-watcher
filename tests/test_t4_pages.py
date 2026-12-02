import pytest

from watcher.pages import MAX_DIFF_BYTES, TRUNC_MARKER, classify, extract_text, normalize

CASES = [
    # name, before, after, expected status (None = no change at all)
    ("hash equal", "Price: $20", "Price: $20", None),
    ("whitespace only", "Hello world\nSecond line", "Hello   world\n\n  Second line  ", "prefiltered"),
    ("nfkc variants", "Ｐｒｉｃｅ １９ dollars", "Price 19 dollars", "prefiltered"),
    ("timestamp churn", "News\nUpdated 2026-03-01T09:00:00Z", "News\nUpdated 2026-03-02T11:30:15+01:00", "prefiltered"),
    ("rfc822 stamp", "Post\nMon, 01 Jun 2026 10:00:00 GMT", "Post\nTue, 02 Jun 2026 11:00:00 GMT", "prefiltered"),
    ("counter churn", "Nice post\n1,204 views 35 likes", "Nice post\n1,311 views 38 likes", "prefiltered"),
    ("relative time", "Posted 5 minutes ago by admin", "Posted 7 minutes ago by admin", "prefiltered"),
    ("cache buster", "Load http://x.test/a.css?v=123", "Load http://x.test/a.css?v=456", "prefiltered"),
    ("csrf token", "form csrf_token=abc123XYZ end", "form csrf_token=zzz999QQQ end", "prefiltered"),
    ("markup only", "<p>Price <b>$20</b> today</p>", "<p>Price <strong>$20</strong> today</p>", "prefiltered"),
    ("reordered items", "Items\nLinux\nmacOS\nWindows", "Items\nWindows\nLinux\nmacOS", "prefiltered"),
    ("price typo survives", "Pro plan: $19 per month", "Pro plan: $91 per month", "pending_judge"),
    ("negation flip survives", "The service is available.", "The service is not available.", "pending_judge"),
    ("date typo survives", "Ends 2026-09-14", "Ends 2026-09-18", "pending_judge"),
]


@pytest.mark.parametrize("name,before,after,expected", CASES, ids=[c[0] for c in CASES])
def test_classification_table(name, before, after, expected):
    cls = classify(before, after)
    if expected is None:
        assert cls is None
    else:
        assert cls is not None and cls.status == expected
        if expected == "prefiltered":
            assert cls.reason and cls.diff == ""
        else:
            assert cls.diff and 0 < cls.ratio <= 1


def test_oversize_diff_is_truncated_with_marker():
    before = "\n".join(f"alpha line number {i} " + "x" * 40 for i in range(2000))
    after = "\n".join(f"beta line number {i} " + "y" * 40 for i in range(2000))
    cls = classify(before, after)
    assert cls.status == "pending_judge"
    assert cls.diff.endswith(TRUNC_MARKER)
    assert len(cls.diff.encode()) <= MAX_DIFF_BYTES + len(TRUNC_MARKER.encode())


def test_extract_drops_script_style_nav_footer_hidden():
    html = (
        "<html><head><title>t</title><style>p{}</style></head><body><nav>Menu</nav>"
        "<script>var a=1;</script><p>Visible</p><p style='display:none'>Secret</p>"
        "<div hidden>Hidden</div><span aria-hidden='true'>Aria</span><footer>Foot</footer></body></html>"
    )
    text = normalize(extract_text(html))
    assert text == "Visible"


def test_normalize_keeps_dates_without_time():
    assert "2026-09-14" in normalize("Ends 2026-09-14")


def test_diff_has_bounded_context():
    before = "\n".join(f"line {i}" for i in range(100))
    after = before.replace("line 50", "line fifty")
    cls = classify(before, after)
    assert cls.diff.count("\n") < 20
