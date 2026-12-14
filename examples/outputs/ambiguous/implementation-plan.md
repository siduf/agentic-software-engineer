# Implementation Plan & Code Specification

## 1. Module Structure (`generated/url_shortener/`)
- `app/models.py`: SQLAlchemy 2.0 `URLRecord` and `ClickEvent` models + Pydantic v2 schemas (`CreateURLRequest`, `CreateURLResponse`, `AnalyticsResponse`, `HealthResponse`).
- `app/cache.py`: `URLCache` implementing Cache-Aside over Redis with automatic fallback to a thread-safe `OrderedDict` LRU cache and explicit `invalidate(code)`.
- `app/analytics.py`: `AnalyticsBuffer` providing non-blocking `enqueue()`, `flush()`, and `get_summary(code)`.
- `app/main.py`: FastAPI application wiring all routes, lifespan database initialization, and background analytics flushing.
- `tests/test_api.py`: 9 comprehensive unit and integration tests.

## 2. Core Redirect & Cache-Aside Implementation
```python
@app.get("/r/{code}")
def redirect_to_url(code: str, request: Request, background_tasks: BackgroundTasks) -> Response:
    cached = cache.get(code)
    if cached is not None:
        analytics_buffer.enqueue(code=code, user_agent=request.headers.get("user-agent"))
        background_tasks.add_task(analytics_buffer.flush)
        return Response(status_code=307, headers={"Location": cached.original_url, "X-Cache": "HIT"})

    with Session(engine) as session:
        record = session.get(URLRecord, code)
        if record is None or not record.is_active:
            raise HTTPException(status_code=404, detail="Short URL not found")
        if record.expires_at and datetime.now(timezone.utc) >= record.expires_at.replace(tzinfo=timezone.utc):
            cache.invalidate(code)
            raise HTTPException(status_code=410, detail="Short URL has expired")
        destination = record.original_url
        expires_at = record.expires_at

    cache.set(code=code, original_url=destination, expires_at=expires_at)
    analytics_buffer.enqueue(code=code, user_agent=request.headers.get("user-agent"))
    background_tasks.add_task(analytics_buffer.flush)
    return Response(status_code=307, headers={"Location": destination, "X-Cache": "MISS"})
```
