"""
Find where a restaurant is.

1. Nominatim (OpenStreetMap): the address, then the address without the suite
   number, then the business name. Results outside greater Houston are refused.
   Usage policy: 1 request each second, a descriptive User-Agent.
2. Google Places, only if step 1 finds nothing and GOOGLE_MAPS_API_KEY is set.
   The Google terms do not let us show Google coordinates on a map that is not
   a Google map, or keep them. They do let us keep the place ID. Thus the
   pipeline keeps only the place ID, and the website uses it for an exact
   "Open in Google Maps" link. The request asks for the ID field only, which
   Google does not bill.
"""

import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request

NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
PLACES_URL = "https://places.googleapis.com/v1/places:searchText"
# Greater Houston: left, top, right, bottom
VIEWBOX = "-96.3,30.5,-94.5,28.9"
HOUSTON = {"latitude": 29.7604, "longitude": -95.3698}

_UNIT_RE = re.compile(r",?\s*(?:\b(?:suite|ste|unit|apt|bldg|building)\b\.?|#)\s*[\w-]+", re.I)
_CITY_RE = re.compile(r",\s*([^,]+?),\s*TX\b", re.I)
_last_call = 0.0


def _strip_unit(address: str) -> str:
    return re.sub(r"\s{2,}", " ", _UNIT_RE.sub("", address)).strip()


def _city(address: str | None) -> str:
    match = _CITY_RE.search(address or "")
    return match.group(1).strip() if match else "Houston"


def _nominatim(query: str) -> dict | None:
    global _last_call
    time.sleep(max(0.0, 1.1 - (time.monotonic() - _last_call)))
    _last_call = time.monotonic()

    params = urllib.parse.urlencode({
        "q": query, "format": "jsonv2", "limit": 1, "addressdetails": 1,
        "viewbox": VIEWBOX, "bounded": 1,
    })
    request = urllib.request.Request(
        f"{NOMINATIM_URL}?{params}",
        headers={
            "User-Agent": os.environ.get("NOMINATIM_USER_AGENT", "houston-food-map/2.0"),
            "Accept-Language": "en",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            results = json.load(response)
    except (urllib.error.URLError, ValueError) as exc:
        print(f"  geocode error for {query!r}: {exc}")
        return None
    if not results:
        return None

    best, details = results[0], results[0].get("address", {})
    hood = next(
        (details[k] for k in ("neighbourhood", "suburb", "quarter", "city_district", "city", "town")
         if details.get(k)),
        None,
    )
    return {"lat": round(float(best["lat"]), 6), "lng": round(float(best["lon"]), 6), "neighborhood": hood}


def _google_place_id(name: str, address: str | None) -> str | None:
    key = os.environ.get("GOOGLE_MAPS_API_KEY")
    if not key:
        return None
    body = json.dumps({
        "textQuery": f"{name}, {address or 'Houston, TX'}",
        "pageSize": 1,
        "locationBias": {"circle": {"center": HOUSTON, "radius": 50000.0}},
    }).encode()
    request = urllib.request.Request(
        PLACES_URL, data=body, method="POST",
        headers={
            "Content-Type": "application/json",
            "X-Goog-Api-Key": key,
            "X-Goog-FieldMask": "places.id",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            places = json.load(response).get("places", [])
    except (urllib.error.URLError, ValueError) as exc:
        print(f"  Google Places error for {name!r}: {exc}")
        return None
    return places[0]["id"] if places else None


def locate(name: str, address: str | None) -> dict:
    """
    Return the fields to add to a restaurant: lat/lng/neighborhood from
    OpenStreetMap, or google_place_id as the fallback, or {} if not found.
    """
    queries = []
    if address and address.strip():
        queries.append(address.strip())
        stripped = _strip_unit(address)
        if stripped.lower() != address.strip().lower():
            queries.append(stripped)
    queries.append(f"{name}, {_city(address)}, TX")

    for query in queries:
        found = _nominatim(query)
        if found:
            return {k: v for k, v in found.items() if v is not None}

    place_id = _google_place_id(name, address)
    return {"google_place_id": place_id} if place_id else {}
