"""
FastAPI application entry point.

Startup sequence:
  1. Create DB tables (idempotent)
  2. Register API routers
  3. Mount /static → frontend/
  4. Mount GET / → frontend/index.html
  5. Start APScheduler background job for periodic RSS polling
"""

import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger
from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.config import settings
from app.database import SessionLocal, engine
from app.models import Base
from app.routers import feed, restaurants
from app.services.pipeline import run_pipeline

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)

# Resolve the frontend directory relative to this file
_BACKEND_DIR = Path(__file__).resolve().parent.parent   # backend/
_FRONTEND_DIR = _BACKEND_DIR.parent / "frontend"        # project root / frontend


async def _scheduled_pipeline_job():
    """APScheduler calls this; we create and close our own DB session."""
    logger.info("Scheduled RSS pipeline job starting")
    db = SessionLocal()
    try:
        result = await run_pipeline(db)
        logger.info(
            "Scheduled job complete — new: %d, restaurants: %d, errors: %d",
            result["new_items_found"],
            result["restaurants_created"],
            len(result["errors"]),
        )
    except Exception as exc:
        logger.error("Scheduled job failed: %s", exc, exc_info=True)
    finally:
        db.close()


@asynccontextmanager
async def lifespan(app: FastAPI):
    # --- Startup ---
    # Ensure the data directory exists
    os.makedirs("data", exist_ok=True)

    # Create all tables (no-op if they already exist)
    Base.metadata.create_all(bind=engine)
    logger.info("Database tables initialised")

    # Start background scheduler
    scheduler = AsyncIOScheduler()
    scheduler.add_job(
        _scheduled_pipeline_job,
        trigger=IntervalTrigger(minutes=settings.poll_interval_minutes),
        id="rss_pipeline",
        name="RSS Feed Pipeline",
        replace_existing=True,
        max_instances=1,        # never overlap runs
    )
    scheduler.start()
    logger.info(
        "Scheduler started — polling every %d min", settings.poll_interval_minutes
    )

    yield

    # --- Shutdown ---
    scheduler.shutdown(wait=False)
    logger.info("Scheduler stopped")


app = FastAPI(
    title="Houston Food Map",
    description="Tracks Houston restaurant recommendations from @houstonsgotspice.",
    version="1.0.0",
    lifespan=lifespan,
)

# API routers
app.include_router(restaurants.router)
app.include_router(feed.router)

# Serve frontend static files
if _FRONTEND_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(_FRONTEND_DIR)), name="static")

    @app.get("/", include_in_schema=False)
    async def serve_index():
        return FileResponse(str(_FRONTEND_DIR / "index.html"))

else:
    logger.warning("Frontend directory not found at %s", _FRONTEND_DIR)
