"""
update_map.py - turns new Instagram posts into map data.

What it does, step by step:
  1. Get the newest Instagram posts. Two ways, the script picks one:
       - Instagram API: used when INSTAGRAM_ACCESS_TOKEN is set. Needs the
         influencer's permission (they log in and give you a token).
       - RSS feed: used otherwise. The feed URL is a secret (FEED_URL).
  2. Skip posts we already handled (listed in data/processed_posts.json).
  3. For each new post, ask Claude: "Which places does this post talk about?"
     Keep only the venue types in ALLOWED_VENUE_TYPES (the curation rule).
  4. Find each new place on the map with OpenStreetMap (Nominatim).
     Also find the neighborhood.
  5. Save the post photo (Instagram photo links stop working after a few days).
  6. Self-heal: try again for places with no map location (max 10 a run)
     and for posts with no saved photo.
  7. Write everything to site/restaurants.json. The map page reads that file.

Run it (Windows, from the project folder):
    pip install -r scripts\\requirements.txt
    python scripts\\update_map.py

Settings come from environment variables, or from a .env file in the
project folder (see .env.example).
"""

import json
import os
import re
import sys
import time
import unicodedata
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from pathlib import Path

import anthropic

ROOT = Path(__file__).resolve().parent.parent


# ------------------------------------------------------------------ .env --
def load_env_file(*paths: Path) -> None:
    """Read KEY=VALUE lines from .env files into os.environ.

    Real environment variables win, so GitHub Actions secrets are never
    replaced by a local file. No extra package is needed.
    """
    for path in paths:
        if not path.exists():
            continue
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


# The old version kept its .env in backend\, so read that too.
load_env_file(ROOT / ".env", ROOT / "backend" / ".env")

# ------------------------------------------------------------- settings --
RESTAURANTS_FILE = ROOT / "site" / "restaurants.json"
IMAGES_DIR = ROOT / "site" / "images"
PROCESSED_FILE = ROOT / "data" / "processed_posts.json"

INSTAGRAM_ACCESS_TOKEN = os.environ.get("INSTAGRAM_ACCESS_TOKEN", "")
INSTAGRAM_MAX_POSTS = int(os.environ.get("INSTAGRAM_MAX_POSTS") or "100")
# Secret: never write the real feed URL in the code. RSS_FEED_URL is the old name.
FEED_URL = os.environ.get("FEED_URL") or os.environ.get("RSS_FEED_URL", "")
CITY = os.environ.get("CITY") or "Houston, TX"
CLAUDE_MODEL = os.environ.get("CLAUDE_MODEL") or "claude-haiku-5-5"
# OpenStreetMap asks for a User-Agent that names the app and a way to
# contact you. Put your email in NOMINATIM_USER_AGENT in .env.
NOMINATIM_USER_AGENT = os.environ.get("NOMINATIM_USER_AGENT") or "hou-food-map/2.0"
# Max places with no map location to try again each run (new places are
# always looked up). Each lookup can take up to 3 requests at 1 a second.
HEAL_GEOCODES_PER_RUN = int(os.environ.get("HEAL_GEOCODES_PER_RUN") or "10")

# Curation rule: only these venue types go on the map. Everything else
# (personal chefs, caterers, events, ...) is dropped in code, not only in
# the prompt.
ALLOWED_VENUE_TYPES = {"restaurant", "bar", "coffee_shop", "grocery", "market"}

# ------------------------------------------------------------ small helpers --


def log(msg: str) -> None:
    print(msg, flush=True)


def read_json(path: Path, default):
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return default


def write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def http_get(url: str, user_agent: str = NOMINATIM_USER_AGENT, timeout: int = 30) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": user_agent, "Accept-Language": "en"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


class _TextOnly(HTMLParser):
    """Collects the plain text from a piece of HTML."""

    def __init__(self):
        super().__init__()
        self.parts = []

    def handle_data(self, data):
        self.parts.append(data)

    def handle_starttag(self, tag, attrs):
        if tag in ("br", "p", "div"):
            self.parts.append("\n")


def html_to_text(html: str) -> str:
    parser = _TextOnly()
    parser.feed(html or "")
    return re.sub(r"\n{3,}", "\n\n", "".join(parser.parts)).strip()


def slugify(text: str) -> str:
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()  # ñ -> n
    text = re.sub(r"^the\s+", "", text.lower())  # "The Pit Room" = "Pit Room"
    return re.sub(r"[^a-z0-9]+", "-", text).strip("-")


def post_id(link: str) -> str:
    """Short id of an Instagram post, from its link (instagram.com/p/<id>/)."""
    m = re.search(r"instagram\.com/(?:[^/]+/)?(?:p|reel)/([A-Za-z0-9_-]+)", link or "")
    return m.group(1) if m else slugify(link)[-40:]


# --------------------------------------------------- step 1: get the posts --
# Both ways give back the same simple list of posts:
#   {"link": ..., "text": ..., "image": ..., "date": "YYYY-MM-DD"}
# so the rest of the script does not care where the posts came from.
# To add a new source (for example her website), write one more function
# that returns this list, and pick it in get_posts().


def get_posts() -> list[dict]:
    if INSTAGRAM_ACCESS_TOKEN:
        log("1. Getting posts from the Instagram API")
        return read_instagram_api(INSTAGRAM_ACCESS_TOKEN)
    if not FEED_URL:
        raise SystemExit("Set FEED_URL (in .env or as a GitHub secret), or INSTAGRAM_ACCESS_TOKEN.")
    log("1. Getting posts from the RSS feed")  # do not print the secret URL
    return read_feed(http_get(FEED_URL))


def read_instagram_api(token: str) -> list[dict]:
    """Read the influencer's own posts with the official Instagram API.

    The token comes from "Instagram API with Instagram Login": the influencer
    logs in to an app you make at developers.facebook.com and approves it.
    """
    fields = "caption,media_type,media_url,thumbnail_url,permalink,timestamp"
    url = "https://graph.instagram.com/me/media?" + urllib.parse.urlencode(
        {"fields": fields, "limit": 50, "access_token": token}
    )
    posts = []
    while url and len(posts) < INSTAGRAM_MAX_POSTS:
        page = json.loads(http_get(url))
        for item in page.get("data", []):
            image = item.get("thumbnail_url") if item.get("media_type") == "VIDEO" else item.get("media_url")
            posts.append({
                "link": item["permalink"],
                "text": item.get("caption") or "",
                "image": image,
                "date": (item.get("timestamp") or "")[:10] or None,
            })
        url = page.get("paging", {}).get("next")
    return posts[:INSTAGRAM_MAX_POSTS]


MEDIA_NS = "{http://search.yahoo.com/mrss/}"


def read_feed(xml_bytes: bytes) -> list[dict]:
    """Turn RSS XML into a simple list of posts."""
    root = ET.fromstring(xml_bytes)
    posts = []
    for item in root.iter("item"):
        link = (item.findtext("link") or "").strip()
        if not link:
            continue
        image = None
        media = item.find(f"{MEDIA_NS}content")
        if media is not None:
            image = media.get("url")
        if not image and item.find("enclosure") is not None:
            image = item.find("enclosure").get("url")
        date = None
        if item.findtext("pubDate"):
            try:
                date = parsedate_to_datetime(item.findtext("pubDate")).date().isoformat()
            except (TypeError, ValueError):
                pass
        text = html_to_text(item.findtext("description") or "") or (item.findtext("title") or "")
        posts.append({"link": link, "text": text, "image": image, "date": date})
    return posts


# -------------------------------------------- step 3: ask Claude to read it --

PROMPT = f"""You read Instagram posts from a food influencer in {CITY}.
List every food or drink business in the post that the public can walk into
at a fixed address in the {CITY} area.

Give each one a venue_type. Use exactly one of these values:
  restaurant  - restaurants, bakeries, dessert shops, food halls, and food
                trucks with a regular spot
  bar         - bars, pubs, breweries, wine bars, lounges
  coffee_shop - coffee shops, tea shops, cafes
  grocery     - grocery stores
  market      - food markets and farmers markets
  other       - anything else

Do NOT include: personal or private chefs, catering, home cooks who take
orders by DM, meal prep or delivery-only businesses, one-time events or
pop-ups, or places outside the {CITY} area.

Only use facts that are in the post. Leave a field out if the post does not say it.

Answer with only a JSON array, like this (or [] if there are none):
[{{"name": "Place Name",
   "venue_type": "restaurant",
   "address": "123 Main St, Houston, TX 77002",
   "cuisine": "Mexican",
   "price": "$$",
   "summary": "One short sentence on what to order or why it is good."}}]"""


def find_restaurants(client: anthropic.Anthropic, post_text: str) -> list[dict]:
    """Ask Claude for the places in a post. Returns only allowed venue types."""
    if not post_text.strip():
        return []
    reply = client.messages.create(
        model=CLAUDE_MODEL,
        max_tokens=1024,
        system=PROMPT,
        messages=[{"role": "user", "content": post_text}],
    )
    raw = reply.content[0].text.strip()
    raw = re.sub(r"^```(?:json)?|```$", "", raw, flags=re.MULTILINE).strip()
    try:
        found = json.loads(raw)
    except json.JSONDecodeError:
        log(f"   ! Claude did not answer with JSON: {raw[:120]}")
        return []
    if not isinstance(found, list):
        return []

    kept = []
    for place in found:
        if not isinstance(place, dict) or not str(place.get("name") or "").strip():
            continue
        venue = str(place.get("venue_type") or "").strip().lower()
        if venue not in ALLOWED_VENUE_TYPES:  # the curation rule, in code
            log(f"   - Cut {place['name']} (venue type: {venue or 'none'})")
            continue
        place["venue_type"] = venue
        kept.append(place)
    return kept


# ------------------------------------------- step 4: find the map location --
# Instagram addresses are messy, so we try three searches, in this order:
#   1. the address as written
#   2. the address with the suite / unit number removed
#   3. the place name + city (a search for the business itself)

# "Suite 210", "Ste. B", "Unit 4", "Apt 12", "# 5", "Bldg C"
_UNIT_RE = re.compile(r",?\s*\b(?:suite|ste|unit|apt|bldg|building)\b\.?\s*[\w-]+|,?\s*#\s*[\w-]+", re.I)
# A bare unit number after the street type: "Westheimer Rd 210," -> "Westheimer Rd,"
_TRAILING_UNIT_RE = re.compile(
    r"\b(blvd|st|rd|ave|dr|ln|pkwy|hwy|fwy|way|ct|cir|pl|street|road|avenue|drive|lane"
    r"|parkway|highway|freeway|boulevard|court|circle|place)\b\.?\s+\d+[a-z]?\s*,",
    re.I,
)
# The city is the part just before "TX": "..., Katy, TX 77494" -> "Katy"
_CITY_RE = re.compile(r",\s*([^,]+?),\s*TX\b", re.I)
_NEIGHBORHOOD_KEYS = ("neighbourhood", "suburb", "quarter", "city_district", "city", "town")

_last_lookup = 0.0


def strip_unit(address: str) -> str:
    cleaned = _UNIT_RE.sub("", address)
    cleaned = _TRAILING_UNIT_RE.sub(lambda m: m.group(1) + ",", cleaned)
    return re.sub(r"\s{2,}", " ", cleaned).strip()


def nominatim_search(query: str) -> dict | None:
    """One OpenStreetMap search. Waits so we never ask more than once a second."""
    global _last_lookup
    time.sleep(max(0.0, 1.1 - (time.time() - _last_lookup)))
    _last_lookup = time.time()
    url = "https://nominatim.openstreetmap.org/search?" + urllib.parse.urlencode(
        {"q": query, "format": "jsonv2", "limit": 1, "addressdetails": 1, "countrycodes": "us"}
    )
    results = json.loads(http_get(url))
    return results[0] if results else None


def find_location(name: str, address: str | None) -> dict | None:
    """Return {"lat", "lng", "neighborhood"} for a place, or None if not found."""
    tries = []
    if address:
        tries += [address.strip(), strip_unit(address)]
    city = _CITY_RE.search(address or "")
    tries.append(f"{name}, {city.group(1).strip() + ', TX' if city else CITY}")

    for query in dict.fromkeys(tries):  # keeps the order, drops repeats
        try:
            hit = nominatim_search(query)
        except Exception as err:  # network trouble: try again next run
            log(f"   ! Location lookup failed: {err}")
            return None
        if hit:
            details = hit.get("address", {})
            hood = next((details[k] for k in _NEIGHBORHOOD_KEYS if details.get(k)), None)
            return {"lat": float(hit["lat"]), "lng": float(hit["lon"]), "neighborhood": hood}
    return None


def locate(place: dict) -> bool:
    """Fill in lat, lng and neighborhood for one place. True if found."""
    spot = find_location(place["name"], place.get("address"))
    if not spot:
        log(f"   ? No location for {place['name']} (will retry next run)")
        return False
    place["lat"], place["lng"] = spot["lat"], spot["lng"]
    place["neighborhood"] = place.get("neighborhood") or spot["neighborhood"]
    return True


# ------------------------------------------------- step 5: save the photo --

# Instagram's photo server refuses some non-browser requests.
_BROWSER_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"


def save_photo(url: str | None, pid: str) -> str | None:
    """Save a post photo once, as site/images/<post id>.jpg. Returns its path."""
    path = IMAGES_DIR / f"{pid}.jpg"
    if path.exists():
        return f"images/{path.name}"
    if not url:
        return None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(http_get(url, user_agent=_BROWSER_UA))
    except Exception as err:
        log(f"   ! Could not save photo: {err}")
        return None
    return f"images/{path.name}"


# --------------------------------------------------------------- main run --


def add_restaurant(restaurants: list[dict], found: dict, post: dict) -> dict:
    """Add a place to the list, or add this post to it if it is already there.

    She often goes back to the same spot, so places are matched by name.
    """
    rid = slugify(found["name"])
    entry = next((r for r in restaurants if r["id"] == rid), None)
    if entry is None:
        entry = {
            "id": rid,
            "name": found["name"].strip(),
            "venue_type": found.get("venue_type"),
            "address": found.get("address"),
            "neighborhood": None,
            "cuisine": found.get("cuisine"),
            "price": found.get("price"),
            "summary": found.get("summary"),
            "lat": None,
            "lng": None,
            "posts": [],
        }
        restaurants.append(entry)
    else:  # fill any gaps with the newer post's facts
        for key in ("venue_type", "address", "cuisine", "price", "summary"):
            entry[key] = entry.get(key) or found.get(key)
    if not any(p["link"] == post["link"] for p in entry["posts"]):
        entry["posts"].append({"link": post["link"], "date": post["date"], "photo": post["photo"]})
    return entry


def heal(restaurants: list[dict], posts: list[dict], skip_ids: set[str]) -> None:
    """Retry work that failed on earlier runs."""
    # Places with no map location (max HEAL_GEOCODES_PER_RUN, newest first).
    missing = [r for r in restaurants if r["lat"] is None and r["id"] not in skip_ids]
    for r in missing[:HEAL_GEOCODES_PER_RUN]:
        locate(r)

    # Posts with no saved photo. Old photo links expire, so use the fresh
    # link from today's posts when the post is still in the feed.
    fresh_image = {p["link"]: p["image"] for p in posts}
    for r in restaurants:
        for p in r["posts"]:
            if not p.get("photo"):
                p["photo"] = save_photo(fresh_image.get(p["link"]), post_id(p["link"]))


def main() -> int:
    if not os.environ.get("ANTHROPIC_API_KEY"):
        log("Please set ANTHROPIC_API_KEY first (in .env or as a GitHub secret).")
        return 1
    client = anthropic.Anthropic()

    data = read_json(RESTAURANTS_FILE, {"restaurants": []})
    restaurants = data["restaurants"]
    processed = set(read_json(PROCESSED_FILE, []))

    posts = get_posts()
    new_posts = [p for p in posts if p["link"] not in processed]
    log(f"   {len(posts)} posts found, {len(new_posts)} new")

    added: list[dict] = []
    for i, post in enumerate(new_posts, 1):
        log(f"2. Post {i}/{len(new_posts)}: {post['link']}")
        try:
            found = find_restaurants(client, post["text"])
        except anthropic.APIError as err:
            log(f"   ! Claude error, will try again next run: {err}")
            continue
        post["photo"] = save_photo(post["image"], post_id(post["link"])) if found else None
        for place in found:
            log(f"   + {place['name']}")
            added.append(add_restaurant(restaurants, place, post))
        processed.add(post["link"])

    log("3. Finding map locations for new places")
    for r in {r["id"]: r for r in added}.values():
        if r["lat"] is None:
            locate(r)

    log("4. Retrying earlier failures")
    restaurants.sort(key=lambda r: max((p["date"] or "" for p in r["posts"]), default=""), reverse=True)
    heal(restaurants, posts, skip_ids={r["id"] for r in added})

    write_json(RESTAURANTS_FILE, {
        "updated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "restaurants": restaurants,
    })
    write_json(PROCESSED_FILE, sorted(processed))
    log(f"Done. {len(restaurants)} places saved to {RESTAURANTS_FILE.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
