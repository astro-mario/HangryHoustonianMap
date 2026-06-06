"""
Pydantic schemas for API request/response serialization.
Kept separate from ORM models so the API surface is decoupled from the DB layer.
"""

from datetime import datetime
from typing import Optional

from pydantic import BaseModel


class RestaurantOut(BaseModel):
    id: int
    name: str
    address: Optional[str] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    cuisine: Optional[str] = None
    price_range: Optional[str] = None
    hours: Optional[str] = None
    instagram_handle: Optional[str] = None
    description: Optional[str] = None
    post_url: Optional[str] = None
    image_url: Optional[str] = None
    pub_date: Optional[datetime] = None
    created_at: datetime

    model_config = {"from_attributes": True}


class FeedRefreshResponse(BaseModel):
    status: str
    new_items_found: int
    restaurants_created: int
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
