"""
Houston Food Map pipeline.

    python -m pipeline update             daily run: get new posts, extract, locate, build
    python -m pipeline update --backfill  first run: read the full post history
    python -m pipeline build              rebuild site/data/spots.json only

Each step is optional and safe to skip. Without Instagram credentials the run
reads only data/inbox/. Without an Anthropic key, new posts stay "pending".
"""

import argparse
import os
import sys

from . import extract, geocode, instagram, store

ACCOUNT = os.environ.get("IG_TARGET_USERNAME") or "houstonsgotspice"
MAX_GEOCODE_TRIES = 3


def collect_posts(posts: dict, backfill: bool) -> int:
    """Queue new posts from the Graph API and from data/inbox/*.json."""
    added = 0

    if instagram.configured():
        def is_known(url):
            return (store.shortcode(url) or "") in posts

        for post in instagram.fetch_new_posts(ACCOUNT, is_known, full_history=backfill):
            added += store.add_post(posts, post["url"], post["caption"], post["date"])
    else:
        print("Instagram: IG_ACCESS_TOKEN / IG_USER_ID not set. Skipped the API.")

    # Manual import: a JSON list of {"post_url", "caption", "posted_at"}.
    for path in sorted(store.INBOX_DIR.glob("*.json")):
        for item in store.load(path, []):
            added += store.add_post(
                posts, item.get("post_url", ""), item.get("caption"), item.get("posted_at")
            )
        path.unlink()  # captions do not stay in the repository

    return added


def process_pending(posts: dict, restaurants: dict) -> int:
    """Run extraction on pending posts. Returns the number of posts done."""
    pending = [(code, p) for code, p in posts.items() if p["status"] == "pending"]
    if not pending:
        return 0
    if not os.environ.get("ANTHROPIC_API_KEY"):
        print(f"Extraction: ANTHROPIC_API_KEY not set. {len(pending)} post(s) stay pending.")
        return 0

    pending.sort(key=lambda item: item[1].get("date") or "")  # oldest first
    done = 0
    size = extract.CHUNK_SIZE
    for start in range(0, len(pending), size):
        chunk = pending[start : start + size]
        venues_by_post = extract.extract([p["caption"] for _, p in chunk])

        for (code, post), venues in zip(chunk, venues_by_post):
            spot_ids = []
            for venue in venues:
                spot = store.merge_venue(restaurants, venue, post)
                spot_ids.append(spot["id"])
            post["status"] = "done" if spot_ids else "skipped"
            if spot_ids:
                post["spots"] = spot_ids
            del post["caption"]
            done += 1

        # Save after each chunk: a failure later does not lose paid work.
        store.save(store.POSTS_FILE, posts)
        store.save(store.RESTAURANTS_FILE, restaurants)
    return done


def locate_missing(restaurants: dict, limit: int) -> int:
    """Geocode restaurants that have no position yet. Returns the number found."""
    found = 0
    todo = [
        s for s in restaurants.values()
        if "lat" not in s and "google_place_id" not in s
        and s.get("geo_tries", 0) < MAX_GEOCODE_TRIES
    ][:limit]
    for spot in todo:
        result = geocode.locate(spot["name"], spot.get("address"))
        if result:
            spot.update(result)
            spot.pop("geo_tries", None)
            found += 1
        else:
            spot["geo_tries"] = spot.get("geo_tries", 0) + 1
    return found


def build() -> int:
    restaurants = store.load(store.RESTAURANTS_FILE, {})
    overrides = store.load(store.OVERRIDES_FILE, {})
    new = store.build_site_data(restaurants, overrides, ACCOUNT)

    # Keep the old timestamp when nothing changed, so the file (and git) stay quiet.
    old = store.load(store.SPOTS_FILE, {})
    if old.get("spots") == new["spots"] and old.get("account") == new["account"]:
        new["updated_at"] = old.get("updated_at", new["updated_at"])
    store.save(store.SPOTS_FILE, new)
    return len(new["spots"])


def update(backfill: bool) -> int:
    posts = store.load(store.POSTS_FILE, {})
    restaurants = store.load(store.RESTAURANTS_FILE, {})
    failed = False

    try:
        added = collect_posts(posts, backfill)
        print(f"New posts: {added}")
    except instagram.InstagramError as exc:
        print(f"::error::{exc}")
        failed = True
    store.save(store.POSTS_FILE, posts)

    try:
        print(f"Posts extracted: {process_pending(posts, restaurants)}")
    except Exception as exc:  # keep the work that is already saved
        print(f"::error::Extraction failed: {exc}")
        failed = True

    located = locate_missing(restaurants, limit=500 if backfill else 40)
    print(f"Restaurants located: {located}")
    store.save(store.POSTS_FILE, posts)
    store.save(store.RESTAURANTS_FILE, restaurants)

    print(f"Spots on the site: {build()}")
    return 1 if failed else 0


def main() -> int:
    parser = argparse.ArgumentParser(prog="pipeline")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("build")
    sub.add_parser("update").add_argument("--backfill", action="store_true")
    args = parser.parse_args()

    if args.command == "build":
        print(f"Spots on the site: {build()}")
        return 0
    return update(args.backfill)


if __name__ == "__main__":
    sys.exit(main())
