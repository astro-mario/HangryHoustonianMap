"""
Pydantic schemas for API request/response serialization.
Kept separate from ORM models so the API surface is decoupled from the DB layer.
"""

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field


class RestaurantOut(BaseModel):
    id: int
    name: str
    address: Optional[str] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    neighborhood: Optional[str] = None
    cuisine: Optional[str] = None
    price_range: Optional[str] = None
    hours: Optional[str] = None
    instagram_handle: Optional[str] = None
    description: Optional[str] = None
    post_url: Optional[str] = None
    image_url: Optional[str] = None     # original Instagram CDN URL (may expire)
    image_path: Optional[str] = None    # filename under /images/ (preferred)
    pub_date: Optional[datetime] = None
    created_at: datetime

    model_config = {"from_attributes": True}


class FeedRefreshResponse(BaseModel):
    status: str
    new_items_found: int
    restaurants_created: int
    geocodes_healed: int = 0
    images_cached: int = 0
    errors: list[str] = []


class FeedStatusResponse(BaseModel):
    feed_url: str
    poll_interval_minutes: int
    total_feed_items: int
    pending_items: int
    processed_items: int
    error_items: int
    total_restaurants: int
    last_fetched_at: Optional[datetime] = None


class BackfillPost(BaseModel):
    """One scraped Instagram post submitted for ingestion."""

    post_url: str                       # https://www.instagram.com/p/SHORTCODE/
    caption: str                        # full caption text
    image_url: Optional[str] = None     # post photo URL, cached on ingest
    posted_at: Optional[datetime] = None


class BackfillRequest(BaseModel):
    posts: list[BackfillPost] = Field(..., max_length=500)


class BackfillResponse(BaseModel):
    status: str
    accepted: int
    skipped_duplicates: int
    skipped_invalid: int
