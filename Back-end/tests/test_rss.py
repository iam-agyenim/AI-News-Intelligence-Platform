from datetime import datetime, timezone
from pathlib import Path

from utils.rss import canonical_url, parse_feed

FIXTURES = Path(__file__).parent / "fixtures"
RSS = (FIXTURES / "sample_rss.xml").read_bytes()
ATOM = (FIXTURES / "sample_atom.xml").read_bytes()


def test_parse_rss_items():
    items = parse_feed(RSS)
    assert len(items) == 2  # the untitled item is skipped
    first = items[0]
    assert first["title"] == "Rovers win the cup final after a late penalty"
    assert first["content"].startswith("The striker scored")  # HTML stripped
    assert "<p>" not in first["content"]
    assert first["url"] == "https://news.example.com/sport/cup-final"  # tracking params dropped
    assert first["published_at"] == datetime(2026, 12, 5, 18, 30, tzinfo=timezone.utc)
    assert first["source"] == "Example Daily - Sport" and first["category"] is None


def test_parse_atom_entries():
    (entry,) = parse_feed(ATOM, source="Tech")
    assert entry["title"] == "New smartphone chip doubles battery life"
    assert entry["url"] == "https://tech.example.org/posts/chip"
    assert entry["content"].startswith("Engineers say")
    assert entry["published_at"].year == 2026 and entry["source"] == "Tech"


def test_canonical_url():
    assert canonical_url("https://BBC.co.uk/news/a1/?at_medium=RSS#top") == "https://bbc.co.uk/news/a1"


def test_ingest_rss_endpoint_dedupes(client, monkeypatch):
    from utils import rss

    feeds = {"https://feeds.example/sport.xml": RSS, "https://feeds.example/tech.xml": ATOM}

    def fake_fetch(url, timeout=15):
        if url not in feeds:
            raise OSError("unreachable")
        return feeds[url]

    monkeypatch.setattr(rss, "fetch_feed", fake_fetch)
    body = {"urls": [*feeds, "https://feeds.example/down.xml"]}

    first = client.post("/api/ingest/rss", json=body).json()
    assert first["inserted"] == 3
    assert first["feeds"][2]["error"] == "unreachable"

    second = client.post("/api/ingest/rss", json=body).json()
    assert second["inserted"] == 0 and second["feeds"][0]["duplicates"] == 2

    found = client.get("/api/articles", params={"q": "Rovers win the cup"}).json()["items"]
    assert found and found[0]["predicted_category"] == "sport" and found[0]["sentiment_label"]
