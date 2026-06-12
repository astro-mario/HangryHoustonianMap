"""
Address -> (latitude, longitude, neighborhood) via Nominatim (OpenStreetMap).

OSM Terms of Service require:
  1. A descriptive User-Agent identifying your application.
  2. A maximum of 1 request per second.
  3. No bulk/commercial geocoding (we're fine - one address per new post).

Instagram-sourced addresses are messy, so we try a fallback chain:
  1. The address exactly as extracted.
  2. The address with suite/unit numbers stripped (Nominatim chokes on
     "1234 Main St Suite 210" but resolves "1234 Main St").
  3. The business name + city ("Whisk Matcha Bar, Houston, TX") as a
     last-resort POI search.

Nominatim docs: https://nominatim.org/release-docs/latest/api/Search/
"""

import asyncio
import logging
import re
from dataclasses import dataclass
from typing import Optional

import httpx

from app.config import settings

logger = logging.getLogger(__name__)

_NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"

# Nominatim ToS: max 1 req/s
_RATE_LIMIT_SECONDS = 1.1

# "Suite 210", "Ste. B", "Unit 4", "Apt 12", "# 5", "Bldg C"
_UNIT_KEYWORD_RE = re.compile(
    r",?\s*\b(?:suite|ste|unit|apt|bldg|building|#)\.?\s*[\w-]+", re.IGNORECASE
)
# Bare unit number after a street-type word: "W Airport Blvd 210," -> "W Airport Blvd,"
_TRAILING_UNIT_RE = re.compile(
    r"\b(blvd|boulevard|st|street|rd|road|ave|avenue|dr|drive|ln|lane|pkwy|parkway"
    r"|hwy|highway|fwy|freeway|way|ct|court|cir|circle|pl|place)\b\.?\s+\d+[a-z]?\s*(,)",
    re.IGNORECASE,
)
# City segment: the part right before the "TX <zip>" tail
_CITY_RE = re.compile(r",\s*([^,]+?),\s*TX\b", re.IGNORECASE)


@dataclass
class GeocodeResult:
    latitude: float
    longitude: float
    neighborhood: Optional[str] = None


def _strip_unit(address: str) -> str:
    """Remove suite/unit designators that confuse Nominatim."""
    cleaned = _UNIT_KEYWORD_RE.sub("", address)
    cleaned = _TRAILING_UNIT_RE.sub(r"\1\2", cleaned)
    return re.sub(r"\s{2,}", " ", cleaned).strip()


def _city_from_address(address: Optional[str]) -> str:
    """Pull the city out of '... , Richmond, TX 77407' - default Houston."""
    if address:
        match = _CITY_RE.search(address)
        if match:
            return match.group(1).strip()
    return "Houston"


def _pick_neighborhood(address_details: dict) -> Optional[str]:
    """Choose the most recognisable locality label Nominatim offers."""
    for key in ("neighbourhood", "suburb", "quarter", "city_district", "city", "town"):
        value = address_details.get(key)
        if value:
            return value
    return None


async def _query(q: str) -> Optional[GeocodeResult]:
    """One rate-limited Nominatim search. Returns None on miss or error."""
    params = {"q": q, "format": "jsonv2", "limit": 1, "addressdetails": 1}
    headers = {
        "User-Agent": settings.nominatim_user_agent,
        "Accept-Language": "en",
    }

    try:
        # Respect the 1-req/s rate limit - callers run sequentially
        await asyncio.sleep(_RATE_LIMIT_SECONDS)

        async with httpx.AsyncClient(timeout=15) as client:
            response = await client.get(_NOMINATIM_URL, params=params, headers=headers)
            response.raise_for_status()
            results = response.json()

        if not results:
            return None

        best = results[0]
        return GeocodeResult(
            latitude=float(best["lat"]),
            longitude=float(best["lon"]),
            neighborhood=_pick_neighborhood(best.get("address", {})),
        )

    except httpx.HTTPError as exc:
        logger.error("Geocoding HTTP error for '%s': %s", q, exc)
        return None
    except (KeyError, ValueError, IndexError) as exc:
        logger.error("Geocoding parse error for '%s': %s", q, exc)
        return None


async def geocode_restaurant(
    name: Optional[str], address: Optional[str]
) -> Optional[GeocodeResult]:
    """
    Geocode using the fallback chain described in the module docstring.
    Returns None if every strategy fails.
    """
    candidates: list[str] = []

    if address and address.strip():
        candidates.append(address.strip())
        stripped = _strip_unit(address)
        if stripped and stripped.lower() != address.strip().lower():
            candidates.append(stripped)

    if name and name.strip():
        candidates.append(f"{name.strip()}, {_city_from_address(address)}, TX")

    for candidate in candidates:
        result = await _query(candidate)
        if result:
            logger.info(
                "Geocoded '%s' -> (%.5f, %.5f) [%s]",
                candidate,
                result.latitude,
                result.longitude,
                result.neighborhood or "no neighborhood",
            )
            return result
        logger.warning("No geocoding result for: %s", candidate)

    return None


async def geocode_address(address: str) -> tuple[Optional[float], Optional[float]]:
    """Backwards-compatible wrapper - prefer geocode_restaurant()."""
    result = await geocode_restaurant(None, address)
    if result:
        return result.latitude, result.longitude
    return None, None
