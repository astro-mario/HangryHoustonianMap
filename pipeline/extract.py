"""
Get restaurant data from post captions with Claude.

Token use is kept low:
  - Claude runs only for posts that are new. No new post = no API call.
  - Several captions go in one request, so the instructions are sent one time.
  - The smallest current model (Haiku) at low effort does this task well.
  - Structured output gives valid JSON each time, so there are no retries
    for bad formats.
"""

from typing import Literal, Optional

import anthropic
from pydantic import BaseModel

MODEL = "claude-haiku-5-5"
CHUNK_SIZE = 8          # captions for each request
MAX_CAPTION_CHARS = 2200  # Instagram's own caption limit

VenueType = Literal[
    "restaurant", "bar", "coffee_shop", "bakery", "dessert_shop",
    "grocery", "market", "food_hall", "food_truck",
]


class Venue(BaseModel):
    post: int
    name: str
    venue_type: VenueType
    address: Optional[str] = None
    instagram_handle: Optional[str] = None
    cuisine: Optional[str] = None
    price: Optional[Literal["$", "$$", "$$$", "$$$$"]] = None
    description: Optional[str] = None


class Extraction(BaseModel):
    venues: list[Venue]


SYSTEM = """\
You extract restaurant data from Instagram captions written by a Houston, TX food account.
The user message has numbered captions. Return one venue object for each food or drink
business that a caption recommends, with "post" set to the caption number.

Include only businesses with a fixed location that the public can visit in the greater
Houston area: restaurants, bars, coffee and tea shops, bakeries, dessert shops, groceries,
markets, food halls, and food trucks with a regular location.

Return no venue for: personal chefs, caterers, home bakers, delivery-only or meal-prep
businesses, one-time events and pop-ups, giveaways, travel outside the Houston area, and
captions that are not about a food business.

Fields:
- name: the business name as people know it, without the @ handle.
- address: the street address, only if the caption gives it. Add the city and "TX".
- instagram_handle: the business's handle with "@", only if the caption gives it.
- cuisine: one short label, for example "Mexican", "Viet-Cajun", "Coffee". Null if not clear.
- price: "$" to "$$$$", only if the caption gives prices or a clear clue. Null if not.
- description: one sentence, 25 words maximum, in your own words, on what the caption
  recommends there. Do not copy the caption.

Use only what the captions say. Use null when a caption does not give a value."""


def extract(captions: list[str]) -> list[list[dict]]:
    """Return one list of venue dicts for each caption, in the same order."""
    client = anthropic.Anthropic()
    results: list[list[dict]] = [[] for _ in captions]

    for start in range(0, len(captions), CHUNK_SIZE):
        chunk = captions[start : start + CHUNK_SIZE]
        prompt = "\n\n".join(
            f"<caption n={i + 1}>\n{text[:MAX_CAPTION_CHARS]}\n</caption>"
            for i, text in enumerate(chunk)
        )
        response = client.messages.parse(
            model=MODEL,
            max_tokens=4000,
            system=SYSTEM,
            output_config={"effort": "low"},
            messages=[{"role": "user", "content": prompt}],
            output_format=Extraction,
        )
        if response.stop_reason != "end_turn" or response.parsed_output is None:
            raise RuntimeError(f"Extraction stopped early: {response.stop_reason}")

        for venue in response.parsed_output.venues:
            if 1 <= venue.post <= len(chunk) and venue.name.strip():
                record = venue.model_dump(exclude={"post"}, exclude_none=True)
                record["name"] = venue.name.strip()
                results[start + venue.post - 1].append(record)
    return results
