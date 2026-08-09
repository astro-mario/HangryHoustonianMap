"""
Claude-powered restaurant extractor.

Given the plain-text body of an Instagram post, uses Claude to extract:
  - Restaurant/business name
  - Street address
  - Instagram handle
  - Cuisine type
  - Price range
  - Hours
  - A short description / highlight blurb

Only extracts businesses with a fixed physical location the public can walk
into (restaurants, bars, cafes, bakeries, groceries, markets...). Personal
chefs, catering-only, and delivery-only businesses are filtered out — both
by the prompt and by a defensive venue_type check in code.

Returns a list of ExtractedRestaurant (one post can mention multiple locations).
Returns an empty list if the post isn't about a qualifying food business.
"""

import json
import logging
from dataclasses import dataclass
from typing import Optional

import anthropic

from app.config import settings

logger = logging.getLogger(__name__)

_client = anthropic.Anthropic(api_key=settings.anthropic_api_key)

# Venue types we put on the map. Anything else the model returns is dropped.
ALLOWED_VENUE_TYPES = {
    "restaurant",
    "bar",
    "coffee_shop",
    "bakery",
    "dessert_shop",
    "grocery",
    "market",
    "food_hall",
    "food_truck",
}

_SYSTEM_PROMPT = """\
You are a restaurant data extractor. You receive the text of an Instagram post
from a Houston food influencer and return structured JSON.

ONLY extract food/drink businesses with a FIXED PHYSICAL LOCATION that the
public can visit in the greater Houston, TX area: restaurants, bars, coffee/tea
shops, bakeries, dessert shops, grocery stores, food markets, food halls, and
food trucks with a stated regular location.

Return an EMPTY ARRAY for:
- Personal chefs, private dining, or catering-only businesses
- Home bakers / cooks who take orders by DM with no storefront
- Meal-prep or delivery-only businesses
- One-off events, festivals, or pop-ups with no permanent venue
- Pure giveaways, personal stories, travel content outside the Houston area,
  or posts not about a food business at all

Rules:
1. Extract ONLY explicitly stated information — never invent or hallucinate details.
2. A single post may mention multiple locations; return an object for each.
3. venue_type must be one of: restaurant, bar, coffee_shop, bakery,
   dessert_shop, grocery, market, food_hall, food_truck.
4. price_range should be "$", "$$", "$$$", or "$$$$" based on context clues.
   If unknown, omit the field.
5. hours should be a human-readable string (e.g. "Mon–Fri 8am–10pm, Sat–Sun 9am–11pm").
   If unknown, omit the field.
6. cuisine should be a concise label like "Mexican", "Turkish", "Seafood", etc.
   Infer from context if confident; otherwise omit.

Output format — a JSON array, no markdown fences:
[
  {
    "name": "Restaurant Name",
    "venue_type": "restaurant",
    "address": "123 Main St, Houston, TX 77002",
    "instagram_handle": "@handle",
    "cuisine": "Mexican",
    "price_range": "$$",
    "hours": "Mon–Fri 11am–9pm",
    "description": "One or two sentences from the post about what makes this place special."
  }
]
"""


@dataclass
class ExtractedRestaurant:
    name: str
    address: Optional[str] = None
    instagram_handle: Optional[str] = None
    cuisine: Optional[str] = None
    price_range: Optional[str] = None
    hours: Optional[str] = None
    description: Optional[str] = None


def extract_restaurants(post_text: str) -> list[ExtractedRestaurant]:
    """
    Call Claude to extract restaurant data from a post's plain text.
    Returns a (possibly empty) list of ExtractedRestaurant.
    Raises anthropic.APIError on API failures — let the pipeline handle retries.
    """
    if not post_text or not post_text.strip():
        return []

    logger.debug("Sending post to Claude for extraction (%d chars)", len(post_text))

    message = _client.messages.create(
        model="claude-haiku-4-5-20251001",   # fast + cheap for structured extraction
        max_tokens=1024,
        system=_SYSTEM_PROMPT,
        messages=[
            {
                "role": "user",
                "content": f"Extract restaurant info from this Instagram post:\n\n{post_text}",
            }
        ],
    )

    raw = message.content[0].text.strip()

    # Strip markdown code fences if the model added them despite instructions
    if raw.startswith("```"):
        lines = raw.splitlines()
        raw = "\n".join(
            line for line in lines if not line.startswith("```")
        ).strip()

    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        logger.error("Claude returned non-JSON: %s\nRaw output: %s", exc, raw)
        return []

    if not isinstance(data, list):
        logger.warning("Expected JSON array from Claude, got: %s", type(data))
        return []

    results: list[ExtractedRestaurant] = []
    for item in data:
        name = item.get("name", "").strip()
        if not name:
            continue

        # Defensive venue gate — don't rely on the prompt alone
        venue_type = (item.get("venue_type") or "").strip().lower()
        if venue_type and venue_type not in ALLOWED_VENUE_TYPES:
            logger.info("Dropping '%s' — venue_type '%s' not allowed", name, venue_type)
            continue

        results.append(
            ExtractedRestaurant(
                name=name,
                address=item.get("address") or None,
                instagram_handle=item.get("instagram_handle") or None,
                cuisine=item.get("cuisine") or None,
                price_range=item.get("price_range") or None,
                hours=item.get("hours") or None,
                description=item.get("description") or None,
            )
        )

    logger.info("Extracted %d restaurant(s) from post", len(results))
    return results
