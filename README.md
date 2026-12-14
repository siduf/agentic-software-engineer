# Agentic Software Engineering System

A production-minded multi-agent software engineering system built on **Python 3.11+**, **LangGraph**, **Pydantic v2**, and **FastAPI** that transforms natural-language software requirements into validated, reviewable engineering packages across the SDLC.

## 1. Deliverables Map

| Assignment Deliverable | Location in Repository |
| :--- | :--- |
| **1. Working Prototype & Mandatory Use Case** | `src/agentic_engineer/` (Orchestrator, Agents, AST Analyzer, Validator, CLI, API) & `generated/url_shortener/` (Runnable URL Shortener Service with Cache-Aside & Async Analytics) |
| **2. Architecture Overview & Control Flow** | [`docs/architecture.md`](docs/architecture.md) and [`docs/workflow.md`](docs/workflow.md) |
| **3. Example Scenarios (Inputs & Outputs)** | Inputs: `examples/{greenfield,brownfield,ambiguous}.txt`<br>Pre-generated Full Artifact Bundles: `examples/outputs/{greenfield,brownfield,ambiguous}/` |
| **4. Setup & Evaluation Instructions** | Sections 2 to 6 of this `README.md` |
| **5. Testing Approach & Trade-offs** | [`docs/testing_and_validation.md`](docs/testing_and_validation.md) + `tests/` + `generated/url_shortener/tests/` (21 automated tests) |

---

## 2. Setup Instructions (macOS / Linux)

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -e '.[dev]'
cp .env.example .env
```

- **Live LLM Mode**: Add `GOOGLE_API_KEY` (Gemini primary) and `GROQ_API_KEY` or `XAI_API_KEY` (independent reviewer) to `.env`.
- **Deterministic Offline / Replay Mode (Zero API Keys Required)**: Pass `--offline` on the CLI or set `MOCK_LLM=true` in `.env` to run the full multi-step LangGraph workflow deterministically without external API calls.

---

## 3. Running the Mandatory URL Shortener Use Case

### A. Run the Agentic Workflow on the Mandatory Requirement
```bash
# Live LLM execution (or add --offline for deterministic replay mode):
agentic-engineer "Build a scalable URL shortener service with APIs, persistence, and analytics."
```
Or from the scenario file:
```bash
agentic-engineer --file examples/greenfield.txt --offline
```
This executes the 10-node LangGraph workflow (`inspect_codebase -> normalize -> human_gate -> plan -> [architecture || api_design || risk_analysis] -> implement -> validate -> review -> summarize`) and writes 12 structured artifacts to `./artifacts/`:
- `requirement.json` — Normalized problem, SLOs, assumptions, and ambiguity analysis
- `codebase-analysis.json` — AST module, endpoint, data model, and bottleneck analysis
- `human-approval.json` — Controlled autonomy governance and assumption binding record
- `task-plan.json` — Kahn's topological DAG and parallel execution waves (`Wave 1: [T1, T2] -> Wave 2: [T3, T4] -> Wave 3: [T5] -> Wave 4: [T6]`)
- `architecture.md` — System components, Mermaid data flow diagram, and trade-offs
- `openapi.yaml` & `api-contract.md` — Full OpenAPI 3.1 REST specification
- `risk-assessment.md` — Risk matrix (severity, likelihood, impact, mitigation) & validation strategy
- `implementation-plan.md` — Module-level implementation specification & AST-verified code
- `validation-report.json` — Schema, DAG, OpenAPI, AST syntax, and sandboxed `pytest` verification report
- `review-report.md` — Independent cross-model reviewer verdict (`VERDICT: PASS`)
- `engineering-summary.md` — Consolidated executive engineering summary

### B. Run & Interact with the Generated URL Shortener Service
```bash
PYTHONPATH=generated/url_shortener uvicorn app.main:app --reload --port 8000
```
Open `http://127.0.0.1:8000/docs` for interactive Swagger UI, or test via `curl`:
```bash
# 1. Create a short URL (with optional custom_alias and expires_in_seconds)
curl -X POST http://127.0.0.1:8000/api/v1/urls \
  -H 'Content-Type: application/json' \
  -d '{"url":"https://docs.example.com/platform/overview","custom_alias":"example-docs","expires_in_seconds":3600}'

# 2. Follow or inspect the low-latency 307 redirect (note X-Cache: HIT | MISS header)
curl -i http://127.0.0.1:8000/r/example-docs

# 3. Query aggregated click analytics, unique visitors, User-Agent breakdown, and cache hit rate
curl http://127.0.0.1:8000/api/v1/urls/example-docs/analytics

# 4. Delete short URL and immediately evict from Cache-Aside
curl -i -X DELETE http://127.0.0.1:8000/api/v1/urls/example-docs
```

---

## 4. Running All Three Example Scenarios (Greenfield, Brownfield, Ambiguous)

Regenerate all three scenario bundles under `examples/outputs/{greenfield,brownfield,ambiguous}/` with one command:
```bash
agentic-engineer --run-all-examples --offline
```
Or run each scenario individually:
1. **Greenfield (`examples/greenfield.txt`)**:
   ```bash
   agentic-engineer --file examples/greenfield.txt --output-dir examples/outputs/greenfield
   ```
2. **Brownfield with AST Repository Inspection (`examples/brownfield.txt`)**:
   ```bash
   agentic-engineer --file examples/brownfield.txt \
     --repository generated/url_shortener \
     --output-dir examples/outputs/brownfield
   ```
3. **Ambiguous Requirement with Controlled Autonomy Pause & Human Approval (`examples/ambiguous.txt`)**:
   ```bash
   # Pause at Controlled Autonomy gate to inspect clarification questions and proposed assumptions:
   agentic-engineer --file examples/ambiguous.txt --pause-on-ambiguity

   # Approve and resume full execution with human reviewer notes:
   agentic-engineer --file examples/ambiguous.txt --approve \
     --notes "Approved baseline assumptions: 5,000 peak QPS, p99 < 15ms, 90-day retention." \
     --output-dir examples/outputs/ambiguous
   ```

---

## 5. Running the Automated Test Suite

From the repository root:
```bash
pytest -v
```
This runs **21 automated unit, integration, and end-to-end tests** across both the agentic orchestrator (`tests/`) and the URL shortener service (`generated/url_shortener/tests/`).

---

## 6. Core Requirements & Evaluation Checklist
- [x] **Requirement Understanding**: Normalizes intent, SLOs, assumptions, and clarifying questions into `RequirementSpec`.
- [x] **Task Decomposition**: Produces a validated DAG with Kahn's cycle detection and parallel topological execution waves.
- [x] **Brownfield Codebase Reasoning**: AST-based repository analyzer (`codebase_analyzer.py`) extracts routes, ORM/Pydantic models, data flows, hot paths, and impacted modules.
- [x] **Multi-Step Workflow Orchestration**: LangGraph parallel fan-out (`architecture`, `api_design`, `risk_analysis`), fan-in synthesis (`implement`), and bounded reviewer self-healing loop (`review -> revise -> validate`).
- [x] **Engineering Output Generation**: Generates production code (`generated/url_shortener/`), OpenAPI 3.1 specs (`openapi.yaml`), unit/integration tests, and 12 structured engineering artifacts.
- [x] **Validation & Risk Control**: Enforces Pydantic schemas, DAG acyclicity, OpenAPI structure, Python AST syntax checks, sandboxed `pytest` execution, path confinement, and secret redaction.
- [x] **Controlled Autonomy**: Supports pause-on-ambiguity (`PAUSED_FOR_APPROVAL`), assumption-bound execution (`APPROVED_WITH_DOCUMENTED_ASSUMPTIONS`), and explicit human sign-off (`--approve` and `POST /runs/{id}/approve`).
- [x] **Final Output Summary**: Compiles `engineering-summary.md` with implementation rationale, artifact manifest, risk matrix, validation results, and assumptions.
