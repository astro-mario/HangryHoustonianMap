"""
Address → (latitude, longitude) via Nominatim (OpenStreetMap).

OSM Terms of Service require:
  1. A descriptive User-Agent identifying your application.
  2. A maximum of 1 request per second.
  3. No bulk/commercial geocoding (we're fine — one address per new post).

Nominatim docs: https://nominatim.org/release-docs/latest/api/Search/
"""

import asyncio
import logging
from typing import Optional

import httpx

from app.config import settings

logger = logging.getLogger(__name__)

_NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"

# Nominatim ToS: max 1 req/s
_RATE_LIMIT_SECONDS = 1.1


async def geocode_address(address: str) -> tuple[Optional[float], Optional[float]]:
    """
    Geocode a street address and return (latitude, longitude).
    Returns (None, None) if geocoding fails or no result is found.
    """
    if not address or not address.strip():
        return None, None

    params = {
        "q": address,
        "format": "jsonv2",
        "limit": 1,
        "addressdetails": 0,
    }

    headers = {
        "User-Agent": settings.nominatim_user_agent,
        "Accept-Language": "en",
    }

    logger.debug("Geocoding address: %s", address)

    try:
        # Respect the 1-req/s rate limit — pipeline calls this sequentially
        await asyncio.sleep(_RATE_LIMIT_SECONDS)

        async with httpx.AsyncClient(timeout=15) as client:
            response = await client.get(_NOMINATIM_URL, params=params, headers=headers)
            response.raise_for_status()
            results = response.json()

        if not results:
            logger.warning("No geocoding results for address: %s", address)
            return None, None

        best = results[0]
        lat = float(best["lat"])
        lon = float(best["lon"])
        logger.info("Geocoded '%s' → (%.5f, %.5f)", address, lat, lon)
        return lat, lon

    except httpx.HTTPError as exc:
        logger.error("Geocoding HTTP error for '%s': %s", address, exc)
        return None, None
    except (KeyError, ValueError, IndexError) as exc:
        logger.error("Geocoding parse error for '%s': %s", address, exc)
        return None, None
