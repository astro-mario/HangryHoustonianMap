"""
RSS processing pipeline - orchestrates all services.

Flow per run:
  1. Fetch the RSS feed (rss.fetch_feed)
  2. Filter out GUIDs already in the DB (deduplication)
  3. Persist new FeedItem rows with status=pending
  4. Process every pending item (incl. backfilled ones):
     a. Call Claude to extract restaurant(s)
     b. Geocode each extracted address (with fallback chain)
     c. Cache the post photo locally (Instagram CDN URLs expire)
     d. Persist Restaurant rows
     e. Mark FeedItem as processed / skipped / error
  5. Self-heal: retry geocodes/images that failed on previous runs
  6. Return a summary dict

Called from:
  - The APScheduler background job
  - POST /api/feed/refresh (manual trigger)
  - POST /api/feed/backfill (inserts pending items, then process_pending_items)
"""

import logging
from datetime import datetime, timezone

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models import FeedItem, Restaurant
from app.services import extractor, geocoder, images, rss

logger = logging.getLogger(__name__)

# Cap per-run retries so a backlog of bad addresses can't stall a poll cycle
# (each Nominatim call costs >=1.1s due to the rate limit)
_MAX_HEAL_GEOCODES = 10
_MAX_HEAL_IMAGES = 25


def _now() -> datetime:
    return datetime.now(timezone.utc)


async def _process_item(db: Session, db_item: FeedItem) -> int:
    """
    Extract -> geocode -> cache photo -> persist for ONE pending FeedItem.
    Reads everything it needs from the FeedItem row itself, so it works
    identically for RSS items and backfilled items.

    Returns the number of restaurants created. Raises on unexpected errors;
    the caller is responsible for marking the item as errored.
    """
    extracted = extractor.extract_restaurants(db_item.post_text or "")

    if not extracted:
        db_item.processing_status = "skipped"
        db_item.processed_at = _now()
        db.commit()
        logger.info("Skipped item %s - no qualifying venue found", db_item.id)
        return 0

    created = 0
    for restaurant_data in extracted:
        # Restaurant-level dedupe: the influencer revisits spots across years,
        # so different posts can feature the same place. Keep the first record.
        duplicate = (
            db.query(Restaurant)
            .filter(func.lower(Restaurant.name) == restaurant_data.name.lower())
            .first()
        )
        if duplicate:
            logger.info(
                "Skipping duplicate restaurant '%s' (already id=%d)",
                restaurant_data.name,
                duplicate.id,
            )
            continue

        geo = await geocoder.geocode_restaurant(
            restaurant_data.name, restaurant_data.address
        )

        restaurant = Restaurant(
            feed_item_id=db_item.id,
            name=restaurant_data.name,
            address=restaurant_data.address,
            instagram_handle=restaurant_data.instagram_handle,
            cuisine=restaurant_data.cuisine,
            price_range=restaurant_data.price_range,
            hours=restaurant_data.hours,
            description=restaurant_data.description,
            latitude=geo.latitude if geo else None,
            longitude=geo.longitude if geo else None,
            geocoded_at=_now() if geo else None,
            neighborhood=geo.neighborhood if geo else None,
            post_url=db_item.link,
            image_url=db_item.image_url,
            pub_date=db_item.pub_date,
        )
        db.add(restaurant)
        db.flush()  # assign restaurant.id for the image filename

        # Cache the post photo locally before the CDN URL expires
        if db_item.image_url:
            restaurant.image_path = await images.cache_image(
                db_item.image_url, restaurant.id
            )
        created += 1

    db_item.processing_status = "processed"
    db_item.processed_at = _now()
    db.commit()
    logger.info("Processed item %s -> %d restaurant(s)", db_item.id, created)
    return created


async def process_pending_items(db: Session, max_items: int | None = None) -> dict:
    """
    Process every FeedItem currently in status=pending (newest first).
    Used by the RSS pipeline and by the backfill endpoint's background job.
    """
    query = (
        db.query(FeedItem)
        .filter(FeedItem.processing_status == "pending")
        .order_by(FeedItem.pub_date.desc().nullslast())
    )
    if max_items:
        query = query.limit(max_items)

    pending = query.all()
    errors: list[str] = []
    restaurants_created = 0

    for db_item in pending:
        db_item.processing_status = "processing"
        db.commit()

        try:
            restaurants_created += await _process_item(db, db_item)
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
        "items_processed": len(pending),
        "restaurants_created": restaurants_created,
        "errors": errors,
    }


async def run_pipeline(db: Session) -> dict:
    """
    Execute a full RSS -> extract -> geocode -> store cycle.
    Returns a summary dict with keys: new_items_found, restaurants_created,
    geocodes_healed, images_cached, errors.
    """
    # 1. Fetch feed
    try:
        items = await rss.fetch_feed()
    except Exception as exc:
        msg = f"Failed to fetch RSS feed: {exc}"
        logger.error(msg)
        return {
            "new_items_found": 0,
            "restaurants_created": 0,
            "geocodes_healed": 0,
            "images_cached": 0,
            "errors": [msg],
        }

    # 2. Deduplicate against existing GUIDs
    existing_guids: set[str] = {
        row.id
        for row in db.query(FeedItem.id)
        .filter(FeedItem.id.in_([item.guid for item in items]))
        .all()
    }

    new_items = [item for item in items if item.guid not in existing_guids]
    logger.info("Feed has %d items; %d are new", len(items), len(new_items))

    # 3. Persist new FeedItem rows as pending
    for item in new_items:
        db.add(
            FeedItem(
                id=item.guid,
                title=item.title,
                description_html=item.description_html,
                post_text=item.post_text,
                link=item.link,
                image_url=item.image_url,
                pub_date=item.pub_date,
                processing_status="pending",
            )
        )
    db.commit()

    # 4. Process all pending items (the ones above + any backfill leftovers)
    result = await process_pending_items(db)

    # 5. Self-heal older records (failed geocodes, missing cached images)
    healed = await heal_missing_data(db)

    return {
        "new_items_found": len(new_items),
        "restaurants_created": result["restaurants_created"],
        "geocodes_healed": healed["geocoded"],
        "images_cached": healed["images_cached"],
        "errors": result["errors"],
    }


async def heal_missing_data(db: Session) -> dict:
    """
    Retry work that failed on previous runs:
      - geocode restaurants that still lack coordinates (fallback chain)
      - backfill neighborhoods for rows geocoded before that column existed
      - download images that were never cached locally

    Runs after every pipeline cycle, so transient failures fix themselves.
    """
    geocoded = 0
    images_cached = 0

    # --- Missing coordinates ---
    missing_coords = (
        db.query(Restaurant)
        .filter(Restaurant.latitude.is_(None))
        .limit(_MAX_HEAL_GEOCODES)
        .all()
    )
    for restaurant in missing_coords:
        geo = await geocoder.geocode_restaurant(restaurant.name, restaurant.address)
        if geo:
            restaurant.latitude = geo.latitude
            restaurant.longitude = geo.longitude
            restaurant.neighborhood = geo.neighborhood
            restaurant.geocoded_at = _now()
            geocoded += 1

    # --- Missing neighborhood (already geocoded before the column existed) ---
    # Cheap to backfill alongside coords; uses the same rate-limited budget.
    missing_hood = (
        db.query(Restaurant)
        .filter(
            Restaurant.latitude.isnot(None),
            Restaurant.neighborhood.is_(None),
        )
        .limit(max(0, _MAX_HEAL_GEOCODES - len(missing_coords)))
        .all()
    )
    for restaurant in missing_hood:
        geo = await geocoder.geocode_restaurant(restaurant.name, restaurant.address)
        if geo and geo.neighborhood:
            restaurant.neighborhood = geo.neighborhood

    # --- Missing cached images ---
    missing_images = (
        db.query(Restaurant)
        .filter(Restaurant.image_path.is_(None), Restaurant.image_url.isnot(None))
        .limit(_MAX_HEAL_IMAGES)
        .all()
    )
    for restaurant in missing_images:
        filename = await images.cache_image(restaurant.image_url, restaurant.id)
        if filename:
            restaurant.image_path = filename
            images_cached += 1

    if geocoded or images_cached or missing_hood:
        db.commit()
        logger.info(
            "Heal pass - geocoded: %d, images cached: %d", geocoded, images_cached
        )

    return {"geocoded": geocoded, "images_cached": images_cached}
