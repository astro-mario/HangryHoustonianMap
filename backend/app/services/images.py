"""
Local image caching.

Instagram CDN URLs (scontent.cdninstagram.com) carry expiring signatures —
they go dead within days. To keep the site photo-forward long-term we download
each post image once and serve it from data/images/ via the /images mount.

Files are named "{restaurant_id}.{ext}" so re-running is idempotent.
"""

import logging
import mimetypes
from pathlib import Path
from typing import Optional

import httpx

logger = logging.getLogger(__name__)

# Relative to the server working directory (backend/), same as the SQLite file
IMAGES_DIR = Path("data/images")

_BROWSER_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)

_EXT_BY_TYPE = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
    "image/gif": ".gif",
}


async def cache_image(image_url: str, restaurant_id: int) -> Optional[str]:
    """
    Download image_url and store it as data/images/{restaurant_id}.{ext}.
    Returns the stored filename, or None if the download failed.
    """
    if not image_url:
        return None

    IMAGES_DIR.mkdir(parents=True, exist_ok=True)

    # Already cached? (any extension)
    for existing in IMAGES_DIR.glob(f"{restaurant_id}.*"):
        return existing.name

    try:
        async with httpx.AsyncClient(
            timeout=20, follow_redirects=True, headers={"User-Agent": _BROWSER_UA}
        ) as client:
            response = await client.get(image_url)
            response.raise_for_status()
    except httpx.HTTPError as exc:
        logger.warning(
            "Image download failed for restaurant %d: %s", restaurant_id, exc
        )
        return None

    content_type = response.headers.get("content-type", "").split(";")[0].strip()
    ext = _EXT_BY_TYPE.get(content_type) or mimetypes.guess_extension(content_type) or ".jpg"

    filename = f"{restaurant_id}{ext}"
    (IMAGES_DIR / filename).write_bytes(response.content)
    logger.info("Cached image for restaurant %d → %s", restaurant_id, filename)
    return filename
