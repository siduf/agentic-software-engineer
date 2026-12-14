# System Architecture: Scalable URL Shortener (Brownfield Scenario)

## 1. High-Level Architecture & Data Flow
The system separates the **latency-critical redirect read path (`GET /r/{code}`)** from the **write path (`POST /api/v1/urls`)** and **analytics ingestion pipeline**:

```mermaid
graph LR
    Client([Client / Browser]) -->|POST /api/v1/urls| API[FastAPI Stateless Tier]
    Client -->|GET /r/code| API
    API -->|1. Cache-Aside Lookup| Cache[(Redis / Thread-Safe LRU Cache)]
    API -->|2. Read on MISS / Write Mapping| DB[(PostgreSQL / SQLite Primary)]
    API -->|3. Non-Blocking Enqueue| Queue[[AnalyticsBuffer Async Queue]]
    Queue -->|4. Batch Transaction Flush| DB
```

## 2. Core Components
1. **Stateless API Tier (`app/main.py`)**:
   - Handles input validation (`Pydantic v2`), cryptographic Base62 code generation (`secrets.choice` over 62-char alphabet, $62^7 \approx 3.52 \times 10^12$ keyspace), and HTTP 307 redirection.
2. **Cache-Aside & Safe Invalidation Layer (`app/cache.py`)**:
   - Primary lookup store for `GET /r/{code}`.
   - Uses Redis (`SETEX url:{code}`) when `REDIS_URL` is configured, and transparently falls back to a bounded, thread-safe `InMemoryLRUCache` (10,000 keys, TTL-aware).
   - **Coherence Guarantee**: Write-through warmup on creation and synchronous `cache.invalidate(code)` on `DELETE /api/v1/urls/{code}` or TTL expiration (`410 Gone`).
3. **Relational Persistence (`app/models.py`)**:
   - `URLRecord` table stores `code` (PK), `original_url`, `created_at`, `expires_at`, `is_active`, and `click_count`.
   - `ClickEvent` table stores granular telemetry (`clicked_at`, `user_agent`, `referrer`, privacy-safe SHA-256 `client_hash`).
4. **Asynchronous Analytics Worker (`app/analytics.py`)**:
   - Buffers redirect click events in memory and flushes in batches via FastAPI `BackgroundTasks` (or Kafka/Redis Streams at multi-node scale), avoiding synchronous database row locking on hot links.

## 3. Architectural Trade-Offs
| Decision | Chosen Approach | Alternative | Rationale |
| :--- | :--- | :--- | :--- |
| **Redirect Status Code** | `307 Temporary Redirect` | `301 Moved Permanently` | `301` causes browsers to cache redirects indefinitely, bypassing server-side click analytics and preventing target/expiry enforcement. |
| **Short Code Allocation** | Cryptographic 7-char Base62 + retry | Auto-increment ID + Base62 | Prevents enumeration attacks and eliminates single-sequence coordination bottlenecks across API replicas. |
| **Cache Strategy** | Cache-Aside + Write Warmup + Explicit Delete Eviction | Write-Behind Caching | Guarantees durability in the relational store before returning `201 Created` while keeping hot reads in memory. |
| **Analytics Ingestion** | Async In-Memory Buffer + Batch Flush | Synchronous DB `UPDATE` per click | Prevents row-level lock contention on viral links and keeps redirect p99 latency under 10ms. |
