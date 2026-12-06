"""Live news ingestion from RSS 2.0 and Atom feeds (standard library only).

parse_feed() turns feed XML into article records the rest of the app understands;
ingest_feeds() fetches feeds, drops articles already stored (matched by URL) and
sends the new ones through the normal ingestion path (analysis, search index, topics).
"""
import html
import logging
import re
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urlparse, urlunparse

from sqlalchemy import select
from sqlalchemy.orm import Session

from database import Article

log = logging.getLogger(__name__)

# BBC section feeds, labelled with the BBC News dataset category they correspond to.
BBC_SECTION_FEEDS = {
    "business": "https://feeds.bbci.co.uk/news/business/rss.xml",
    "entertainment": "https://feeds.bbci.co.uk/news/entertainment_and_arts/rss.xml",
    "politics": "https://feeds.bbci.co.uk/news/politics/rss.xml",
    "sport": "https://feeds.bbci.co.uk/sport/rss.xml",
    "tech": "https://feeds.bbci.co.uk/news/technology/rss.xml",
}
DEFAULT_FEEDS = list(BBC_SECTION_FEEDS.values())

USER_AGENT = "AI-News-Intelligence-Platform/1.0 (+RSS reader)"
MAX_BYTES = 5_000_000
ATOM = "{http://www.w3.org/2005/Atom}"
_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")


def _text(el: ET.Element | None) -> str:
    if el is None:
        return ""
    raw = "".join(el.itertext())
    return _WS_RE.sub(" ", html.unescape(_TAG_RE.sub(" ", raw))).strip()


def _date(value: str) -> datetime | None:
    value = (value or "").strip()
    if not value:
        return None
    try:
        dt = parsedate_to_datetime(value)  # RSS: RFC 822
    except (TypeError, ValueError):
        try:
            dt = datetime.fromisoformat(value.replace("Z", "+00:00"))  # Atom: RFC 3339
        except ValueError:
            return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def canonical_url(url: str) -> str:
    """Drop query strings and fragments (tracking parameters) so the same story matches."""
    p = urlparse(url.strip())
    return urlunparse((p.scheme, p.netloc.lower(), p.path.rstrip("/"), "", "", ""))


def parse_feed(xml: bytes | str, source: str | None = None) -> list[dict]:
    """Parse RSS 2.0 or Atom XML into article dicts (title, content, url, source, published_at)."""
    root = ET.fromstring(xml)
    channel_title = _text(root.find("channel/title")) or _text(root.find(f"{ATOM}title"))
    source = source or channel_title or None

    records = []
    for item in root.iter("item"):  # RSS 2.0
        records.append({
            "title": _text(item.find("title")),
            "content": _text(item.find("{http://purl.org/rss/1.0/modules/content/}encoded"))
            or _text(item.find("description")),
            "url": _text(item.find("link")) or _text(item.find("guid")),
            "published_at": _date(_text(item.find("pubDate"))),
        })
    for entry in root.iter(f"{ATOM}entry"):  # Atom
        link = entry.find(f"{ATOM}link[@rel='alternate']")
        if link is None:
            link = entry.find(f"{ATOM}link")
        records.append({
            "title": _text(entry.find(f"{ATOM}title")),
            "content": _text(entry.find(f"{ATOM}content")) or _text(entry.find(f"{ATOM}summary")),
            "url": link.get("href", "") if link is not None else "",
            "published_at": _date(_text(entry.find(f"{ATOM}published")) or _text(entry.find(f"{ATOM}updated"))),
        })

    now = datetime.now(timezone.utc).replace(microsecond=0)
    out = []
    for r in records:
        if not r["title"]:
            continue
        r["content"] = r["content"] or r["title"]
        r["url"] = canonical_url(r["url"]) if r["url"] else None
        r["published_at"] = r["published_at"] or now
        r["source"] = source
        r["category"] = None  # unlabelled: the classifier fills predicted_category
        out.append(r)
    return out


def fetch_feed(url: str, timeout: float = 15) -> bytes:
    if urlparse(url).scheme not in ("http", "https"):
        raise ValueError(f"Only http(s) feed URLs are supported: {url}")
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read(MAX_BYTES)


def ingest_feeds(db: Session, urls: list[str] | None = None, limit_per_feed: int = 20, fetch=None) -> dict:
    """Fetch feeds, skip stories already stored, and ingest the rest. Returns per-feed counts."""
    from utils import ingest as ingest_service  # imported here to avoid a cycle

    fetch = fetch or fetch_feed  # looked up at call time so tests can patch it
    known = {u for u in db.scalars(select(Article.url).where(Article.url.is_not(None)))}
    new, feeds = [], []
    for url in urls or DEFAULT_FEEDS:
        report = {"url": url, "fetched": 0, "new": 0, "duplicates": 0, "error": None}
        try:
            items = parse_feed(fetch(url))[:limit_per_feed]
        except Exception as exc:  # network errors, bad XML, bad URL
            log.warning("Feed %s failed: %s", url, exc)
            report["error"] = str(exc)
            feeds.append(report)
            continue
        report["fetched"] = len(items)
        for it in items:
            if it["url"] and it["url"] in known:
                report["duplicates"] += 1
                continue
            if it["url"]:
                known.add(it["url"])
            new.append(it)
            report["new"] += 1
        feeds.append(report)

    if new:
        ingest_service.ingest(db, new, retrain=False)
    return {"inserted": len(new), "feeds": feeds}
