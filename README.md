# Houston Food Map

An automated map of Houston restaurant recommendations sourced from
[@houstonsgotspice](https://instagram.com/houstonsgotspice) via RSS feed.

## How it works

```
RSS feed (rss.app) → RSS parser → Claude AI extraction → Nominatim geocoding → SQLite → FastAPI → Leaflet map
```

1. **RSS parser** — fetches `https://rss.app/feeds/yalyVI7SA2C10Pz3.xml`, strips HTML descriptions
2. **Claude extractor** — `claude-haiku-4-5-20251001` pulls name, address, cuisine, price, hours from post text
3. **Geocoder** — Nominatim (OpenStreetMap) converts addresses to lat/lon
4. **Storage** — SQLite via SQLAlchemy; deduplicates by RSS GUID
5. **Scheduler** — APScheduler polls the feed every 60 min in the background
6. **Frontend** — Leaflet map + sidebar with search and live feed refresh

## Project structure

```
hou-food-app/
├── backend/
│   └── app/
│       ├── config.py          # Settings (pydantic-settings + .env)
│       ├── database.py        # SQLAlchemy engine + session
│       ├── models.py          # ORM: FeedItem, Restaurant
│       ├── schemas.py         # Pydantic API schemas
│       ├── main.py            # FastAPI app + APScheduler lifespan
│       ├── routers/
│       │   ├── restaurants.py # GET /api/restaurants
│       │   └── feed.py        # POST /api/feed/refresh, GET /api/feed/status
│       └── services/
│           ├── rss.py         # Fetch + parse RSS feed
│           ├── extractor.py   # Claude AI restaurant extraction
│           ├── geocoder.py    # Nominatim geocoding
│           └── pipeline.py    # Orchestrates fetch → extract → geocode → store
├── frontend/
│   ├── index.html
│   ├── css/styles.css
│   └── js/
│       ├── api.js             # Fetch wrapper for backend API
│       ├── map.js             # Leaflet map + markers
│       └── app.js             # App bootstrap + event wiring
├── data/                      # SQLite DB (gitignored)
├── .env.example
├── requirements.txt
└── README.md
```

## Setup

### 1. Clone + create env file

```bash
cp .env.example .env
```

Edit `.env` and set your Anthropic API key:
```
ANTHROPIC_API_KEY=sk-ant-...
```

### 2. Create a virtual environment and install dependencies

```bash
python -m venv .venv
source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

### 3. Run the server

```bash
cd backend
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

Open [http://localhost:8000](http://localhost:8000).

### 4. Trigger the first RSS pull

Click **Refresh Feed** in the UI, or call the API directly:

```bash
curl -X POST http://localhost:8000/api/feed/refresh
```

The scheduler will run automatically every 60 minutes after startup.

## API reference

| Method | Path | Description |
|--------|------|-------------|
| `GET` | `/api/restaurants` | List restaurants (supports `?cuisine=`, `?has_coordinates=true`, `?skip=`, `?limit=`) |
| `GET` | `/api/restaurants/{id}` | Single restaurant |
| `POST` | `/api/feed/refresh` | Manually trigger RSS pipeline |
| `GET` | `/api/feed/status` | Feed health + DB counts |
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

## Deployment notes

- The `data/` directory must be writable (SQLite file lives there)
- Run `uvicorn app.main:app --workers 1` in production — SQLite + APScheduler are not safe with multiple workers. Migrate to PostgreSQL + Celery/ARQ for multi-worker deployments.
- Nominatim has a 1 req/s rate limit built in; do not parallelise geocoding calls.
