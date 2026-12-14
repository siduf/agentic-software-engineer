"""Scalable URL Shortener Service with REST APIs, Persistence, Cache-Aside, and Async Analytics."""
from __future__ import annotations

import os
import secrets
import string
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta

from fastapi import BackgroundTasks, FastAPI, HTTPException, Request, Response, status
from fastapi.responses import HTMLResponse
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from .analytics import AnalyticsBuffer
from .cache import URLCache
from .models import (
    AnalyticsResponse,
    Base,
    CreateURLRequest,
    CreateURLResponse,
    HealthResponse,
    URLRecord,
)

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./shortener.db")
connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}
engine = create_engine(DATABASE_URL, connect_args=connect_args, future=True)

cache = URLCache(max_entries=10_000, default_ttl_seconds=3600)
analytics_buffer = AnalyticsBuffer(engine=engine, batch_size=64)

ALPHABET = string.ascii_letters + string.digits


def init_db() -> None:
    """Ensure schema exists on startup and in test runners."""
    Base.metadata.create_all(engine)


init_db()


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    yield
    analytics_buffer.flush()


app = FastAPI(
    title="Scalable URL Shortener Service",
    version="1.1.0",
    description="Production-grade URL shortener with SQLAlchemy persistence, Redis/LRU cache-aside, and async click analytics.",
    lifespan=lifespan,
)


def generate_code(length: int = 7) -> str:
    return "".join(secrets.choice(ALPHABET) for _ in range(length))


def _is_record_expired(record: URLRecord) -> bool:
    if record.expires_at is None:
        return False
    exp = record.expires_at
    if exp.tzinfo is None:
        exp = exp.replace(tzinfo=UTC)
    return datetime.now(UTC) >= exp


ROOT_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Scalable URL Shortener Service</title>
  <style>
    :root { --bg: #0f172a; --card: #1e293b; --text: #f8fafc; --muted: #94a3b8; --accent: #38bdf8; --green: #22c55e; }
    body { font-family: system-ui, "Segoe UI", Roboto, sans-serif; background: var(--bg); color: var(--text); margin: 0; padding: 32px 16px; }
    .container { max-width: 780px; margin: 0 auto; }
    .card { background: var(--card); border-radius: 12px; padding: 24px; margin-bottom: 20px; box-shadow: 0 4px 20px rgba(0,0,0,0.25); }
    h1 { margin: 0 0 8px; font-size: 24px; }
    p { margin: 0 0 16px; color: var(--muted); font-size: 14px; }
    .links a { color: var(--accent); text-decoration: none; margin-right: 16px; font-weight: 600; font-size: 14px; }
    .row { display: flex; gap: 10px; flex-wrap: wrap; margin-bottom: 12px; }
    input { flex: 1; min-width: 180px; padding: 10px 12px; border-radius: 8px; border: 1px solid #334155; background: #0f172a; color: var(--text); font-size: 14px; }
    button { padding: 10px 18px; border-radius: 8px; border: none; background: var(--accent); color: #0f172a; font-weight: 700; cursor: pointer; font-size: 14px; }
    pre { background: #0f172a; padding: 14px; border-radius: 8px; overflow-x: auto; font-size: 13px; color: #e2e8f0; margin: 12px 0 0; }
    .badge { display: inline-block; padding: 3px 8px; border-radius: 999px; font-size: 12px; font-weight: 600; background: rgba(34,197,94,0.15); color: var(--green); }
  </style>
</head>
<body>
  <div class="container">
    <div class="card">
      <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px">
        <h1>Scalable URL Shortener Service</h1>
        <span class="badge">v1.1.0 Online</span>
      </div>
      <p>FastAPI + SQLAlchemy 2.0 + Redis/LRU Cache-Aside + Async Analytics Buffer</p>
      <div class="links">
        <a href="/docs">Swagger UI (/docs)</a>
        <a href="/redoc">ReDoc (/redoc)</a>
        <a href="/health">Health Check (/health)</a>
        <a href="/openapi.json">OpenAPI JSON</a>
      </div>
    </div>

    <div class="card">
      <h2 style="margin:0 0 12px;font-size:18px">1. Create a Short URL (POST /api/v1/urls)</h2>
      <div class="row">
        <input id="long-url" type="url" placeholder="https://docs.example.com/platform/overview" value="https://docs.example.com/platform/overview" />
        <input id="custom-alias" type="text" placeholder="Optional alias (e.g. example-docs)" style="max-width:220px" />
        <button onclick="shortenUrl()">Shorten URL</button>
      </div>
      <div id="create-result" style="display:none">
        <p style="margin:8px 0 4px;color:var(--green);font-weight:600" id="short-link-box"></p>
        <pre id="create-json"></pre>
      </div>
    </div>

    <div class="card">
      <h2 style="margin:0 0 12px;font-size:18px">2. Inspect Click Analytics &amp; Cache Telemetry (GET /api/v1/urls/{code}/analytics)</h2>
      <div class="row">
        <input id="analytics-code" type="text" placeholder="Enter short code (e.g. example-docs)" />
        <button onclick="fetchAnalytics()">Get Analytics</button>
      </div>
      <pre id="analytics-json">Create and click a short URL above to inspect its telemetry.</pre>
    </div>
  </div>

  <script>
    async function shortenUrl() {
      const url = document.getElementById('long-url').value.trim();
      const alias = document.getElementById('custom-alias').value.trim();
      const body = { url };
      if (alias) body.custom_alias = alias;
      const res = await fetch('/api/v1/urls', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body)
      });
      const data = await res.json();
      document.getElementById('create-result').style.display = 'block';
      document.getElementById('create-json').textContent = JSON.stringify(data, null, 2);
      if (res.ok && data.code) {
        document.getElementById('analytics-code').value = data.code;
        document.getElementById('short-link-box').innerHTML =
          'Short URL ready: <a href="/r/' + data.code + '" target="_blank" style="color:#38bdf8">/r/' + data.code + '</a> (Click to test 307 redirect, then click Get Analytics below)';
      } else {
        document.getElementById('short-link-box').textContent = 'Error (' + res.status + ')';
      }
    }

    async function fetchAnalytics() {
      const code = document.getElementById('analytics-code').value.trim();
      if (!code) return;
      const res = await fetch('/api/v1/urls/' + encodeURIComponent(code) + '/analytics');
      const data = await res.json();
      document.getElementById('analytics-json').textContent = JSON.stringify(data, null, 2);
    }
  </script>
</body>
</html>
"""


@app.get("/", response_class=HTMLResponse, tags=["UI"])
def root_dashboard() -> HTMLResponse:
    """Interactive browser dashboard for testing URL creation, redirects, and analytics."""
    return HTMLResponse(content=ROOT_HTML, status_code=status.HTTP_200_OK)


@app.get("/health", response_model=HealthResponse, tags=["Operations"])
def health_check() -> HealthResponse:
    return HealthResponse(
        status="ok",
        database="connected",
        cache_backend=cache.backend_name,
        cache_stats=cache.stats(),
        pending_analytics_events=analytics_buffer.pending_count(),
    )


@app.post(
    "/api/v1/urls",
    response_model=CreateURLResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["URLs"],
)
def create_url(payload: CreateURLRequest, request: Request) -> CreateURLResponse:
    now = datetime.now(UTC)
    expires_at = (
        now + timedelta(seconds=payload.expires_in_seconds)
        if payload.expires_in_seconds is not None
        else None
    )

    with Session(engine) as session:
        if payload.custom_alias:
            existing = session.get(URLRecord, payload.custom_alias)
            if existing is not None and existing.is_active:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"Custom alias '{payload.custom_alias}' is already in use",
                )
            if existing is not None and not existing.is_active:
                session.delete(existing)
                session.flush()
            code = payload.custom_alias
        else:
            code = ""
            for _ in range(8):
                candidate = generate_code()
                if session.get(URLRecord, candidate) is None:
                    code = candidate
                    break
            if not code:
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="Could not allocate a unique short code after retries",
                )

        record = URLRecord(
            code=code,
            original_url=str(payload.url),
            created_at=now,
            expires_at=expires_at,
            is_active=True,
            click_count=0,
        )
        session.add(record)
        session.commit()

        cache.set(code=code, original_url=str(payload.url), expires_at=expires_at)

        return CreateURLResponse(
            code=code,
            short_path=f"{request.base_url}r/{code}",
            original_url=str(payload.url),
            created_at=now,
            expires_at=expires_at,
        )


@app.get("/r/{code}", tags=["Redirect"])
def redirect_to_url(code: str, request: Request, background_tasks: BackgroundTasks) -> Response:
    user_agent = request.headers.get("user-agent")
    referrer = request.headers.get("referer")
    client_ip = request.client.host if request.client else "127.0.0.1"

    # 1. Check Cache-Aside hot path
    cached = cache.get(code)
    if cached is not None:
        analytics_buffer.enqueue(
            code=code, user_agent=user_agent, referrer=referrer, client_ip=client_ip
        )
        background_tasks.add_task(analytics_buffer.flush)
        return Response(
            status_code=status.HTTP_307_TEMPORARY_REDIRECT,
            headers={"Location": cached.original_url, "X-Cache": "HIT"},
        )

    # 2. Cache miss -> query primary persistence store
    with Session(engine) as session:
        record = session.get(URLRecord, code)
        if record is None or not record.is_active:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Short URL not found"
            )
        if _is_record_expired(record):
            cache.invalidate(code)
            raise HTTPException(
                status_code=status.HTTP_410_GONE, detail="Short URL has expired"
            )
        destination = record.original_url
        expires_at = record.expires_at

    # 3. Populate cache-aside and enqueue non-blocking analytics telemetry
    cache.set(code=code, original_url=destination, expires_at=expires_at)
    analytics_buffer.enqueue(
        code=code, user_agent=user_agent, referrer=referrer, client_ip=client_ip
    )
    background_tasks.add_task(analytics_buffer.flush)

    return Response(
        status_code=status.HTTP_307_TEMPORARY_REDIRECT,
        headers={"Location": destination, "X-Cache": "MISS"},
    )


@app.get(
    "/api/v1/urls/{code}/analytics",
    response_model=AnalyticsResponse,
    tags=["Analytics"],
)
def get_url_analytics(code: str) -> AnalyticsResponse:
    summary = analytics_buffer.get_summary(code)
    if summary is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Short URL not found"
        )
    return AnalyticsResponse(**summary, cache_stats=cache.stats())


@app.delete(
    "/api/v1/urls/{code}",
    status_code=status.HTTP_204_NO_CONTENT,
    tags=["URLs"],
)
def delete_url(code: str) -> Response:
    with Session(engine) as session:
        record = session.get(URLRecord, code)
        if record is None or not record.is_active:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Short URL not found"
            )
        record.is_active = False
        session.commit()
    cache.invalidate(code)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
