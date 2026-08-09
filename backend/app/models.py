"""
SQLAlchemy ORM models.

Tables
------
feed_items   : raw RSS entries, keyed by GUID
restaurants  : enriched restaurant records extracted from feed items
"""

from datetime import datetime, timezone

from sqlalchemy import (
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import relationship

from app.database import Base


def _now() -> datetime:
    return datetime.now(timezone.utc)


class FeedItem(Base):
    """
    One record per RSS <item>. Stores the raw content and tracks
    processing state so we never re-process the same post.
    """

    __tablename__ = "feed_items"

    # RSS <guid> - stable identifier for deduplication
    id = Column(String, primary_key=True, index=True)

    title = Column(Text, nullable=True)
    description_html = Column(Text, nullable=True)   # raw <description> HTML
    post_text = Column(Text, nullable=True)           # plain text stripped from HTML
    link = Column(String, nullable=True)
    image_url = Column(String, nullable=True)
    pub_date = Column(DateTime(timezone=True), nullable=True)

    fetched_at = Column(DateTime(timezone=True), default=_now)
    processed_at = Column(DateTime(timezone=True), nullable=True)

    # pending | processing | processed | skipped | error
    processing_status = Column(String, default="pending", nullable=False)
    processing_error = Column(Text, nullable=True)

    restaurants = relationship(
        "Restaurant", back_populates="feed_item", cascade="all, delete-orphan"
    )


class Restaurant(Base):
    """
    Enriched restaurant record, one-to-many from a single feed item
    (a post can mention more than one location).
    """

    __tablename__ = "restaurants"

    id = Column(Integer, primary_key=True, autoincrement=True)
    feed_item_id = Column(String, ForeignKey("feed_items.id"), nullable=False, index=True)

    # Extracted by Claude
    name = Column(String, nullable=False)
    address = Column(String, nullable=True)
    instagram_handle = Column(String, nullable=True)
    cuisine = Column(String, nullable=True)
    price_range = Column(String, nullable=True)   # e.g. "$", "$$", "$$$"
    hours = Column(Text, nullable=True)
    description = Column(Text, nullable=True)     # influencer's blurb

    # Geocoded coordinates (Nominatim)
    latitude = Column(Float, nullable=True)
    longitude = Column(Float, nullable=True)
    geocoded_at = Column(DateTime(timezone=True), nullable=True)
    neighborhood = Column(String, nullable=True)  # e.g. "Montrose", "East End"

    # Source metadata
    post_url = Column(String, nullable=True)
    image_url = Column(String, nullable=True)     # original Instagram CDN URL (expires)
    image_path = Column(String, nullable=True)    # locally cached copy in data/images/
    pub_date = Column(DateTime(timezone=True), nullable=True)

    created_at = Column(DateTime(timezone=True), default=_now)
    updated_at = Column(DateTime(timezone=True), default=_now, onupdate=_now)

    feed_item = relationship("FeedItem", back_populates="restaurants")
