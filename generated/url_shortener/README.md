# Scalable URL Shortener Reference Service

Production-minded reference implementation produced for the mandatory use case:
> *"Build a scalable URL shortener service with APIs, persistence, and analytics."*

## Architecture Highlights
- **REST API (`app/main.py` & `openapi.yaml`)**: FastAPI service exposing URL shortening (`POST /api/v1/urls`), low-latency redirection (`GET /r/{code}`), telemetry queries (`GET /api/v1/urls/{code}/analytics`), cache-invalidating deletion (`DELETE /api/v1/urls/{code}`), and operational health checks (`GET /health`).
- **Persistence (`app/models.py`)**: SQLAlchemy 2.0 ORM with `URLRecord` (indexed on `created_at` and `expires_at`) and `ClickEvent` tables. Uses SQLite out-of-the-box for zero-config local evaluation and switches seamlessly to PostgreSQL 16 via `DATABASE_URL`.
- **Cache-Aside & Safe Invalidation (`app/cache.py`)**: `URLCache` supports Redis (`REDIS_URL`) with automatic fallback to a thread-safe in-memory LRU cache (`InMemoryLRUCache`) with TTL enforcement, hit/miss telemetry, and explicit eviction on URL deletion or expiration (`X-Cache: HIT | MISS`).
- **Asynchronous Analytics Pipeline (`app/analytics.py`)**: `AnalyticsBuffer` decouples click event ingestion from the `GET /r/{code}` hot path, hashing client IP + User-Agent for privacy-safe unique visitor counting and flushing batches via background tasks.

## Quickstart
```bash
# Run from the repository root using the project virtualenv:
pytest generated/url_shortener/tests -v

# Start the HTTP server:
PYTHONPATH=generated/url_shortener uvicorn app.main:app --reload --port 8000
```

## Endpoints
| Method | Path | Description |
| :--- | :--- | :--- |
| `POST` | `/api/v1/urls` | Create a short URL (supports optional `custom_alias` and `expires_in_seconds`) |
| `GET` | `/r/{code}` | `307 Temporary Redirect` with Cache-Aside (`X-Cache: HIT\|MISS`) & async click queueing |
| `GET` | `/api/v1/urls/{code}/analytics` | Aggregated click count, unique visitors, user-agent breakdown, and cache stats |
| `DELETE` | `/api/v1/urls/{code}` | Soft-delete short code and immediately invalidate cache |
| `GET` | `/health` | Operational readiness check for DB, cache backend, and analytics buffer |
