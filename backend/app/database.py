"""
Database engine, session factory, and base declarative class.

Usage:
    from app.database import get_db, engine
    Base.metadata.create_all(bind=engine)   # called once at startup
"""

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app.config import settings

# connect_args is SQLite-specific: allows the same connection across threads
engine = create_engine(
    settings.database_url,
    connect_args={"check_same_thread": False},
    echo=False,
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


class Base(DeclarativeBase):
    pass


def get_db():
    """FastAPI dependency that yields a DB session and guarantees cleanup."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def ensure_schema() -> None:
    """
    Lightweight SQLite migration: add columns that create_all() won't add to
    pre-existing tables. Safe to run on every startup (no-op when current).

    If this list grows beyond a couple of entries, switch to Alembic.
    """
    from sqlalchemy import inspect, text

    _new_columns = {
        "restaurants": [
            ("neighborhood", "VARCHAR"),
            ("image_path", "VARCHAR"),
        ],
    }

    inspector = inspect(engine)
    with engine.begin() as conn:
        for table, columns in _new_columns.items():
            if table not in inspector.get_table_names():
                continue  # create_all() will build it with all columns
            existing = {col["name"] for col in inspector.get_columns(table)}
            for name, ddl_type in columns:
                if name not in existing:
                    conn.execute(
                        text(f"ALTER TABLE {table} ADD COLUMN {name} {ddl_type}")
                    )
