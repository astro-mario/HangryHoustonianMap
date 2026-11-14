# Houston Food Map

A map of each restaurant that [@houstonsgotspice](https://instagram.com/houstonsgotspice)
recommends on Instagram. Each restaurant shows its cuisine, price level,
neighborhood, and the posts (with dates) that featured it.

The site is static. A scheduled GitHub Action updates the data one time each day.
There is no server and no hosting cost.

## How it works

```mermaid
flowchart LR
    IG[Instagram Graph API<br/>official] --> P[posts.json<br/>new posts only]
    IN[data/inbox/*.json<br/>manual import] --> P
    P --> C[Claude Haiku<br/>extracts restaurants]
    C --> G[OpenStreetMap geocoder<br/>Google place ID as fallback]
    G --> R[restaurants.json]
    O[overrides.json<br/>your hand edits] --> B
    R --> B[site/data/spots.json]
    B --> S[GitHub Pages<br/>Leaflet map]
```

1. **Get posts.** One Graph API call asks for the newest posts. The run stops at the
   first page that has no new post.
2. **Extract.** Claude reads the captions of new posts only and returns the name, address,
   cuisine, price level, and a one-sentence summary in its own words.
3. **Locate.** OpenStreetMap (Nominatim) converts the address to a map position.
4. **Merge.** A second post about the same restaurant is added to that restaurant's
   post list. It does not make a duplicate.
5. **Build and deploy.** The Action commits the data and deploys `site/` to GitHub Pages.

## Terms of service

| Service | How the project obeys the terms |
|---|---|
| Instagram | Only the official Graph API. No scraping, no RSS bridge, no stored photos. Photos and videos show through the official Instagram embed, on demand. Captions are deleted after extraction. |
| OpenStreetMap | Maximum 1 geocoder request each second, a `User-Agent` header, attribution on the map. |
| Google | Optional. Only the place ID is stored (the terms permit this). Google coordinates are not stored and not shown on the OpenStreetMap map (the terms forbid this). |

## Token cost

- A day with no new post makes **zero** Claude calls.
- New captions go to Claude in groups of 8, so the instructions are sent one time for each group.
- The model is `claude-haiku-5-5` at low effort, with structured output (no retries for bad JSON).
- A typical new post costs much less than $0.001.

## Setup

### 1. Publish the site

1. Merge this branch into `main`.
2. In the repository: **Settings → Pages → Source → GitHub Actions**.
3. **Actions → Update and deploy → Run workflow**.

The site is now live, with an empty map. (GitHub Pages on a free plan needs a public repository.)

### 2. Add the Claude key

**Settings → Secrets and variables → Actions → New repository secret**

| Secret | Value |
|---|---|
| `ANTHROPIC_API_KEY` | A key from <https://platform.claude.com> |

### 3. Connect Instagram (official API)

You do not control @houstonsgotspice, so use **Business Discovery**. Your own Instagram
account reads the public posts of the target account. The target account must be a
Business or Creator account.

1. Change your own Instagram account to a Business or Creator account and connect it to a Facebook Page.
2. Make an app at <https://developers.facebook.com> and add the Instagram product.
3. Make a token with the permissions `instagram_basic` and `pages_show_list`
   (Meta can also ask for `pages_read_engagement`). Use a Page token or a System User
   token, because these tokens do not expire. A normal user token stops after 60 days.
4. Find the ID of your Instagram account:
   `GET /me/accounts?fields=instagram_business_account`.
5. Add the secrets:

| Secret | Value |
|---|---|
| `IG_ACCESS_TOKEN` | The token from step 3 |
| `IG_USER_ID` | The ID of **your** Instagram Business account (step 4) |

6. Run the workflow one time with **backfill** selected. This reads the full post history.

Meta reference:
<https://developers.facebook.com/docs/instagram-platform/instagram-graph-api/reference/ig-user/business_discovery>

**If the account owner gives you a token later:** set the repository variable
`IG_MODE` to `owner`, and set `IG_USER_ID` to the ID of the @houstonsgotspice account.

### 4. Optional settings

| Name | Type | Purpose |
|---|---|---|
| `GOOGLE_MAPS_API_KEY` | secret | Places API (New). Used only when OpenStreetMap cannot find a restaurant. |
| `IG_TARGET_USERNAME` | variable | A different account. Default: `houstonsgotspice`. |
| `NOMINATIM_USER_AGENT` | variable | An app name and contact for OpenStreetMap, for example `my-food-map/1.0 (you@example.com)`. |

## Before Instagram is connected: manual import

Put a JSON file in `data/inbox/` and push it. The next run processes the file and deletes it.

```json
[
  {
    "post_url": "https://www.instagram.com/p/SHORTCODE/",
    "caption": "The caption text",
    "posted_at": "2026-11-01T18:00:00+0000"
  }
]
```

## Hand edits

`data/overrides.json` changes or hides a restaurant. The pipeline does not write to this file.
The ID of a restaurant is its `id` in `data/restaurants.json`.

```json
{
  "spots": {
    "some-restaurant": { "cuisine": "Viet-Cajun", "price": "$$" },
    "pin-by-hand": { "lat": 29.7604, "lng": -95.3698, "neighborhood": "Downtown" },
    "not-a-restaurant": { "hidden": true }
  }
}
```

## Run on your computer

```bash
pip install -r requirements.txt pytest
```

```bash
python -m pytest
```

```bash
python -m pipeline update
```

```bash
python -m http.server 8000 -d site
```

Then open <http://localhost:8000>.

## Files

```
pipeline/
  __main__.py     commands: update, update --backfill, build
  instagram.py    official Graph API reader
  extract.py      Claude extraction
  geocode.py      OpenStreetMap geocoder + Google place ID fallback
  store.py        data files, merge rules, site data build
data/
  posts.json        posts already seen (no captions)
  restaurants.json  restaurant records
  overrides.json    your hand edits
  inbox/            manual import
site/               the website (index.html, css, js, vendored Leaflet, data/spots.json)
tests/              pipeline tests (no network)
.github/workflows/update.yml   daily update + deploy
```
