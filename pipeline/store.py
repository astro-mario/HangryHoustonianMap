"""
Data files and merge rules.

data/posts.json        Every post the pipeline has seen. A caption is kept only
                       while the post waits for extraction, then it is removed.
data/restaurants.json  Canonical restaurant records (written by the pipeline).
data/overrides.json    Hand edits. Never written by the pipeline.
site/data/spots.json   Public file that the website reads (built from the above).
"""

import json
import re
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote_plus

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
POSTS_FILE = DATA_DIR / "posts.json"
RESTAURANTS_FILE = DATA_DIR / "restaurants.json"
OVERRIDES_FILE = DATA_DIR / "overrides.json"
INBOX_DIR = DATA_DIR / "inbox"
SPOTS_FILE = ROOT / "site" / "data" / "spots.json"

_SHORTCODE_RE = re.compile(r"instagram\.com/(?:[^/]+/)?(?:p|reel|tv)/([A-Za-z0-9_-]+)")


def load(path: Path, default):
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def save(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(data, indent=1, ensure_ascii=False, sort_keys=True) + "\n"
    path.write_text(text, encoding="utf-8")


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def shortcode(url: str) -> str | None:
    match = _SHORTCODE_RE.search(url or "")
    return match.group(1) if match else None


def slug(text: str) -> str:
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", text.lower().replace("&", " and ")).strip("-")


def _street_number(address: str | None) -> str | None:
    match = re.match(r"\s*(\d+)", address or "")
    return match.group(1) if match else None


def add_post(posts: dict, url: str, caption: str | None, date: str | None) -> bool:
    """Queue one post. Returns False if the URL is invalid or already known."""
    code = shortcode(url)
    if not code or code in posts:
        return False
    entry = {"url": f"https://www.instagram.com/p/{code}/", "date": date}
    if (caption or "").strip():
        entry |= {"status": "pending", "caption": caption.strip()}
    else:
        entry["status"] = "skipped"
    posts[code] = entry
    return True


def find_spot(restaurants: dict, name: str, address: str | None) -> dict | None:
    """
    Same name = same restaurant, unless the two records have different street
    numbers (two locations of one chain).
    """
    key = slug(name)
    number = _street_number(address)
    for spot in restaurants.values():
        if slug(spot["name"]) != key:
            continue
        other = _street_number(spot.get("address"))
        if number and other and number != other:
            continue
        return spot
    return None


def merge_venue(restaurants: dict, venue: dict, post: dict) -> dict:
    """Add a venue from one post. Returns the new or updated restaurant."""
    post_ref = {"url": post["url"], "date": post.get("date")}
    spot = find_spot(restaurants, venue["name"], venue.get("address"))

    if spot is None:
        spot_id = base = slug(venue["name"]) or "spot"
        n = 2
        while spot_id in restaurants:
            spot_id, n = f"{base}-{n}", n + 1
        spot = {"id": spot_id, "posts": [], **venue}
        restaurants[spot_id] = spot
    else:
        # A later post fills empty fields. It does not replace known values.
        for field, value in venue.items():
            if value and not spot.get(field):
                spot[field] = value

    if all(p["url"] != post_ref["url"] for p in spot["posts"]):
        spot["posts"].append(post_ref)
        spot["posts"].sort(key=lambda p: p.get("date") or "", reverse=True)
    return spot


def maps_url(spot: dict) -> str:
    """Link that opens the place in Google Maps. No API key is necessary."""
    query = ", ".join(x for x in (spot["name"], spot.get("address") or "Houston, TX") if x)
    url = f"https://www.google.com/maps/search/?api=1&query={quote_plus(query)}"
    if spot.get("google_place_id"):
        url += f"&query_place_id={spot['google_place_id']}"
    return url


_PUBLIC_FIELDS = (
    "id", "name", "venue_type", "address", "neighborhood", "cuisine", "price",
    "instagram_handle", "description", "lat", "lng", "posts",
)


def build_site_data(restaurants: dict, overrides: dict, account: str) -> dict:
    """Apply the hand edits and return the public data for the website."""
    edits = overrides.get("spots", {})
    spots = []
    for spot_id, record in restaurants.items():
        spot = {**record, **edits.get(spot_id, {})}
        if spot.get("hidden"):
            continue
        public = {k: spot[k] for k in _PUBLIC_FIELDS if spot.get(k) not in (None, "")}
        public["maps_url"] = maps_url(spot)
        spots.append(public)

    spots.sort(key=lambda s: (s["posts"][0].get("date") or "") if s.get("posts") else "", reverse=True)
    return {"account": account, "updated_at": now_iso(), "spots": spots}
