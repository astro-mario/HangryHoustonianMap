"""
POST /api/feed/refresh  — manually trigger an RSS processing run
GET  /api/feed/status   — feed health + DB stats
"""

import logging

from fastapi import APIRouter, Depends
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models import FeedItem, Restaurant
from app.schemas import FeedRefreshResponse, FeedStatusResponse
from app.services.pipeline import run_pipeline

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/feed", tags=["feed"])


@router.post("/refresh", response_model=FeedRefreshResponse)
async def refresh_feed(db: Session = Depends(get_db)):
    """
    Trigger an immediate RSS fetch → extract → geocode → store cycle.
    Safe to call at any time; new GUIDs are deduplicated.
    """
    logger.info("Manual feed refresh triggered via API")
    result = await run_pipeline(db)
    return FeedRefreshResponse(
        status="ok",
        new_items_found=result["new_items_found"],
        restaurants_created=result["restaurants_created"],
        errors=result["errors"],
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
        pending_items=status_counts.get("pending", 0),
        processed_items=status_counts.get("processed", 0)
        + status_counts.get("skipped", 0),
        error_items=status_counts.get("error", 0),
        total_restaurants=db.query(func.count(Restaurant.id)).scalar() or 0,
        last_fetched_at=last_fetched,
    )
