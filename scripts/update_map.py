"""
update_map.py - turns new Instagram posts into map data.

What it does, step by step:
  1. Get the newest Instagram posts. Two ways, the script picks one:
       - Instagram API: used when INSTAGRAM_ACCESS_TOKEN is set. Needs the
         influencer's permission (they log in and give you a token).
       - RSS feed: used otherwise. Works today with no permission needed.
  2. Skip posts we already handled (listed in data/processed_posts.json).
  3. For each new post, ask Claude: "Which restaurants does this post talk about?"
  4. Look up each restaurant's address on OpenStreetMap to get a map location.
  5. Save the post photo (Instagram photo links stop working after a few days).
  6. Write everything to site/restaurants.json. The map page reads that file.

Run it:
    pip install -r scripts/requirements.txt
    export ANTHROPIC_API_KEY=sk-ant-...
    python scripts/update_map.py
"""

import json
import os
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from pathlib import Path

import anthropic

# ---------------------------------------------------------------- settings --
ROOT = Path(__file__).resolve().parent.parent
RESTAURANTS_FILE = ROOT / "site" / "restaurants.json"
IMAGES_DIR = ROOT / "site" / "images"
PROCESSED_FILE = ROOT / "data" / "processed_posts.json"

INSTAGRAM_ACCESS_TOKEN = os.environ.get("INSTAGRAM_ACCESS_TOKEN", "")
INSTAGRAM_MAX_POSTS = int(os.environ.get("INSTAGRAM_MAX_POSTS", "100"))
FEED_URL = os.environ.get("FEED_URL") or "https://rss.app/feeds/yalyVI7SA2C10Pz3.xml"
CITY = os.environ.get("CITY", "Houston, TX")
CLAUDE_MODEL = os.environ.get("CLAUDE_MODEL", "claude-haiku-5-5")
USER_AGENT = "hou-food-map/2.0 (github.com/astro-mario/HangryHoustonianMap)"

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


def http_get(url: str, timeout: int = 30) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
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
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def post_id(link: str) -> str:
    """Short id of an Instagram post, from its link (instagram.com/p/<id>/)."""
    m = re.search(r"instagram\.com/(?:[^/]+/)?(?:p|reel)/([A-Za-z0-9_-]+)", link or "")
    return m.group(1) if m else slugify(link)[-40:]


# --------------------------------------------------- step 1: get the posts --
# Both ways give back the same simple list of posts:
#   {"link": ..., "text": ..., "image": ..., "date": "YYYY-MM-DD"}
# so the rest of the script does not care where the posts came from.


def get_posts() -> list[dict]:
    if INSTAGRAM_ACCESS_TOKEN:
        log("1. Getting posts from the Instagram API")
        return read_instagram_api(INSTAGRAM_ACCESS_TOKEN)
    log(f"1. Getting posts from the RSS feed: {FEED_URL}")
    try:
        return read_feed(http_get(FEED_URL))
    except urllib.error.HTTPError as e:
        if e.code in (401, 402, 403, 404):
            log(f"The RSS feed said 'HTTP {e.code}'. The feed is not available.")
            log("This often means the rss.app plan or trial has ended, or the feed was deleted.")
            log("Fix: make the feed work again at rss.app, or set a new FEED_URL")
            log("(GitHub > Settings > Secrets and variables > Actions > Variables).")
            sys.exit(1)
        raise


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
List every food or drink business in the post that people can visit in person
(restaurant, bar, cafe, bakery, dessert shop, market, food hall, or a food truck
with a regular spot).

Do NOT include: private chefs, catering, delivery-only or home businesses,
one-time events, or places outside the {CITY} area.

Only use facts that are in the post. Leave a field out if the post does not say it.

Answer with only a JSON array, like this (or [] if there are none):
[{{"name": "Place Name",
   "address": "123 Main St, Houston, TX 77002",
   "cuisine": "Mexican",
   "price": "$$",
   "summary": "One short sentence on what to order or why it is good."}}]"""


def find_restaurants(client: anthropic.Anthropic, post_text: str) -> list[dict]:
    if not post_text.strip():
        return []
    reply = client.messages.create(
        model=CLAUDE_MODEL,
        max_tokens=4096,
        system=PROMPT,
        messages=[{"role": "user", "content": post_text}],
    )
    # The reply can hold "thinking" blocks before the answer. Keep only the text.
    raw = "".join(b.text for b in reply.content if b.type == "text").strip()
    raw = re.sub(r"^```(?:json)?|```$", "", raw, flags=re.MULTILINE).strip()
    try:
        found = json.loads(raw)
    except json.JSONDecodeError:
        log(f"   ! Claude did not answer with JSON: {raw[:120]}")
        return []
    return [r for r in found if isinstance(r, dict) and r.get("name")]


# ------------------------------------------- step 4: find the map location --

_last_lookup = 0.0


def find_location(name: str, address: str | None) -> tuple[float, float] | None:
    """Ask OpenStreetMap (Nominatim) where a place is. Free, max 1 request a second."""
    global _last_lookup
    tries = []
    if address:
        tries.append(address)
        tries.append(re.sub(r"(?i)\s*(suite|ste|unit|#)\s*[\w-]+,?", "", address))  # drop suite no.
    tries.append(f"{name}, {CITY}")
    for query in dict.fromkeys(tries):  # keeps order, drops repeats
        time.sleep(max(0.0, 1.1 - (time.time() - _last_lookup)))
        _last_lookup = time.time()
        url = "https://nominatim.openstreetmap.org/search?" + urllib.parse.urlencode(
            {"q": query, "format": "json", "limit": 1, "countrycodes": "us"}
        )
        try:
            results = json.loads(http_get(url))
        except Exception as err:  # network trouble: try again next run
            log(f"   ! Location lookup failed: {err}")
            return None
        if results:
            return float(results[0]["lat"]), float(results[0]["lon"])
    return None


# ------------------------------------------------- step 5: save the photo --


def save_photo(url: str | None, pid: str) -> str | None:
    if not url:
        return None
    path = IMAGES_DIR / f"{pid}.jpg"
    if not path.exists():
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(http_get(url))
        except Exception as err:
            log(f"   ! Could not save photo: {err}")
            return None
    return f"images/{path.name}"


# --------------------------------------------------------------- main run --


def add_restaurant(restaurants: list[dict], found: dict, post: dict) -> None:
    """Add a place to the list, or add this post to it if it is already there."""
    rid = slugify(found["name"])
    entry = next((r for r in restaurants if r["id"] == rid), None)
    if entry is None:
        entry = {
            "id": rid,
            "name": found["name"].strip(),
            "address": found.get("address"),
            "cuisine": found.get("cuisine"),
            "price": found.get("price"),
            "summary": found.get("summary"),
            "lat": None,
            "lng": None,
            "posts": [],
        }
        restaurants.append(entry)
    else:  # fill any gaps with the newer post's facts
        for key in ("address", "cuisine", "price", "summary"):
            entry[key] = entry.get(key) or found.get(key)
    if not any(p["link"] == post["link"] for p in entry["posts"]):
        entry["posts"].append({"link": post["link"], "date": post["date"], "photo": post["photo"]})


def main() -> int:
    if not os.environ.get("ANTHROPIC_API_KEY"):
        log("Please set ANTHROPIC_API_KEY first.")
        return 1
    client = anthropic.Anthropic()

    data = read_json(RESTAURANTS_FILE, {"restaurants": []})
    restaurants = data["restaurants"]
    processed = set(read_json(PROCESSED_FILE, []))

    posts = get_posts()
    new_posts = [p for p in posts if p["link"] not in processed]
    log(f"   {len(posts)} posts found, {len(new_posts)} new")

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
            add_restaurant(restaurants, place, post)
        processed.add(post["link"])

    log("3. Finding map locations")
    for r in restaurants:
        if r["lat"] is None:
            spot = find_location(r["name"], r.get("address"))
            if spot:
                r["lat"], r["lng"] = spot
            else:
                log(f"   ? No location for {r['name']} (will retry next run)")

    restaurants.sort(key=lambda r: max((p["date"] or "" for p in r["posts"]), default=""), reverse=True)
    write_json(RESTAURANTS_FILE, {
        "updated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "restaurants": restaurants,
    })
    write_json(PROCESSED_FILE, sorted(processed))
    log(f"Done. {len(restaurants)} places saved to {RESTAURANTS_FILE.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
