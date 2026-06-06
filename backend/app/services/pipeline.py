"""
RSS processing pipeline — orchestrates all services.

Flow per run:
  1. Fetch the RSS feed (rss.fetch_feed)
  2. Filter out GUIDs already in the DB (deduplication)
  3. Persist new FeedItem rows with status=pending
  4. For each new item:
     a. Call Claude to extract restaurant(s)
     b. Geocode each extracted address
     c. Persist Restaurant rows
     d. Mark FeedItem as processed (or error)
  5. Return a summary dict

Designed to be called from:
  - The APScheduler background job
  - The POST /api/feed/refresh endpoint (manual trigger)
"""

import logging
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.models import FeedItem, Restaurant
from app.services import extractor, geocoder, rss

logger = logging.getLogger(__name__)


def _now() -> datetime:
    return datetime.now(timezone.utc)


async def run_pipeline(db: Session) -> dict:
    """
    Execute a full RSS → extract → geocode → store cycle.
    Returns a summary dict with keys: new_items_found, restaurants_created, errors.
    """
    errors: list[str] = []
    restaurants_created = 0

    # 1. Fetch feed
    try:
        items = await rss.fetch_feed()
    except Exception as exc:
        msg = f"Failed to fetch RSS feed: {exc}"
        logger.error(msg)
        return {"new_items_found": 0, "restaurants_created": 0, "errors": [msg]}

    # 2. Deduplicate against existing GUIDs
    existing_guids: set[str] = {
        row.id
        for row in db.query(FeedItem.id)
        .filter(FeedItem.id.in_([item.guid for item in items]))
        .all()
    }

    new_items = [item for item in items if item.guid not in existing_guids]
    logger.info(
        "Feed has %d items; %d are new", len(items), len(new_items)
    )

    if not new_items:
        return {"new_items_found": 0, "restaurants_created": 0, "errors": []}

    # 3. Persist new FeedItem rows
    db_items: list[FeedItem] = []
    for item in new_items:
        db_item = FeedItem(
            id=item.guid,
            title=item.title,
            description_html=item.description_html,
            post_text=item.post_text,
            link=item.link,
            image_url=item.image_url,
            pub_date=item.pub_date,
            processing_status="pending",
        )
        db.add(db_item)
        db_items.append(db_item)

    db.commit()

    # 4. Process each new item
    for db_item, raw_item in zip(db_items, new_items):
        db_item.processing_status = "processing"
        db.commit()

        try:
            # 4a. Claude extraction
            extracted = extractor.extract_restaurants(raw_item.post_text or "")

            if not extracted:
                db_item.processing_status = "skipped"
                db_item.processed_at = _now()
                db.commit()
                logger.info("Skipped item %s — no restaurants found", db_item.id)
                continue

            # 4b/4c. Geocode + persist each restaurant
            for restaurant_data in extracted:
                lat, lon = None, None
                geocoded_at = None

                if restaurant_data.address:
                    lat, lon = await geocoder.geocode_address(restaurant_data.address)
                    if lat is not None:
                        geocoded_at = _now()

                restaurant = Restaurant(
                    feed_item_id=db_item.id,
                    name=restaurant_data.name,
                    address=restaurant_data.address,
                    instagram_handle=restaurant_data.instagram_handle,
                    cuisine=restaurant_data.cuisine,
                    price_range=restaurant_data.price_range,
                    hours=restaurant_data.hours,
                    description=restaurant_data.description,
                    latitude=lat,
                    longitude=lon,
                    geocoded_at=geocoded_at,
                    post_url=raw_item.link,
                    image_url=raw_item.image_url,
                    pub_date=raw_item.pub_date,
                )
                db.add(restaurant)
                restaurants_created += 1

            db_item.processing_status = "processed"
            db_item.processed_at = _now()
            db.commit()
            logger.info(
                "Processed item %s → %d restaurant(s)", db_item.id, len(extracted)
            )

        except Exception as exc:
            db.rollback()
            msg = f"Error processing item {db_item.id}: {exc}"
            logger.error(msg, exc_info=True)
            errors.append(msg)

            db_item.processing_status = "error"
            db_item.processing_error = str(exc)
            db_item.processed_at = _now()
            db.commit()

    return {
        "new_items_found": len(new_items),
        "restaurants_created": restaurants_created,
        "errors": errors,
    }
