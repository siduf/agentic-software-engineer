"""Unit and integration tests for the Scalable URL Shortener Service."""
import uuid
from datetime import UTC, datetime, timedelta

from app.main import analytics_buffer, app, cache, engine, init_db
from app.models import URLRecord
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

init_db()
client = TestClient(app)


def setup_function() -> None:
    cache.clear()
    analytics_buffer.flush()


def test_health_endpoint():
    res = client.get("/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"
    assert body["database"] == "connected"
    assert "cache_backend" in body


def test_create_and_redirect():
    created = client.post("/api/v1/urls", json={"url": "https://example.com/path"})
    assert created.status_code == 201
    data = created.json()
    code = data["code"]
    assert data["original_url"] == "https://example.com/path"

    # First redirect should hit cache (warmed at creation)
    redirected = client.get(f"/r/{code}", follow_redirects=False)
    assert redirected.status_code == 307
    assert redirected.headers["location"] == "https://example.com/path"
    assert redirected.headers["x-cache"] == "HIT"


def test_cache_miss_then_hit():
    created = client.post("/api/v1/urls", json={"url": "https://example.org/cache-test"})
    code = created.json()["code"]
    # Evict from cache to simulate cold read
    cache.invalidate(code)

    first = client.get(f"/r/{code}", follow_redirects=False)
    assert first.status_code == 307
    assert first.headers["x-cache"] == "MISS"

    second = client.get(f"/r/{code}", follow_redirects=False)
    assert second.status_code == 307
    assert second.headers["x-cache"] == "HIT"


def test_custom_alias_and_conflict():
    alias = f"custom-{uuid.uuid4().hex[:6]}"
    first = client.post(
        "/api/v1/urls",
        json={"url": "https://example.com/first", "custom_alias": alias},
    )
    assert first.status_code == 201
    assert first.json()["code"] == alias

    conflict = client.post(
        "/api/v1/urls",
        json={"url": "https://example.com/second", "custom_alias": alias},
    )
    assert conflict.status_code == 409


def test_unknown_code_returns_404():
    response = client.get("/r/notreal1", follow_redirects=False)
    assert response.status_code == 404


def test_analytics_increments_and_tracks_user_agents():
    created = client.post("/api/v1/urls", json={"url": "https://example.org/analytics"})
    code = created.json()["code"]

    client.get(
        f"/r/{code}",
        headers={"User-Agent": "Mozilla/5.0 TestAgent/1.0", "Referer": "https://news.ycombinator.com"},
        follow_redirects=False,
    )
    client.get(
        f"/r/{code}",
        headers={"User-Agent": "curl/8.4.0"},
        follow_redirects=False,
    )

    analytics = client.get(f"/api/v1/urls/{code}/analytics")
    assert analytics.status_code == 200
    payload = analytics.json()
    assert payload["click_count"] == 2
    assert payload["unique_visitors"] == 2
    assert payload["top_user_agents"]["Mozilla/5.0 TestAgent/1.0"] == 1
    assert payload["top_user_agents"]["curl/8.4.0"] == 1


def test_expired_url_returns_410_gone():
    created = client.post(
        "/api/v1/urls",
        json={"url": "https://example.com/expiring", "expires_in_seconds": 60},
    )
    code = created.json()["code"]

    # Force expiry in DB and evict cache
    with Session(engine) as session:
        rec = session.get(URLRecord, code)
        rec.expires_at = datetime.now(UTC) - timedelta(seconds=10)
        session.commit()
    cache.invalidate(code)

    res = client.get(f"/r/{code}", follow_redirects=False)
    assert res.status_code == 410


def test_delete_url_invalidates_cache_and_returns_404():
    created = client.post("/api/v1/urls", json={"url": "https://example.com/to-delete"})
    code = created.json()["code"]

    deleted = client.delete(f"/api/v1/urls/{code}")
    assert deleted.status_code == 204

    after = client.get(f"/r/{code}", follow_redirects=False)
    assert after.status_code == 404


def test_invalid_url_rejected_with_422():
    res = client.post("/api/v1/urls", json={"url": "not-a-valid-url"})
    assert res.status_code == 422


def test_root_dashboard():
    res = client.get("/")
    assert res.status_code == 200
    assert "Scalable URL Shortener Service" in res.text
