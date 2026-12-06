"""Pull live stories from RSS/Atom feeds into the database and analyze them.

Examples (run from Back-end/):
  python -m scripts.ingest_rss                       # BBC business/entertainment/politics/sport/tech feeds
  python -m scripts.ingest_rss --url https://example.com/feed.xml --limit 10
"""
import argparse
import json
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from database import SessionLocal, init_db  # noqa: E402
from utils.rss import ingest_feeds  # noqa: E402

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--url", action="append", help="feed URL (repeatable); default: BBC section feeds")
    p.add_argument("--limit", type=int, default=20, help="max stories per feed (default 20)")
    args = p.parse_args()
    init_db()
    with SessionLocal() as db:
        print(json.dumps(ingest_feeds(db, args.url, args.limit), indent=2))
