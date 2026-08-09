# Houston Food Map — single-container deployment
# Serves the API and the static frontend from one FastAPI process.

FROM python:3.12-slim

WORKDIR /app

# Install dependencies first so Docker layer caching works
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY backend/ backend/
COPY frontend/ frontend/

WORKDIR /app/backend

# data/ holds SQLite + cached images — mount a persistent disk here in production
RUN mkdir -p data

EXPOSE 8000

# Single worker only: SQLite + APScheduler are not multi-worker safe.
# $PORT is provided by Render/Railway; defaults to 8000 locally.
CMD uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1
