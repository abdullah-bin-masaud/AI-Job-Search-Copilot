"""Shared helpers for the free job feeds: polite HTTP, HTML-to-text, one normalized job shape."""
import html
import json
import re
import time
import urllib.request
from html.parser import HTMLParser

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) JobApplier/1.0 (personal job search; low volume)"


class FeedError(Exception):
    """A source failed (network, layout or API change). Other sources keep running."""


def get(url: str, timeout: int = 25, max_bytes: int = 12_000_000) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json, text/xml, */*"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read(max_bytes).decode("utf-8", "replace")
    except Exception as e:  # noqa: BLE001 - every failure becomes one FeedError for the caller
        raise FeedError(f"{type(e).__name__}: {e}") from e


def get_json(url: str, **kw):
    text = get(url, **kw)
    try:
        return json.loads(text)
    except ValueError as e:
        raise FeedError(f"not JSON from {url[:60]}: {e}") from e


class _Text(HTMLParser):
    BLOCK = {"p", "br", "li", "div", "h1", "h2", "h3", "h4", "tr", "ul", "ol"}

    def __init__(self):
        super().__init__()
        self.out, self.skip = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.skip += 1
        elif tag in self.BLOCK:
            self.out.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style") and self.skip:
            self.skip -= 1

    def handle_data(self, data):
        if not self.skip:
            self.out.append(data)


def html_to_text(s: str, limit: int = 8000) -> str:
    if not s:
        return ""
    if "&lt;" in s and "<" not in s[:200]:  # some feeds double-escape their HTML
        s = html.unescape(s)
    p = _Text()
    try:
        p.feed(s)
        text = "".join(p.out)
    except Exception:  # malformed markup: fall back to tag stripping
        text = re.sub(r"<[^>]+>", " ", s)
    text = html.unescape(text)
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n", text).strip()
    return text[:limit]


def job(source: str, external_id, title: str, company: str, url: str, location: str = "",
        description: str = "", apply_url: str = "", remote: bool | None = None, posted: str = "",
        tags: list | None = None) -> dict:
    """The one job shape every source returns."""
    return {"source": source, "external_id": str(external_id or ""), "title": (title or "").strip()[:200],
            "company": (company or "").strip()[:120], "url": url or apply_url or "", "apply_url": apply_url or url or "",
            "location": (location or "").strip()[:200], "description": description or "", "remote": remote,
            "posted": posted or "", "tags": [str(t) for t in (tags or [])][:15]}


def iso_from_epoch(v) -> str:
    try:
        v = float(v)
        if v > 1e12:  # milliseconds
            v /= 1000
        return time.strftime("%Y-%m-%d", time.gmtime(v))
    except (TypeError, ValueError):
        return ""
