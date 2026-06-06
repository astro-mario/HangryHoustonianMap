"""
Application configuration via environment variables.
All settings can be overridden in a .env file at the project root.
"""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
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

    # Server
    host: str = "0.0.0.0"
    port: int = 8000


# Module-level singleton — import this everywhere
settings = Settings()
