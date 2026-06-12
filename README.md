# Houston Food Map

A clean, map-first website that tracks every restaurant recommended by
[@houstonsgotspice](https://instagram.com/houstonsgotspice) — automatically.

New Instagram posts flow in via RSS, Claude extracts the restaurant details,
the address is geocoded, the photo is cached, and the spot appears on the map.
No manual steps.

## How it works

```
RSS feed (rss.app) → RSS parser → Claude extraction → Nominatim geocoding
                                                    → image caching
                                                    → SQLite → FastAPI → Leaflet map
```

1. **RSS parser** — fetches the feed, strips HTML descriptions
2. **Claude extractor** — `claude-haiku-4-5` pulls name, address, cuisine, price, hours from post text
3. **Geocoder** — Nominatim (OpenStreetMap) with a fallback chain: exact address → address minus suite numbers → business name + city. Also captures the neighborhood.
4. **Image cache** — Instagram CDN links expire, so each post photo is downloaded once to `backend/data/images/` and served from `/images/`
5. **Self-heal** — every poll cycle retries failed geocodes and missing images
6. **Scheduler** — APScheduler polls every 60 min; first run fires ~15s after startup
7. **Frontend** — Infatuation-style UI: card list + Leaflet map (CARTO Positron tiles), cuisine/price filter chips, search, mobile list/map toggle

## Project structure

```
hou-food-app/
├── backend/
│   ├── app/
│   │   ├── config.py          # Settings (pydantic-settings + .env)
│   │   ├── database.py        # SQLAlchemy engine + lightweight migrations
│   │   ├── models.py          # ORM: FeedItem, Restaurant
│   │   ├── schemas.py         # Pydantic API schemas
│   │   ├── main.py            # FastAPI app + APScheduler lifespan
│   │   ├── routers/
│   │   │   ├── restaurants.py # GET /api/restaurants
│   │   │   └── feed.py        # POST /api/feed/refresh, GET /api/feed/status
│   │   └── services/
│   │       ├── rss.py         # Fetch + parse RSS feed
│   │       ├── extractor.py   # Claude AI restaurant extraction
│   │       ├── geocoder.py    # Nominatim geocoding w/ fallback chain
│   │       ├── images.py      # Local photo caching
│   │       └── pipeline.py    # fetch → extract → geocode → store → heal
│   └── data/                  # SQLite DB + cached images (gitignored)
├── frontend/
│   ├── index.html
│   ├── css/styles.css
│   └── js/
│       ├── api.js             # Fetch wrapper for backend API
│       ├── map.js             # Leaflet map + markers
│       └── app.js             # State, filters, rendering
├── Dockerfile                 # Single-container production build
├── render.yaml                # One-click Render deployment blueprint
├── .env.example
├── requirements.txt
└── README.md
```

## Run locally (Windows)

```powershell
# 1. One-time setup
copy .env.example .env
# edit .env and set ANTHROPIC_API_KEY=sk-ant-...

python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt

# 2. Start the server
cd backend
uvicorn app.main:app --reload --port 8000
```

Open <http://localhost:8000>. About 15 seconds after startup the scheduler
runs its first poll — new posts, retried geocodes, and cached photos all
happen automatically. To force a run: click nothing, just wait, or
`curl -X POST http://localhost:8000/api/feed/refresh`.

## Deploy (Render)

1. Push this repo to GitHub (the `.gitignore` keeps `.env` and `data/` out)
2. In [Render](https://render.com): **New + → Blueprint** → pick the repo —
   `render.yaml` configures everything including a persistent disk for the
   database and photos
3. Enter your `ANTHROPIC_API_KEY` when prompted

Any Docker host works too: `docker build -t hou-food-map . && docker run -p 8000:8000 --env-file .env -v hou_data:/app/backend/data hou-food-map`

## API reference

| Method | Path | Description |
|--------|------|-------------|
| `GET` | `/api/restaurants` | List restaurants (`?cuisine=`, `?has_coordinates=true`, `?skip=`, `?limit=`) |
| `GET` | `/api/restaurants/{id}` | Single restaurant |
| `POST` | `/api/feed/refresh` | Manually trigger the pipeline (incl. self-heal) |
| `GET` | `/api/feed/status` | Feed health + DB counts |
| `GET` | `/images/{file}` | Locally cached restaurant photos |
| `GET` | `/docs` | Auto-generated Swagger UI |

## Configuration

All settings live in `.env` (see `.env.example`):

| Variable | Default | Description |
|----------|---------|-------------|
| `ANTHROPIC_API_KEY` | — | **Required.** Your Anthropic API key |
| `RSS_FEED_URL` | `https://rss.app/feeds/yalyVI7SA2C10Pz3.xml` | Feed to poll |
| `POLL_INTERVAL_MINUTES` | `60` | How often to check for new posts |
| `DATABASE_URL` | `sqlite:///./data/restaurants.db` | SQLAlchemy DB URL |
| `NOMINATIM_USER_AGENT` | `hou-food-app/1.0` | Required by OSM ToS |

## Operational notes

- **Single worker only** — SQLite + APScheduler are not safe with multiple
  workers. Migrate to PostgreSQL + a task queue for multi-worker deployments.
- Nominatim's 1 req/s rate limit is built into the geocoder; healing is
  capped at 10 geocode retries per cycle so a backlog can't stall a poll.
- The RSS feed only carries recent posts. Older recommendations from the
  account would need a one-time backfill (manual list or a scraping pass).
- To track a different influencer, change `RSS_FEED_URL` (rss.app can build
  a feed from any public Instagram account).
