"""Cache-aside implementation with Redis support and thread-safe in-memory LRU fallback."""
from __future__ import annotations

import json
import os
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass
from datetime import UTC, datetime


@dataclass
class CachedURL:
    code: str
    original_url: str
    expires_at_epoch: float | None = None

    def is_expired(self) -> bool:
        if self.expires_at_epoch is None:
            return False
        return time.time() >= self.expires_at_epoch


class URLCache:
    """Thread-safe cache-aside store supporting Redis with automatic local LRU fallback."""

    def __init__(self, max_entries: int = 10_000, default_ttl_seconds: int = 3600) -> None:
        self._max_entries = max_entries
        self._default_ttl = default_ttl_seconds
        self._lock = threading.Lock()
        self._store: OrderedDict[str, tuple[CachedURL, float]] = OrderedDict()
        self.hits: int = 0
        self.misses: int = 0
        self.invalidations: int = 0
        self._redis = None
        redis_url = os.getenv("REDIS_URL")
        if redis_url:
            try:
                import redis

                client = redis.Redis.from_url(redis_url, decode_responses=True, socket_timeout=0.5)
                client.ping()
                self._redis = client
            except (OSError, ValueError, RuntimeError):
                self._redis = None

    @property
    def backend_name(self) -> str:
        return "redis" if self._redis is not None else "in_memory_lru"

    def get(self, code: str) -> CachedURL | None:
        if self._redis is not None:
            try:
                raw = self._redis.get(f"url:{code}")
                if raw:
                    data = json.loads(raw)
                    entry = CachedURL(**data)
                    if entry.is_expired():
                        self.invalidate(code)
                        self.misses += 1
                        return None
                    self.hits += 1
                    return entry
            except (OSError, ValueError, RuntimeError):
                self._redis = None

        with self._lock:
            item = self._store.get(code)
            if item is None:
                self.misses += 1
                return None
            entry, cache_expiry = item
            if time.time() >= cache_expiry or entry.is_expired():
                self._store.pop(code, None)
                self.misses += 1
                return None
            self._store.move_to_end(code)
            self.hits += 1
            return entry

    def set(
        self,
        code: str,
        original_url: str,
        expires_at: datetime | None = None,
        ttl_seconds: int | None = None,
    ) -> None:
        ttl = ttl_seconds or self._default_ttl
        expires_epoch: float | None = None
        if expires_at is not None:
            if expires_at.tzinfo is None:
                expires_at = expires_at.replace(tzinfo=UTC)
            expires_epoch = expires_at.timestamp()
            remaining = max(1, int(expires_epoch - time.time()))
            ttl = min(ttl, remaining)

        entry = CachedURL(code=code, original_url=original_url, expires_at_epoch=expires_epoch)

        if self._redis is not None:
            try:
                self._redis.setex(f"url:{code}", ttl, json.dumps(entry.__dict__))
            except (OSError, ValueError, RuntimeError):
                self._redis = None

        with self._lock:
            self._store[code] = (entry, time.time() + ttl)
            self._store.move_to_end(code)
            while len(self._store) > self._max_entries:
                self._store.popitem(last=False)

    def invalidate(self, code: str) -> None:
        if self._redis is not None:
            try:
                self._redis.delete(f"url:{code}")
            except (OSError, ValueError, RuntimeError):
                self._redis = None
        with self._lock:
            self._store.pop(code, None)
            self.invalidations += 1

    def clear(self) -> None:
        with self._lock:
            self._store.clear()
            self.hits = 0
            self.misses = 0
            self.invalidations = 0

    def stats(self) -> dict[str, int | float]:
        total = self.hits + self.misses
        hit_rate = round(self.hits / total, 4) if total > 0 else 0.0
        return {
            "hits": self.hits,
            "misses": self.misses,
            "invalidations": self.invalidations,
            "hit_rate": hit_rate,
            "entries": len(self._store),
        }
