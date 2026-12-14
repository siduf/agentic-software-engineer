"""Data models and Pydantic schemas for the URL Shortener service."""
from __future__ import annotations

from datetime import UTC, datetime

from pydantic import BaseModel, Field, HttpUrl, field_validator
from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, String
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def utc_now() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    pass


class URLRecord(Base):
    """Primary persistent mapping from short code to destination URL."""

    __tablename__ = "urls"

    code: Mapped[str] = mapped_column(String(32), primary_key=True)
    original_url: Mapped[str] = mapped_column(String(2048), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    click_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    __table_args__ = (
        Index("ix_urls_created_at", "created_at"),
        Index("ix_urls_expires_at", "expires_at"),
    )


class ClickEvent(Base):
    """Granular click telemetry persisted by the asynchronous analytics worker."""

    __tablename__ = "click_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(
        String(32), ForeignKey("urls.code", ondelete="CASCADE"), index=True, nullable=False
    )
    clicked_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    user_agent: Mapped[str | None] = mapped_column(String(512), nullable=True)
    referrer: Mapped[str | None] = mapped_column(String(512), nullable=True)
    client_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)


class CreateURLRequest(BaseModel):
    url: HttpUrl = Field(..., description="Destination HTTP/HTTPS URL to shorten")
    custom_alias: str | None = Field(
        default=None,
        min_length=3,
        max_length=32,
        pattern=r"^[a-zA-Z0-9_-]+$",
        description="Optional custom short code (alphanumeric, hyphen, underscore)",
    )
    expires_in_seconds: int | None = Field(
        default=None,
        ge=1,
        le=31_536_000,
        description="Optional TTL in seconds (up to 1 year)",
    )

    @field_validator("url")
    @classmethod
    def reject_localhost_loops(cls, v: HttpUrl) -> HttpUrl:
        if v.scheme not in ("http", "https"):
            raise ValueError("Only http and https URLs are supported")
        return v


class CreateURLResponse(BaseModel):
    code: str
    short_path: str
    original_url: str
    created_at: datetime
    expires_at: datetime | None = None


class AnalyticsResponse(BaseModel):
    code: str
    original_url: str
    click_count: int
    unique_visitors: int
    created_at: datetime
    expires_at: datetime | None = None
    last_clicked_at: datetime | None = None
    top_user_agents: dict[str, int] = Field(default_factory=dict)
    cache_stats: dict[str, int | float] = Field(default_factory=dict)


class HealthResponse(BaseModel):
    status: str
    database: str
    cache_backend: str
    cache_stats: dict[str, int | float]
    pending_analytics_events: int
