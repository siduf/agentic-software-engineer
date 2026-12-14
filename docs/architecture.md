# Architecture Overview (Deliverable 2)

## 1. System Components
The Agentic Software Engineering System is structured into four decoupled layers:

1. **Control Plane (`src/agentic_engineer/cli.py`, `src/agentic_engineer/api.py`)**
   - Accepts software requirements via CLI or FastAPI REST endpoints (`POST /runs`, `GET /runs/{id}`, `POST /runs/{id}/approve`).
   - Supports Greenfield builds, Brownfield repository optimization (`--repository`), and Ambiguous requirements with Controlled Autonomy pause/resume gates (`--pause-on-ambiguity`, `--approve`).

2. **Stateful Orchestration Engine (`src/agentic_engineer/orchestrator/`)**
   - Built on **LangGraph `StateGraph`** (`graph.py`, `state.py`) with typed state reducers (`AgentState`) and optional `MemorySaver` checkpointing.
   - Coordinates 10 specialized nodes across sequential preparation, parallel design fan-out, fan-in implementation synthesis, programmatic verification, cross-model review, and bounded self-healing revision.

3. **Specialized Agents & Multi-Provider LLM Router (`src/agentic_engineer/llm.py`)**
   - **Requirement Agent (`normalize`)**: Parses intent, detects ambiguities, extracts functional/non-functional requirements, SLOs, assumptions, and clarifying questions into a validated `RequirementSpec`.
   - **Controlled Autonomy Gate (`human_gate`)**: Evaluates ambiguity and risk, producing a `HumanApprovalRecord` (`AUTO_APPROVED_LOW_RISK`, `APPROVED_WITH_DOCUMENTED_ASSUMPTIONS`, `PAUSED_FOR_APPROVAL`, or `APPROVED_BY_HUMAN`).
   - **Task Planner Agent (`plan`)**: Decomposes requirements and brownfield context into a dependency-validated `TaskPlan` with topological execution waves.
   - **Parallel Design Agents (`architecture`, `api_design`, `risk_analysis`)**: Execute concurrently in a single LangGraph super-step to produce system architecture, OpenAPI 3.1 contracts, and a structured risk matrix.
   - **Implementation Agent (`implement`)**: Joins the parallel design branches to synthesize module specifications and production code.
   - **Independent Reviewer Agent (`review`)**: Powered by a distinct model family (Groq `openai/gpt-oss-120b` or xAI Grok) to audit artifacts developed by Gemini and issue a `VERDICT: PASS` or `VERDICT: REVISE`.
   - **Revision Agent (`revise`)**: Resolves reviewer findings in a bounded self-healing loop.
   - **Deterministic Replay Engine (`_replay`)**: Enables zero-key offline evaluation (`--offline` or `MOCK_LLM=true`) with full scenario fidelity.

4. **Deterministic Engineering Tools & Guardrails (`src/agentic_engineer/tools/`)**
   - **Brownfield AST Codebase Analyzer (`codebase_analyzer.py`)**: Uses Python's `ast` module to inspect target repositories, extracting modules, classes, FastAPI route decorators, SQLAlchemy/Pydantic models, data flows, hot paths, and impacted components.
   - **Programmatic Validator & Sandbox Runner (`validator.py`)**: Validates Pydantic schemas, verifies DAG acyclicity via Kahn's algorithm, computes parallel execution waves, validates OpenAPI 3.1 YAML structure, checks Python AST syntax on code blocks, and runs allowlisted `pytest` suites in a timeout-bounded subprocess.
   - **Workspace Confinement & Secret Redaction (`workspace.py`)**: Enforces strict path traversal protection and automatically redacts API keys/tokens before disk writes.

## 2. Key Technical & Design Decisions
| Decision Area | Technical Choice | Engineering Rationale |
| :--- | :--- | :--- |
| **Orchestration Model** | LangGraph `StateGraph` with Parallel Fan-Out & Conditional Cycles | Real SDLC workflows are neither purely linear chains nor unconstrained chat loops; they require parallel design tracks, synchronization barriers, and bounded review-revision cycles. |
| **Provider Separation** | Gemini (Primary) + Groq/Grok (Independent Reviewer) + Replay Mode | Using a separate model family for the `review` node reduces correlated blind spots; deterministic replay ensures reproducible CI testing without API credentials. |
| **Brownfield Reasoning** | Deterministic Python `ast` Inspection before LLM Normalization | Grounds the agents in actual repository endpoints, ORM models, and hot paths rather than hallucinating file structures. |
| **Controlled Autonomy** | Explicit `human_gate` Node with Pause/Resume & Assumption Binding | Prevents silent assumptions on ambiguous requirements while allowing bounded autonomous execution when assumptions are explicitly logged or approved. |
| **Reference Service Architecture** | FastAPI + SQLAlchemy 2.0 + Redis/LRU Cache-Aside + Async `AnalyticsBuffer` | Directly addresses the URL shortener's 100:1 read-to-write ratio by serving `GET /r/{code}` from memory and batching click analytics off the hot path. |
