# Execution Model & Control Flow (Deliverable 2)

## 1. Multi-Step LangGraph Topology

```mermaid
graph TD
    START([Requirement + Optional Repo Path]) --> A[1. inspect_codebase: AST & Architecture Analysis]
    A --> B[2. normalize: RequirementSpec & Ambiguity Detection]
    B --> C{3. human_gate: Controlled Autonomy}
    C -->|PAUSED_FOR_APPROVAL| P([Halted for Human Approval via CLI/API])
    C -->|Approved / Bounded Assumptions| D[4. plan: Task Decomposition & Kahn's DAG Sort]
    D --> E1[5a. architecture: System Topology & Trade-offs]
    D --> E2[5b. api_design: OpenAPI 3.1 Specification]
    D --> E3[5c. risk_analysis: Risk Matrix & Guardrails]
    E1 --> F[6. implement: Fan-In Synthesis & Code Spec]
    E2 --> F
    E3 --> F
    F --> G[7. validate: Schema, DAG, AST & Sandboxed Pytest]
    G --> H[8. review: Independent Cross-Model Audit]
    H -->|VERDICT: REVISE & retry < MAX_RETRIES| I[9. revise: Self-Healing Revision]
    I --> G
    H -->|VERDICT: PASS or budget exhausted| J[10. summarize: Final Engineering Package]
    J --> END([12 Reviewable Engineering Artifacts])
```

## 2. Task Sequencing & Parallel Execution Waves
During the `plan` stage, the planner decomposes the requirement into structured tasks (`T1`..`T6`). `validate_and_toposort_tasks()` in `src/agentic_engineer/tools/validator.py` verifies:
1. All task IDs are unique and non-empty.
2. All `depends_on` references resolve to existing task IDs (no dangling or self-dependencies).
3. **Kahn's Algorithm** confirms the graph is a Directed Acyclic Graph (DAG) and groups tasks into parallel topological waves:
   - **Wave 1 (`[T1, T2]`)**: OpenAPI 3.1 contract design (`T1`) and Relational DB schema design (`T2`) execute concurrently.
   - **Wave 2 (`[T3, T4]`)**: Cache-Aside layer (`T3`, depends on `T1`) and Async Analytics Buffer (`T4`, depends on `T2`) execute concurrently.
   - **Wave 3 (`[T5]`)**: FastAPI route integration (`T5`, depends on `T1..T4`).
   - **Wave 4 (`[T6]`)**: Automated unit, integration, and edge-case verification (`T6`, depends on `T5`).

## 3. Error Handling & Self-Healing Recovery
- **Structured Output Recovery**: Both `normalize` and `plan` use a 3-attempt self-correcting loop that feeds Pydantic/DAG validation errors back to the model, with deterministic fallback if a live provider fails.
- **Reviewer Revision Loop**: If the independent reviewer returns `VERDICT: REVISE`, the conditional edge routes execution to `revise -> validate -> review` (bounded by `MAX_REVIEW_RETRIES`).
- **Infrastructure Resilience**: In `generated/url_shortener/app/cache.py`, if `REDIS_URL` is unconfigured or unreachable, `URLCache` seamlessly degrades to a thread-safe in-memory LRU cache (`InMemoryLRUCache`) without failing requests.
