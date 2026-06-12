"""
Application configuration via environment variables.
All settings can be overridden in a .env file at the project root.
"""

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# Resolve .env relative to this file: backend/app/config.py -> ../../.env
_ENV_FILE = Path(__file__).resolve().parent.parent.parent / ".env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(_ENV_FILE),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Anthropic
    anthropic_api_key: str

    # RSS
    rss_feed_url: str = "https://rss.app/feeds/yalyVI7SA2C10Pz3.xml"
    poll_interval_minutes: int = 60

    # Database
    database_url: str = "sqlite:///./data/restaurants.db"

    # Geocoding (Nominatim requires a descriptive user-agent per OSM ToS)
    nominatim_user_agent: str = "hou-food-app/1.0"

    # Admin endpoints (backfill, delete). Enabled for local curation;
    # set ENABLE_ADMIN=false in production so the public site is read-only.
    enable_admin: bool = True

    # Server
    host: str = "0.0.0.0"
    port: int = 8000


# Module-level singleton - import this everywhere
settings = Settings()
