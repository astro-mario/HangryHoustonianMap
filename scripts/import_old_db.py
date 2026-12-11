"""
import_old_db.py - one-time move of the old version's data into the new map.

The old version (FastAPI + SQLite) kept its places in
backend\\data\\restaurants.db and its photos in backend\\data\\images\\.
That database was never in git, so it is only on your own computer.
This script copies it into the files the new version uses:

  site/restaurants.json        the places (merged with any already there)
  site/images/<post id>.jpg    the saved photos
  data/processed_posts.json    the posts already read, so Claude is not paid twice

It does not call Claude or OpenStreetMap, and it does not change the old database.
Places that are not an allowed venue type are left out.

Run it once (Windows, from the project folder):
    python scripts\\import_old_db.py
or give the database path:
    python scripts\\import_old_db.py "C:\\path\\to\\restaurants.db"
"""

import shutil
import sqlite3
import sys
from pathlib import Path

# Re-use the new script's helpers and files, so both agree on the data format.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from update_map import (  # noqa: E402
    IMAGES_DIR, PROCESSED_FILE, RESTAURANTS_FILE, ROOT,
    add_restaurant, post_id, read_json, write_json,
)

DEFAULT_DB = ROOT / "backend" / "data" / "restaurants.db"


def main() -> int:
    db_path = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_DB
    if not db_path.exists():
        print(f"Old database not found: {db_path}")
        return 1
    old_images = db_path.parent / "images"

    con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)  # read-only
    con.row_factory = sqlite3.Row
    rows = con.execute("SELECT * FROM restaurants ORDER BY pub_date").fetchall()
    links = [r["link"] for r in con.execute(
        "SELECT link FROM feed_items WHERE processing_status IN ('processed', 'skipped') AND link IS NOT NULL"
    )]
    con.close()

    data = read_json(RESTAURANTS_FILE, {"updated": None, "restaurants": []})
    restaurants = data["restaurants"]

    for row in rows:
        # Copy the cached photo, named by post id like the new version does.
        photo = None
        if row["post_url"] and row["image_path"] and (old_images / row["image_path"]).exists():
            target = IMAGES_DIR / f"{post_id(row['post_url'])}.jpg"
            target.parent.mkdir(parents=True, exist_ok=True)
            if not target.exists():
                shutil.copyfile(old_images / row["image_path"], target)
            photo = f"images/{target.name}"

        found = {
            "name": row["name"],
            "address": row["address"],
            "cuisine": row["cuisine"],
            "price": row["price_range"],
            "summary": row["description"],
        }
        post = {
            "link": row["post_url"],
            "date": (row["pub_date"] or "")[:10] or None,
            "photo": photo,
        }
        entry = add_restaurant(restaurants, found, post)
        # The old version already found these on the map: keep that work.
        if entry["lat"] is None and row["latitude"] is not None:
            entry["lat"], entry["lng"] = row["latitude"], row["longitude"]
        entry["neighborhood"] = entry.get("neighborhood") or row["neighborhood"]
        # The old database has no venue type; every place in it was already
        # curated, so mark it as a restaurant. Edit restaurants.json for bars etc.
        entry["venue_type"] = entry.get("venue_type") or "restaurant"
        print(f"+ {row['name']}")

    restaurants.sort(key=lambda r: max((p["date"] or "" for p in r["posts"]), default=""), reverse=True)
    data["restaurants"] = restaurants
    write_json(RESTAURANTS_FILE, data)
    write_json(PROCESSED_FILE, sorted(set(read_json(PROCESSED_FILE, [])) | set(links)))
    print(f"Done. {len(restaurants)} places in {RESTAURANTS_FILE.relative_to(ROOT)}, "
          f"{len(links)} old posts marked as read.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
