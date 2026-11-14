"""
Read Instagram posts through the official Instagram Graph API only.

Two modes (IG_MODE):
  discovery  You do not control the target account. Your own Instagram
             Business/Creator account reads the public posts of the target
             account through the Business Discovery endpoint.
  owner      The token belongs to the target account. Reads /{id}/media.

No scraping, no login simulation, no third-party feed service.

Docs: https://developers.facebook.com/docs/instagram-platform/instagram-graph-api/reference/ig-user/business_discovery
"""

import json
import os
import urllib.error
import urllib.parse
import urllib.request

API = "https://graph.facebook.com/v21.0"
# Captions and dates are all that the pipeline uses. Media files are not read.
FIELDS = "caption,permalink,timestamp"
PAGE_SIZE = 25


class InstagramError(RuntimeError):
    pass


def configured() -> bool:
    return bool(os.environ.get("IG_ACCESS_TOKEN") and os.environ.get("IG_USER_ID"))


def _get(path: str, params: dict) -> dict:
    query = urllib.parse.urlencode({**params, "access_token": os.environ["IG_ACCESS_TOKEN"]})
    try:
        with urllib.request.urlopen(f"{API}/{path}?{query}", timeout=30) as response:
            return json.load(response)
    except urllib.error.HTTPError as exc:
        try:
            detail = json.load(exc).get("error", {}).get("message", "")
        except ValueError:
            detail = ""
        # Do not print the URL: it contains the token.
        raise InstagramError(f"Graph API error {exc.code}: {detail}") from None
    except urllib.error.URLError as exc:
        raise InstagramError(f"Graph API network error: {exc.reason}") from None


def _page(username: str, mode: str, after: str | None) -> tuple[list[dict], str | None]:
    user_id = os.environ["IG_USER_ID"]
    if mode == "owner":
        params = {"fields": FIELDS, "limit": PAGE_SIZE}
        if after:
            params["after"] = after
        media = _get(f"{user_id}/media", params)
    else:
        cursor = f".after({after})" if after else ""
        fields = f"business_discovery.username({username}){{media.limit({PAGE_SIZE}){cursor}{{{FIELDS}}}}}"
        media = _get(user_id, {"fields": fields}).get("business_discovery", {}).get("media", {})
    next_cursor = media.get("paging", {}).get("cursors", {}).get("after")
    return media.get("data", []), next_cursor


def fetch_new_posts(username: str, is_known, full_history: bool = False, max_pages: int = 80):
    """
    Yield posts, newest first, as {"url", "caption", "date"}.

    A daily run stops at the first page that has no new post, so it usually
    costs one API call. full_history=True reads all pages (first backfill).
    """
    mode = os.environ.get("IG_MODE", "discovery")
    after = None
    for _ in range(max_pages):
        items, after = _page(username, mode, after)
        new_on_page = 0
        for item in items:
            url = item.get("permalink")
            if not url or is_known(url):
                continue
            new_on_page += 1
            yield {"url": url, "caption": item.get("caption"), "date": item.get("timestamp")}
        if not after or (new_on_page == 0 and not full_history):
            return
