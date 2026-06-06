"""
RSS feed fetching and parsing.

Responsibilities:
- Fetch the remote RSS/XML feed
- Parse items with feedparser
- Strip HTML from descriptions to get clean post text
- Return structured FeedItemData objects (not ORM models — keeps service pure)
"""

import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Optional

import feedparser
import httpx
from bs4 import BeautifulSoup

from app.config import settings

logger = logging.getLogger(__name__)


@dataclass
class FeedItemData:
    """Parsed RSS item, decoupled from ORM."""

    guid: str
    title: Optional[str]
    description_html: Optional[str]
    post_text: Optional[str]
    link: Optional[str]
    image_url: Optional[str]
    pub_date: Optional[datetime]


def _strip_html(html: str) -> str:
    """Return plain text from an HTML string, collapsing whitespace."""
    soup = BeautifulSoup(html, "html.parser")
    return soup.get_text(separator="\n").strip()


def _parse_pub_date(entry: feedparser.FeedParserDict) -> Optional[datetime]:
    """
    feedparser normalises pub dates into time.struct_time via published_parsed,
    but that loses timezone info. We re-parse the raw string for a tz-aware dt.
    """
    raw = entry.get("published", "")
    if not raw:
        return None
    try:
        return parsedate_to_datetime(raw)
    except Exception:
        return None


def _extract_image_url(entry: feedparser.FeedParserDict) -> Optional[str]:
    """Pull image URL from media:content or enclosures."""
    # media:content (Yahoo MRSS)
    for media in entry.get("media_content", []):
        url = media.get("url")
        if url:
            return url
    # Standard enclosures
    for enc in entry.get("enclosures", []):
        url = enc.get("href") or enc.get("url")
        if url:
            return url
    return None


async def fetch_feed() -> list[FeedItemData]:
    """
    Fetch and parse the configured RSS feed URL.
    Returns a list of FeedItemData, newest-first (as delivered by the feed).
    Raises httpx.HTTPError on network failures.
    """
    logger.info("Fetching RSS feed: %s", settings.rss_feed_url)

    async with httpx.AsyncClient(timeout=30) as client:
        response = await client.get(settings.rss_feed_url)
        response.raise_for_status()
        raw_xml = response.text

    feed = feedparser.parse(raw_xml)

    if feed.bozo and not feed.entries:
        raise ValueError(f"feedparser reported a malformed feed: {feed.bozo_exception}")

    items: list[FeedItemData] = []
    for entry in feed.entries:
        guid = entry.get("id") or entry.get("link", "")
        if not guid:
            logger.warning("Skipping entry with no guid/link")
            continue

        description_html = entry.get("summary", "") or entry.get("description", "")
        post_text = _strip_html(description_html) if description_html else None

        items.append(
            FeedItemData(
                guid=guid,
                title=entry.get("title"),
                description_html=description_html or None,
                post_text=post_text,
                link=entry.get("link"),
                image_url=_extract_image_url(entry),
                pub_date=_parse_pub_date(entry),
            )
        )

    logger.info("Parsed %d items from feed", len(items))
    return items
