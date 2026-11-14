"""Pipeline tests. No network: Instagram, Claude, and the geocoder are replaced."""

import json

import pytest

import pipeline.__main__ as main
from pipeline import extract, geocode, instagram, store


@pytest.fixture
def repo(tmp_path, monkeypatch):
    """Point all data files at a temporary directory."""
    monkeypatch.setattr(store, "POSTS_FILE", tmp_path / "posts.json")
    monkeypatch.setattr(store, "RESTAURANTS_FILE", tmp_path / "restaurants.json")
    monkeypatch.setattr(store, "OVERRIDES_FILE", tmp_path / "overrides.json")
    monkeypatch.setattr(store, "SPOTS_FILE", tmp_path / "spots.json")
    monkeypatch.setattr(store, "INBOX_DIR", tmp_path / "inbox")
    (tmp_path / "inbox").mkdir()
    for name in ("IG_ACCESS_TOKEN", "IG_USER_ID", "ANTHROPIC_API_KEY", "GOOGLE_MAPS_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(
        geocode, "locate", lambda name, address: {"lat": 29.7, "lng": -95.4, "neighborhood": "Montrose"}
    )
    return tmp_path


def fake_extract(captions):
    """One venue for each caption that names a 'Cafe'."""
    return [
        [{"name": c.split("|")[0], "venue_type": "restaurant", "cuisine": "Thai", "price": "$$"}]
        if "Cafe" in c else []
        for c in captions
    ]


def write_inbox(repo, posts):
    (repo / "inbox" / "import.json").write_text(json.dumps(posts))


def test_shortcode_and_slug():
    assert store.shortcode("https://www.instagram.com/p/Abc_1-x/") == "Abc_1-x"
    assert store.shortcode("https://www.instagram.com/reel/XYZ/?igsh=1") == "XYZ"
    assert store.shortcode("https://www.instagram.com/someuser/p/XYZ/") == "XYZ"
    assert store.shortcode("https://example.com/p/XYZ/") is None
    assert store.slug("Café & Bar #1") == "cafe-and-bar-1"


def test_no_credentials_is_a_clean_no_op(repo):
    assert main.update(backfill=False) == 0
    assert json.loads(store.SPOTS_FILE.read_text())["spots"] == []


def test_inbox_post_becomes_a_spot(repo, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")
    monkeypatch.setattr(extract, "extract", fake_extract)
    write_inbox(repo, [
        {"post_url": "https://www.instagram.com/p/AAA/", "caption": "Thai Cafe|great", "posted_at": "2026-01-05T12:00:00+0000"},
        {"post_url": "https://www.instagram.com/p/BBB/", "caption": "my vacation", "posted_at": "2026-01-06T12:00:00+0000"},
        {"post_url": "https://www.instagram.com/p/CCC/", "caption": "", "posted_at": None},
    ])

    assert main.update(backfill=False) == 0

    posts = json.loads(store.POSTS_FILE.read_text())
    assert {c: p["status"] for c, p in posts.items()} == {"AAA": "done", "BBB": "skipped", "CCC": "skipped"}
    assert all("caption" not in p for p in posts.values()), "captions must not stay in the repo"
    assert not (repo / "inbox" / "import.json").exists()

    (spot,) = json.loads(store.SPOTS_FILE.read_text())["spots"]
    assert spot["name"] == "Thai Cafe" and spot["price"] == "$$" and spot["lat"] == 29.7
    assert spot["posts"] == [{"url": "https://www.instagram.com/p/AAA/", "date": "2026-01-05T12:00:00+0000"}]
    assert "query=Thai+Cafe" in spot["maps_url"]


def test_second_post_about_same_restaurant_is_attached(repo, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")
    monkeypatch.setattr(extract, "extract", fake_extract)
    write_inbox(repo, [{"post_url": "https://www.instagram.com/p/AAA/", "caption": "Thai Cafe|one", "posted_at": "2025-01-01T00:00:00+0000"}])
    main.update(backfill=False)
    write_inbox(repo, [
        {"post_url": "https://www.instagram.com/p/DDD/", "caption": "THAI Cafe|again", "posted_at": "2026-02-01T00:00:00+0000"},
        {"post_url": "https://www.instagram.com/p/AAA/", "caption": "Thai Cafe|duplicate", "posted_at": None},
    ])
    main.update(backfill=False)

    (spot,) = json.loads(store.SPOTS_FILE.read_text())["spots"]
    assert [p["url"][-4:-1] for p in spot["posts"]] == ["DDD", "AAA"]  # newest first


def test_same_name_different_street_number_is_a_second_location():
    restaurants = {}
    post = {"url": "u1", "date": "2026-01-01"}
    store.merge_venue(restaurants, {"name": "Taco Spot", "address": "100 Main St, Houston, TX"}, post)
    store.merge_venue(restaurants, {"name": "Taco Spot", "address": "900 Westheimer Rd, Houston, TX"}, {"url": "u2"})
    store.merge_venue(restaurants, {"name": "Taco Spot"}, {"url": "u3"})
    assert sorted(restaurants) == ["taco-spot", "taco-spot-2"]
    assert len(restaurants["taco-spot"]["posts"]) == 2


def test_failed_extraction_keeps_posts_pending(repo, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")

    def boom(captions):
        raise RuntimeError("api down")

    monkeypatch.setattr(extract, "extract", boom)
    write_inbox(repo, [{"post_url": "https://www.instagram.com/p/AAA/", "caption": "Thai Cafe|x", "posted_at": None}])
    assert main.update(backfill=False) == 1
    assert json.loads(store.POSTS_FILE.read_text())["AAA"]["status"] == "pending"

    monkeypatch.setattr(extract, "extract", fake_extract)
    assert main.update(backfill=False) == 0
    assert json.loads(store.POSTS_FILE.read_text())["AAA"]["status"] == "done"


def test_overrides_hide_and_edit(repo):
    restaurants = {
        "a": {"id": "a", "name": "A", "posts": [{"url": "u", "date": "2026-01-01"}]},
        "b": {"id": "b", "name": "B", "posts": []},
    }
    overrides = {"spots": {"a": {"cuisine": "BBQ", "lat": 1.0, "lng": 2.0}, "b": {"hidden": True}}}
    (spot,) = store.build_site_data(restaurants, overrides, "acct")["spots"]
    assert spot["cuisine"] == "BBQ" and spot["lat"] == 1.0


def test_geocode_gives_up_after_three_tries(repo, monkeypatch):
    monkeypatch.setattr(geocode, "locate", lambda name, address: {})
    restaurants = {"a": {"id": "a", "name": "A", "posts": []}}
    for _ in range(5):
        main.locate_missing(restaurants, limit=10)
    assert restaurants["a"]["geo_tries"] == 3


def test_google_fallback_keeps_only_the_place_id(monkeypatch):
    monkeypatch.setattr(geocode, "_nominatim", lambda query: None)
    monkeypatch.setattr(geocode, "_google_place_id", lambda name, address: "ChIJabc")
    assert geocode.locate("A", "1 Main St Suite 4, Houston, TX") == {"google_place_id": "ChIJabc"}
    spot = {"name": "A", "google_place_id": "ChIJabc"}
    assert store.maps_url(spot).endswith("&query_place_id=ChIJabc")


def test_strip_unit():
    assert geocode._strip_unit("123 Main St Suite 210, Houston, TX") == "123 Main St, Houston, TX"
    assert geocode._strip_unit("123 Main St #5, Houston, TX") == "123 Main St, Houston, TX"


def test_instagram_daily_run_stops_at_known_posts(monkeypatch):
    pages = {
        None: ([{"permalink": "https://www.instagram.com/p/N1/", "caption": "c", "timestamp": "t"},
                {"permalink": "https://www.instagram.com/p/OLD1/"}], "cur1"),
        "cur1": ([{"permalink": "https://www.instagram.com/p/OLD2/"}], "cur2"),
        "cur2": ([{"permalink": "https://www.instagram.com/p/OLD3/"}], None),
    }
    calls = []

    def fake_page(username, mode, after):
        calls.append(after)
        return pages[after]

    monkeypatch.setattr(instagram, "_page", fake_page)
    known = lambda url: "OLD" in url

    new = list(instagram.fetch_new_posts("acct", known))
    assert [p["url"] for p in new] == ["https://www.instagram.com/p/N1/"]
    assert calls == [None, "cur1"]  # stopped at the first page with nothing new

    calls.clear()
    list(instagram.fetch_new_posts("acct", known, full_history=True))
    assert calls == [None, "cur1", "cur2"]


def test_instagram_discovery_query(monkeypatch):
    monkeypatch.setenv("IG_USER_ID", "123")
    seen = {}

    def fake_get(path, params):
        seen.update(path=path, **params)
        return {"business_discovery": {"media": {"data": [], "paging": {"cursors": {"after": "x"}}}}}

    monkeypatch.setattr(instagram, "_get", fake_get)
    assert instagram._page("acct", "discovery", "CUR") == ([], "x")
    assert seen["path"] == "123"
    assert seen["fields"] == "business_discovery.username(acct){media.limit(25).after(CUR){caption,permalink,timestamp}}"
