# Testing Approach, Validation & Trade-offs (Deliverable 5)

## 1. Multi-Layer Validation Strategy
Every workflow run passes through five automated verification gates (`src/agentic_engineer/tools/validator.py`):

1. **Contract & Schema Validation (`Pydantic v2`)**:
   - Enforces strict typing on `RequirementSpec`, `CodebaseAnalysis`, `HumanApprovalRecord`, and `TaskPlan`.
2. **Topological DAG Verification (`validate_and_toposort_tasks`)**:
   - Rejects duplicate IDs, missing dependencies, self-dependencies, and circular dependency cycles via Kahn's algorithm.
3. **OpenAPI 3.1 Specification Check (`validate_openapi_spec`)**:
   - Confirms valid OpenAPI 3.x headers, path definitions (`/api/v1/urls`, `/r/{code}`, `/api/v1/urls/{code}/analytics`, `/health`), and response schemas.
4. **Static Python AST Verification (`validate_python_code_blocks`)**:
   - Extracts fenced Python snippets from generated implementation plans and parses them with `ast.parse()` to catch syntax errors before execution.
5. **Sandboxed Pytest Execution (`run_sandboxed_pytest`)**:
   - Runs the reference implementation test suite (`generated/url_shortener/tests/test_api.py`) in a timeout-bounded subprocess.

## 2. Test Suite Coverage (21 Automated Tests)
Run the full suite from the repository root:
```bash
.venv/bin/pytest -v
```
- **`tests/test_workspace.py` (3 tests)**: Verifies workspace path confinement, directory traversal rejection (`../`), and automatic redaction of API keys (`gsk_`, `sk-`, `AQ.`).
- **`tests/test_codebase_analyzer.py` (1 test)**: Verifies brownfield AST discovery of FastAPI routes, SQLAlchemy/Pydantic models, stack dependencies, and impacted components.
- **`tests/test_dag_and_validator.py` (3 tests)**: Verifies parallel wave computation, cycle detection, OpenAPI validation, and Python AST syntax validation.
- **`tests/test_workflow_e2e.py` (5 tests)**: Verifies end-to-end LangGraph execution across Greenfield, Brownfield, Ambiguous (pause & resume), Reviewer Revision loop (`REVISE -> revise -> PASS`), and FastAPI Control Plane endpoints.
- **`generated/url_shortener/tests/test_api.py` (9 tests)**: Verifies `/health`, `POST /api/v1/urls`, `GET /r/{code}` (`307`), cache `MISS -> HIT` transitions, custom alias conflicts (`409`), unknown codes (`404`), expired URLs (`410 Gone`), cache invalidation on `DELETE` (`204 -> 404`), and analytics aggregation.

## 3. Known Limitations & Engineering Trade-offs
- **In-Process Analytics Buffer vs. Distributed Broker**: The reference URL shortener uses an in-process thread-safe `AnalyticsBuffer` flushed via FastAPI `BackgroundTasks` so evaluators can run it with zero external brokers. At multi-region scale (>10k write QPS), this buffer should be backed by Kafka or Redis Streams.
- **SQLite Default vs. PostgreSQL Production Store**: Default persistence uses SQLite (`shortener.db`) for instant single-command evaluation; `docker-compose.yml` and `DATABASE_URL` support drop-in PostgreSQL 16 deployment.
- **Sandboxed Test Runner Scope**: The orchestrator executes allowlisted `pytest` suites rather than arbitrary LLM-generated shell commands to eliminate remote code execution (RCE) risks.
