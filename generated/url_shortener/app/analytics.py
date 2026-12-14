"""Non-blocking asynchronous analytics event queue and batch persistence worker."""
from __future__ import annotations

import hashlib
import threading
from collections import deque
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from .models import ClickEvent, URLRecord


@dataclass
class PendingClick:
    code: str
    clicked_at: datetime
    user_agent: str | None
    referrer: str | None
    client_hash: str | None


class AnalyticsBuffer:
    """Decouples click telemetry ingestion from the latency-critical redirect path."""

    def __init__(self, engine: Engine, batch_size: int = 64) -> None:
        self._engine = engine
        self._batch_size = batch_size
        self._queue: deque[PendingClick] = deque()
        self._lock = threading.Lock()

    @staticmethod
    def hash_client(ip: str | None, user_agent: str | None) -> str:
        raw = f"{ip or 'unknown'}|{user_agent or 'unknown'}".encode()
        return hashlib.sha256(raw).hexdigest()[:16]

    def enqueue(
        self,
        code: str,
        user_agent: str | None = None,
        referrer: str | None = None,
        client_ip: str | None = None,
    ) -> None:
        event = PendingClick(
            code=code,
            clicked_at=datetime.now(UTC),
            user_agent=(user_agent or "unknown")[:512],
            referrer=(referrer[:512] if referrer else None),
            client_hash=self.hash_client(client_ip, user_agent),
        )
        with self._lock:
            self._queue.append(event)
            should_flush = len(self._queue) >= self._batch_size
        if should_flush:
            self.flush()

    def pending_count(self) -> int:
        with self._lock:
            return len(self._queue)

    def flush(self) -> int:
        """Persist queued click events and increment aggregate counters in a single transaction."""
        batch: list[PendingClick] = []
        with self._lock:
            while self._queue:
                batch.append(self._queue.popleft())
        if not batch:
            return 0

        counts_by_code: dict[str, int] = {}
        for item in batch:
            counts_by_code[item.code] = counts_by_code.get(item.code, 0) + 1

        with Session(self._engine) as session:
            for code, delta in counts_by_code.items():
                record = session.get(URLRecord, code)
                if record is not None:
                    record.click_count += delta
            for item in batch:
                session.add(
                    ClickEvent(
                        code=item.code,
                        clicked_at=item.clicked_at,
                        user_agent=item.user_agent,
                        referrer=item.referrer,
                        client_hash=item.client_hash,
                    )
                )
            session.commit()
        return len(batch)

    def get_summary(self, code: str) -> dict | None:
        """Flush pending events and return aggregated telemetry for a short code."""
        self.flush()
        with Session(self._engine) as session:
            record = session.get(URLRecord, code)
            if record is None or not record.is_active:
                return None
            events = list(
                session.scalars(select(ClickEvent).where(ClickEvent.code == code)).all()
            )
            unique_visitors = len({e.client_hash for e in events if e.client_hash})
            last_clicked = max((e.clicked_at for e in events), default=None)
            ua_counts: dict[str, int] = {}
            for e in events:
                ua = e.user_agent or "unknown"
                ua_counts[ua] = ua_counts.get(ua, 0) + 1
            return {
                "code": record.code,
                "original_url": record.original_url,
                "click_count": record.click_count,
                "unique_visitors": unique_visitors,
                "created_at": record.created_at,
                "expires_at": record.expires_at,
                "last_clicked_at": last_clicked,
                "top_user_agents": ua_counts,
            }
