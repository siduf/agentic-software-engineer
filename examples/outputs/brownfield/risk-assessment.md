# Risk Register, Failure Modes & Validation Strategy

## 1. Engineering Risk Matrix
| ID | Risk / Failure Scenario | Severity | Likelihood | Impact | Mitigation & Guardrail Implemented |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **R1** | **Cache Stampede / Stale Redirects** on deleted or expired links | High | Medium | Users redirected to dead/unauthorized URLs | `URLCache` enforces epoch TTL on every read and `DELETE /api/v1/urls/{code}` calls `cache.invalidate(code)` synchronously. |
| **R2** | **Hot-Key Database Contention** during viral link traffic spikes | High | High | Synchronous `click_count` updates lock `urls` row and degrade redirect latency | Clicks are queued in `AnalyticsBuffer` and flushed asynchronously in batches off the redirect critical path. |
| **R3** | **Redis Outage / Network Partition** | Medium | Low | Complete redirect outage if hard-dependent on Redis | `URLCache` wraps Redis operations in `try/except` with automatic fallback to local `InMemoryLRUCache` + primary DB. |
| **R4** | **Short Code Collision** as keyspace fills | Medium | Low | `IntegrityError` on `POST /api/v1/urls` | 7-char Base62 ($3.52 \times 10^{12}$ keys) with up to 8 bounded allocation retries before returning `503 Service Unavailable`. |
| **R5** | **Open Redirect / Malicious URL Abuse** | High | Medium | Phishing or SSRF loops via shortened links | Pydantic `HttpUrl` strict scheme validation (`http`/`https` only) + custom alias regex allowlist (`^[a-zA-Z0-9_-]+$`). |
| **R6** | **PII Leakage in Analytics Telemetry** | Medium | Medium | GDPR/privacy compliance risk from storing raw client IPs | `AnalyticsBuffer.hash_client()` hashes IP + User-Agent via SHA-256 (truncated to 16 hex chars) before persistence. |

## 2. Multi-Layer Validation Strategy
1. **Schema & DAG Validation**: Verify `RequirementSpec` and `TaskPlan` against Pydantic schemas; verify DAG acyclicity via Kahn's topological sort.
2. **Contract Validation**: Parse `openapi.yaml` and confirm all endpoints, parameters, and status codes (`201`, `307`, `404`, `409`, `410`, `422`, `204`) match implementation.
3. **AST Syntax Verification**: Parse all generated Python code blocks with `ast.parse` prior to execution.
4. **Sandboxed Integration Test Execution**: Run `pytest generated/url_shortener/tests` verifying creation, redirect (`X-Cache: HIT/MISS`), custom alias conflict (`409`), expiry (`410`), deletion invalidation (`204 -> 404`), and analytics aggregation.
