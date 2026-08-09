"""
POST /api/feed/refresh   - manually trigger an RSS processing run
GET  /api/feed/status    - feed health + DB stats
POST /api/feed/backfill  - ingest scraped historical posts (admin only)
"""

import logging
import re

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.config import settings
from app.database import SessionLocal, get_db
from app.models import FeedItem, Restaurant
from app.schemas import (
    BackfillRequest,
    BackfillResponse,
    FeedRefreshResponse,
    FeedStatusResponse,
)
from app.services.pipeline import heal_missing_data, process_pending_items, run_pipeline

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/feed", tags=["feed"])

# instagram.com/p/SHORTCODE/ or /reel/SHORTCODE/
_SHORTCODE_RE = re.compile(r"instagram\.com/(?:p|reel)/([A-Za-z0-9_-]+)")


def _require_admin():
    if not settings.enable_admin:
        raise HTTPException(status_code=403, detail="Admin endpoints are disabled")


@router.post("/refresh", response_model=FeedRefreshResponse)
async def refresh_feed(db: Session = Depends(get_db)):
    """
    Trigger an immediate RSS fetch -> extract -> geocode -> store cycle.
    Safe to call at any time; new GUIDs are deduplicated.
    """
    logger.info("Manual feed refresh triggered via API")
    result = await run_pipeline(db)
    return FeedRefreshResponse(
        status="ok",
        new_items_found=result["new_items_found"],
        restaurants_created=result["restaurants_created"],
        geocodes_healed=result.get("geocodes_healed", 0),
        images_cached=result.get("images_cached", 0),
        errors=result["errors"],
    )


async def _backfill_job():
    """Background task: process pending items, then heal. Own DB session."""
    db = SessionLocal()
    try:
        result = await process_pending_items(db)
        await heal_missing_data(db)
        logger.info(
            "Backfill job done - processed: %d, created: %d, errors: %d",
            result["items_processed"],
            result["restaurants_created"],
            len(result["errors"]),
        )
    except Exception as exc:
        logger.error("Backfill job failed: %s", exc, exc_info=True)
    finally:
        db.close()


@router.post("/backfill", response_model=BackfillResponse)
async def backfill_posts(
    payload: BackfillRequest,
    background: BackgroundTasks,
    db: Session = Depends(get_db),
):
    """
    Ingest historical Instagram posts scraped outside the RSS feed.

    Each post is deduplicated by its shortcode against existing feed items
    (both RSS-sourced and previously backfilled), queued as a pending
    FeedItem, and processed in the background through the exact same
    extract -> geocode -> cache pipeline as RSS items.

    Check GET /api/feed/status to watch pending_items drain as it works.
    """
    _require_admin()

    # Existing shortcodes, from feed item links and ids
    existing_links = [
        row[0] for row in db.query(FeedItem.link).filter(FeedItem.link.isnot(None))
    ]
    existing_codes: set[str] = set()
    for link in existing_links:
        match = _SHORTCODE_RE.search(link or "")
        if match:
            existing_codes.add(match.group(1))

    accepted = 0
    skipped_duplicates = 0
    skipped_invalid = 0

    for post in payload.posts:
        match = _SHORTCODE_RE.search(post.post_url or "")
        if not match or not (post.caption or "").strip():
            skipped_invalid += 1
            continue

        code = match.group(1)
        if code in existing_codes:
            skipped_duplicates += 1
            continue

        existing_codes.add(code)
        db.add(
            FeedItem(
                id=f"backfill-{code}",
                title=None,
                description_html=None,
                post_text=post.caption.strip(),
                link=f"https://www.instagram.com/p/{code}",
                image_url=post.image_url,
                pub_date=post.posted_at,
                processing_status="pending",
            )
        )
        accepted += 1

    db.commit()

    if accepted:
        background.add_task(_backfill_job)

    return BackfillResponse(
        status="processing" if accepted else "nothing_to_do",
        accepted=accepted,
        skipped_duplicates=skipped_duplicates,
        skipped_invalid=skipped_invalid,
    )


@router.get("/status", response_model=FeedStatusResponse)
def feed_status(db: Session = Depends(get_db)):
    """Return feed configuration and DB counts."""
    status_counts = dict(
        db.query(FeedItem.processing_status, func.count(FeedItem.id))
        .group_by(FeedItem.processing_status)
        .all()
    )

    last_fetched = (
        db.query(func.max(FeedItem.fetched_at)).scalar()
    )

    return FeedStatusResponse(
        feed_url=settings.rss_feed_url,
        poll_interval_minutes=settings.poll_interval_minutes,
        total_feed_items=sum(status_counts.values()),
        pending_items=status_counts.get("pending", 0)
        + status_counts.get("processing", 0),
        processed_items=status_counts.get("processed", 0)
        + status_counts.get("skipped", 0),
        error_items=status_counts.get("error", 0),
        total_restaurants=db.query(func.count(Restaurant.id)).scalar() or 0,
        last_fetched_at=last_fetched,
    )
