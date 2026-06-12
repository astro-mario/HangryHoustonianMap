"""
One-off backfill ingester for scraped historical Instagram posts.

Reads a JSON file of scraped posts (shortcode, caption, taken_at, image_url),
inserts them as pending FeedItems using the same shortcode dedupe as
POST /api/feed/backfill, then runs the standard pipeline
(extract -> geocode -> cache image -> store) serially with progress logs.

Run from the backend/ directory so relative data paths resolve:
    python scripts/ingest_backfill.py <path-to-scraped.json>
"""

import asyncio
import json
import logging
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.database import Base, SessionLocal, engine
from app.models import FeedItem
from app.services.pipeline import heal_missing_data, process_pending_items

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("ingest_backfill")

_SHORTCODE_RE = re.compile(r"instagram\.com/(?:p|reel)/([A-Za-z0-9_-]+)")


def insert_pending(db, posts: list[dict]) -> dict:
    """Same dedupe semantics as the /api/feed/backfill endpoint."""
    existing_links = [
        row[0] for row in db.query(FeedItem.link).filter(FeedItem.link.isnot(None))
    ]
    existing_codes: set[str] = set()
    for link in existing_links:
        match = _SHORTCODE_RE.search(link or "")
        if match:
            existing_codes.add(match.group(1))

    accepted = skipped_duplicates = skipped_invalid = 0
    for post in posts:
        code = post.get("code")
        caption = (post.get("caption") or "").strip()
        if not code or not caption:
            skipped_invalid += 1
            continue
        if code in existing_codes:
            skipped_duplicates += 1
            continue

        existing_codes.add(code)
        pub_date = (
            datetime.fromtimestamp(post["taken_at"], tz=timezone.utc)
            if post.get("taken_at")
            else None
        )
        db.add(
            FeedItem(
                id=f"backfill-{code}",
                post_text=caption,
                link=f"https://www.instagram.com/p/{code}",
                image_url=post.get("image_url"),
                pub_date=pub_date,
                processing_status="pending",
            )
        )
        accepted += 1

    db.commit()
    return {
        "accepted": accepted,
        "skipped_duplicates": skipped_duplicates,
        "skipped_invalid": skipped_invalid,
    }


async def main(json_path: str) -> None:
    posts = json.loads(Path(json_path).read_text(encoding="utf-8"))
    logger.info("Loaded %d scraped posts from %s", len(posts), json_path)

    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        summary = insert_pending(db, posts)
        logger.info(
            "Queued %(accepted)d new items (%(skipped_duplicates)d duplicates, "
            "%(skipped_invalid)d invalid/captionless)",
            summary,
        )

        result = await process_pending_items(db)
        logger.info(
            "Processing done - items: %d, restaurants created: %d, errors: %d",
            result["items_processed"],
            result["restaurants_created"],
            len(result["errors"]),
        )
        for err in result["errors"]:
            logger.error(err)

        healed = await heal_missing_data(db)
        logger.info("Heal pass - %s", healed)
    finally:
        db.close()


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: python scripts/ingest_backfill.py <scraped.json>")
    asyncio.run(main(sys.argv[1]))
