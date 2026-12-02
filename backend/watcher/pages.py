"""Text extraction, normalization and the deterministic pre-filter (no LLM involved)."""
from __future__ import annotations

import difflib
import hashlib
import re
import unicodedata
from dataclasses import dataclass

from bs4 import BeautifulSoup

MAX_DIFF_BYTES = 24 * 1024
TRUNC_MARKER = "\n… [diff truncated at 24576 bytes]"
DIFF_HEADERS = ("--- before", "+++ after")

_HTML_RE = re.compile(r"<[A-Za-z/!][^>]*>")
_HIDDEN_STYLE = re.compile(r"display\s*:\s*none|visibility\s*:\s*hidden", re.I)
_DROP = ["script", "style", "nav", "footer", "noscript", "template", "head"]
_BLOCK = [
    "p", "div", "li", "ul", "ol", "h1", "h2", "h3", "h4", "h5", "h6", "section", "article",
    "header", "main", "tr", "table", "blockquote", "pre", "aside", "form",
]

_MONTH = r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?"
_VOLATILE = [
    # ISO date-times and RFC 822 / "Jan 2, 2006 3:04 PM" stamps (a date with no time is kept)
    re.compile(r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:?\d{2})?"),
    re.compile(
        r"(?:(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)[a-z]*,?\s+)?\d{1,2}\s+" + _MONTH
        + r"\s+\d{4}\s+\d{1,2}:\d{2}(?::\d{2})?\s*(?:GMT|UTC|[+-]\d{4})?"
    ),
    re.compile(_MONTH + r"\s+\d{1,2},?\s+\d{4},?\s+\d{1,2}:\d{2}(?::\d{2})?\s?(?:[AaPp][Mm])?"),
    re.compile(r"\b\d{1,2}:\d{2}(?::\d{2})?(?:\s?[AaPp][Mm])?\b"),
    # relative times
    re.compile(r"\b\d+\s+(?:second|minute|hour|day|week|month|year)s?\s+ago\b", re.I),
    re.compile(r"\bjust now\b", re.I),
    # counters
    re.compile(
        r"\b\d[\d,\.]*\s*[kKmM]?\s+(?:views?|likes?|shares?|comments?|reads?|visitors?|followers?|downloads?|upvotes?)\b"
    ),
    re.compile(
        r"\b(?:views?|likes?|shares?|visitors?|followers?|downloads?)\s*[:=]\s*\d[\d,\.]*[kKmM]?\b", re.I
    ),
    # CSRF-like tokens and long opaque strings
    re.compile(r"\b(?:csrf|xsrf|nonce|authenticity_token|_token)[\w\-]*\s*[=:]\s*[\w\-\.]+", re.I),
    re.compile(r"\b[A-Za-z0-9_\-]{32,}\b"),
    # cache-busting query parameters
    re.compile(r"[?&](?:v|ver|version|rev|ts|t|_|cb|cachebust|nocache|cache)=[\w.\-]+", re.I),
]


def content_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def extract_text(raw: str) -> str:
    """Visible text of an HTML document; plain text passes through unchanged."""
    if not _HTML_RE.search(raw):
        return raw
    soup = BeautifulSoup(raw, "html.parser")
    for el in soup.find_all(_DROP):
        if not getattr(el, "decomposed", False):
            el.decompose()
    for el in soup.find_all(True):
        if getattr(el, "decomposed", False):
            continue
        attrs = el.attrs or {}
        style = attrs.get("style", "")
        if isinstance(style, list):
            style = " ".join(style)
        if (
            "hidden" in attrs
            or attrs.get("aria-hidden") == "true"
            or attrs.get("type") == "hidden"
            or _HIDDEN_STYLE.search(style)
        ):
            el.decompose()
    for el in soup.find_all(_BLOCK):
        el.insert(0, "\n")
        el.append("\n")
    for br in soup.find_all("br"):
        br.replace_with("\n")
    return soup.get_text("")


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    lines: list[str] = []
    for line in text.splitlines():
        for pattern in _VOLATILE:
            line = pattern.sub("", line)
        line = re.sub(r"\s+", " ", line).strip()
        if line:
            lines.append(line)
    return "\n".join(lines)


def build_diff(before_norm: str, after_norm: str, context: int = 3, cap: int = MAX_DIFF_BYTES) -> tuple[str, float]:
    bl, al = before_norm.splitlines(), after_norm.splitlines()
    diff = "\n".join(difflib.unified_diff(bl, al, "before", "after", n=context, lineterm=""))
    matcher = difflib.SequenceMatcher(None, bl, al, autojunk=False)
    changed = 0
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag != "equal":
            changed += sum(len(x) for x in bl[i1:i2]) + sum(len(x) for x in al[j1:j2])
    ratio = min(1.0, changed / max(len(before_norm) + len(after_norm), 1))
    data = diff.encode("utf-8")
    if len(data) > cap:
        diff = data[:cap].decode("utf-8", "ignore") + TRUNC_MARKER
    return diff, ratio


@dataclass
class Classification:
    status: str  # prefiltered | pending_judge
    reason: str | None
    diff: str
    ratio: float
    before_norm: str
    after_norm: str


def classify(before_raw: str, after_raw: str) -> Classification | None:
    """Return None when nothing changed, otherwise how the change should be handled."""
    if content_hash(before_raw) == content_hash(after_raw):
        return None
    nb = normalize(extract_text(before_raw))
    na = normalize(extract_text(after_raw))
    if nb == na:
        return Classification(
            "prefiltered",
            "only whitespace, markup or volatile tokens (timestamps, counters, relative times, "
            "tokens, cache-busters) changed",
            "",
            0.0,
            nb,
            na,
        )
    if sorted(nb.splitlines()) == sorted(na.splitlines()):
        return Classification(
            "prefiltered", "lines were reordered; none were added or removed", "", 0.0, nb, na
        )
    diff, ratio = build_diff(nb, na)
    return Classification("pending_judge", None, diff, ratio, nb, na)
