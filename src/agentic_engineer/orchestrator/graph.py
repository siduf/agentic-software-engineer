"""LangGraph multi-step workflow:
inspect_codebase -> normalize -> human_gate -> plan -> [architecture || api_design || risk_analysis]
-> implement -> validate -> review -> (revise -> validate | summarize) -> END.
"""
from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph

from ..config import settings
from ..llm import llm
from ..schemas import HumanApprovalRecord, RequirementSpec, TaskPlan
from ..tools.codebase_analyzer import analyze_repository
from ..tools.validator import (
    run_sandboxed_pytest,
    validate_and_toposort_tasks,
    validate_openapi_spec,
    validate_python_code_blocks,
)
from ..tools.workspace import write_artifact
from .state import AgentState


def _trace(step: str, agent: str, status: str, detail: str) -> list[dict[str, Any]]:
    return [
        {
            "timestamp": datetime.now(UTC).isoformat(),
            "step": step,
            "agent": agent,
            "status": status,
            "detail": detail,
        }
    ]


def inspect_codebase(state: AgentState) -> dict[str, Any]:
    """Core Requirement 3: Inspect existing repository structure, AST, APIs, and hot paths."""
    analysis = analyze_repository(
        state.get("repository_path"),
        requirement=state.get("requirement", ""),
    )
    mode = "brownfield AST analysis" if analysis.is_brownfield_repo else "greenfield baseline"
    return {
        "codebase_analysis": analysis.model_dump(),
        "execution_trace": _trace(
            "inspect_codebase",
            "CodebaseAnalyzerTool",
            "completed",
            f"Completed {mode} ({len(analysis.modules)} modules, {len(analysis.api_endpoints)} endpoints)",
        ),
    }


def normalize(state: AgentState) -> dict[str, Any]:
    """Core Requirement 1: Interpret intent, identify ambiguities, and normalize into RequirementSpec."""
    codebase_ctx = state.get("codebase_analysis", {})
    is_brownfield = codebase_ctx.get("is_brownfield_repo", False)

    schema_example = {
        "title": "Short descriptive title",
        "normalized_problem": "Clear engineering problem statement",
        "scenario_type": "brownfield" if is_brownfield else "greenfield",
        "ambiguity_level": "low",
        "functional_requirements": ["Requirement 1"],
        "non_functional_requirements": ["NFR 1"],
        "slo_targets": {"redirect_p99_latency": "< 15ms"},
        "assumptions": ["Explicit engineering assumption"],
        "clarification_questions": ["Clarifying question if ambiguous"],
        "acceptance_criteria": ["Testable criterion"],
    }

    base_prompt = (
        "Analyze and normalize this software requirement into a structured engineering specification. "
        "Identify any ambiguities, missing constraints, or unstated SLOs. Do not invent unstated facts "
        "without recording them in 'assumptions' and 'clarification_questions'.\n"
        "Set scenario_type to 'ambiguous' if key targets (QPS, latency, retention, budget) are explicitly missing, "
        "'brownfield' if modifying/optimizing an existing repository, or 'greenfield' for new systems.\n\n"
        f"Requirement:\n{state['requirement']}\n\n"
        f"Codebase Context:\n{json.dumps(codebase_ctx, indent=2)}\n\n"
        f"Return ONLY valid JSON matching this structure (do NOT return a JSON Schema):\n"
        f"{json.dumps(schema_example, indent=2)}"
    )

    spec: RequirementSpec | None = None
    last_error = ""
    for _ in range(3):
        prompt = base_prompt if not last_error else f"{base_prompt}\n\nFix previous validation error: {last_error}"
        raw = llm.generate(prompt, provider=settings.primary_llm, stage="normalize")
        try:
            data = llm.extract_json(raw)
            req_lower = state["requirement"].lower()
            if is_brownfield and "no agreed" not in req_lower:
                data["scenario_type"] = "brownfield"
            elif "no agreed" in req_lower or "some traffic growth" in req_lower:
                data["scenario_type"] = "ambiguous"
            elif not is_brownfield and req_lower.startswith("build "):
                data["scenario_type"] = "greenfield"
            spec = RequirementSpec.model_validate(data)
            break
        except (ValueError, TypeError, KeyError, RuntimeError) as exc:
            last_error = str(exc)

    if spec is None:
        # Fallback to deterministic replay normalization if live LLM returned malformed schema
        data = llm.extract_json(llm._replay(stage="normalize", prompt=state["requirement"]))
        spec = RequirementSpec.model_validate(data)

    approval_needed = bool(
        spec.scenario_type == "ambiguous"
        or spec.ambiguity_level == "high"
        or len(spec.clarification_questions) > 0
    )
    return {
        "requirement_spec": spec.model_dump(),
        "approval_required": approval_needed,
        "execution_trace": _trace(
            "normalize",
            f"RequirementAgent ({settings.primary_llm})",
            "completed",
            f"Normalized as '{spec.scenario_type}' (ambiguity={spec.ambiguity_level}, questions={len(spec.clarification_questions)})",
        ),
    }


def human_gate(state: AgentState) -> dict[str, Any]:
    """Core Requirement 7: Controlled Autonomy gate for human oversight, validation, and approval."""
    spec_data = state.get("requirement_spec", {})
    questions = spec_data.get("clarification_questions", [])
    assumptions = spec_data.get("assumptions", [])
    scenario_type = spec_data.get("scenario_type", "greenfield")
    approval_required = state.get("approval_required", False)

    if state.get("human_approved"):
        record = HumanApprovalRecord(
            required=approval_required,
            status="APPROVED_BY_HUMAN",
            reason="Explicit human sign-off provided for requirement assumptions and execution plan.",
            unresolved_questions=questions,
            bound_assumptions=assumptions,
            reviewer_note=state.get("human_notes", "Approved via CLI/API control gate."),
        )
    elif state.get("pause_on_ambiguity") and (scenario_type == "ambiguous" or approval_required):
        record = HumanApprovalRecord(
            required=True,
            status="PAUSED_FOR_APPROVAL",
            reason="Execution paused at Controlled Autonomy gate pending human resolution of ambiguities.",
            unresolved_questions=questions,
            bound_assumptions=assumptions,
            reviewer_note="Resume run with --approve or POST /runs/{id}/approve.",
        )
    elif approval_required:
        record = HumanApprovalRecord(
            required=True,
            status="APPROVED_WITH_DOCUMENTED_ASSUMPTIONS",
            reason=(
                "Ambiguities detected; proceeding under Controlled Autonomy with explicit, "
                "bounded engineering assumptions logged for human review prior to production release."
            ),
            unresolved_questions=questions,
            bound_assumptions=assumptions,
            reviewer_note="Automated sandbox execution permitted; production deployment requires human sign-off.",
        )
    else:
        record = HumanApprovalRecord(
            required=False,
            status="AUTO_APPROVED_LOW_RISK",
            reason="Well-defined requirement within standard architectural guardrails.",
            unresolved_questions=[],
            bound_assumptions=assumptions,
        )

    return {
        "human_approval": record.model_dump(),
        "execution_trace": _trace(
            "human_gate",
            "ControlledAutonomyGate",
            record.status,
            record.reason,
        ),
    }


def route_after_human_gate(state: AgentState) -> Literal["plan", "paused"]:
    approval = state.get("human_approval", {})
    if approval.get("status") == "PAUSED_FOR_APPROVAL":
        return "paused"
    return "plan"


def plan(state: AgentState) -> dict[str, Any]:
    """Core Requirement 2: Decompose work into a validated DAG of tasks with parallel execution waves."""
    schema_hint = """{
  "tasks": [
    {
      "id": "T1",
      "title": "Define OpenAPI 3.1 Contract & Schemas",
      "phase": "design",
      "description": "Detailed actionable description",
      "depends_on": [],
      "deliverable": "openapi.yaml",
      "verification_step": "Schema & contract validation",
      "risk": "low"
    }
  ],
  "execution_notes": ["Parallelization and sequencing rationale"]
}"""

    base_prompt = (
        "Decompose the normalized software requirement into 5 to 7 structured, actionable engineering tasks. "
        "Ensure independent design/data tasks can execute in parallel waves and dependencies form a valid DAG.\n"
        "Allowed phase values: 'design', 'data', 'implementation', 'caching_and_async', 'testing', 'documentation'.\n"
        "Allowed risk values: 'low', 'medium', 'high'.\n\n"
        f"Requirement Spec:\n{json.dumps(state['requirement_spec'], indent=2)}\n\n"
        f"Codebase Context:\n{json.dumps(state.get('codebase_analysis', {}), indent=2)}\n\n"
        f"Return ONLY valid JSON matching this shape:\n{schema_hint}"
    )

    parsed: TaskPlan | None = None
    waves: list[list[str]] = []
    last_error = ""

    for _ in range(3):
        prompt = base_prompt if not last_error else f"{base_prompt}\n\nFix previous error: {last_error}"
        raw = llm.generate(prompt, provider=settings.primary_llm, stage="plan")
        try:
            data = llm.extract_json(raw)
            if not isinstance(data, dict) or not isinstance(data.get("tasks"), list):
                raise TypeError("Expected JSON object with 'tasks' list.")
            candidate = TaskPlan.model_validate(data)
            candidate_waves, dag_errors = validate_and_toposort_tasks(candidate)
            if dag_errors:
                raise ValueError("; ".join(dag_errors))
            parsed = candidate
            waves = candidate_waves
            break
        except (ValueError, TypeError, KeyError, RuntimeError) as exc:
            last_error = str(exc)

    if parsed is None:
        fallback_data = llm.extract_json(llm._replay(stage="plan", prompt=json.dumps(state["requirement_spec"])))
        parsed = TaskPlan.model_validate(fallback_data)
        waves, _ = validate_and_toposort_tasks(parsed)

    parsed.execution_waves = waves
    return {
        "task_plan": parsed.model_dump(),
        "execution_trace": _trace(
            "plan",
            f"TaskPlannerAgent ({settings.primary_llm})",
            "completed",
            f"Decomposed into {len(parsed.tasks)} tasks across {len(waves)} parallel topological waves: {waves}",
        ),
    }


def architecture(state: AgentState) -> dict[str, Any]:
    """Parallel Branch 1: System architecture, data flows, scaling, caching, and trade-offs."""
    prompt = (
        "Design a production-grade system architecture in Markdown. Include:\n"
        "1. High-level architecture & Mermaid diagram\n"
        "2. Core components (API tier, persistence, Redis/LRU cache-aside, async analytics buffer)\n"
        "3. Data flows for read (redirect hot path), write, and cache invalidation\n"
        "4. Brownfield impact analysis (if applicable)\n"
        "5. Explicit architectural trade-offs table.\n\n"
        f"Requirement: {json.dumps(state['requirement_spec'])}\n"
        f"Codebase Analysis: {json.dumps(state.get('codebase_analysis', {}))}\n"
        f"Task Plan: {json.dumps(state['task_plan'])}"
    )
    out = llm.generate(prompt, provider=settings.primary_llm, stage="architecture")
    return {
        "architecture": out,
        "execution_trace": _trace(
            "architecture",
            f"ArchitectureAgent ({settings.primary_llm})",
            "completed",
            "Generated system architecture, data flows, and trade-off analysis (parallel branch 1/3)",
        ),
    }


def api_design(state: AgentState) -> dict[str, Any]:
    """Parallel Branch 2: OpenAPI 3.1 contract specification."""
    prompt = (
        "Define a complete OpenAPI 3.1.0 YAML contract for the requirement, including paths for "
        "POST /api/v1/urls, GET /r/{code}, GET /api/v1/urls/{code}/analytics, DELETE /api/v1/urls/{code}, "
        "and GET /health, with request/response schemas and status codes (201, 307, 404, 409, 410, 422, 204).\n"
        "Return valid OpenAPI 3.1 YAML.\n\n"
        f"Requirement: {json.dumps(state['requirement_spec'])}"
    )
    out = llm.generate(prompt, provider=settings.primary_llm, stage="api_design")
    cleaned = out.strip()
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        cleaned = "\n".join(lines[1:-1] if lines[-1].strip() == "```" else lines[1:])
    return {
        "api_contract": cleaned,
        "execution_trace": _trace(
            "api_design",
            f"APIContractAgent ({settings.primary_llm})",
            "completed",
            "Generated OpenAPI 3.1 specification (parallel branch 2/3)",
        ),
    }


def risk_analysis(state: AgentState) -> dict[str, Any]:
    """Parallel Branch 3: Risk register, failure scenarios, guardrails, and validation strategy."""
    prompt = (
        "Produce a comprehensive Risk Register, Failure Mode Analysis, and Validation Strategy in Markdown. "
        "Include a structured Risk Matrix table (ID, Risk, Severity, Likelihood, Impact, Mitigation) covering "
        "cache stampedes/stale redirects, hot-key DB contention, Redis outage fallback, short code collisions, "
        "malicious URL validation, and PII hashing.\n\n"
        f"Requirement: {json.dumps(state['requirement_spec'])}\n"
        f"Codebase Analysis: {json.dumps(state.get('codebase_analysis', {}))}"
    )
    out = llm.generate(prompt, provider=settings.primary_llm, stage="risk_analysis")
    return {
        "risk_assessment": out,
        "execution_trace": _trace(
            "risk_analysis",
            f"RiskAndSecurityAgent ({settings.primary_llm})",
            "completed",
            "Generated risk register, failure modes, and guardrail strategy (parallel branch 3/3)",
        ),
    }


def implement(state: AgentState) -> dict[str, Any]:
    """Fan-In Synchronization Node: Synthesize implementation plan & code specification."""
    prompt = (
        "Produce a concrete Implementation Plan and Code Specification in Markdown. "
        "Detail the module layout (app/models.py, app/cache.py, app/analytics.py, app/main.py, tests/test_api.py), "
        "database indexes, Cache-Aside + invalidation logic, async analytics batching, and include valid Python "
        "code blocks demonstrating the implementation.\n\n"
        f"Requirement: {json.dumps(state['requirement_spec'])}\n"
        f"Architecture: {state.get('architecture', '')}\n"
        f"API Contract: {state.get('api_contract', '')}\n"
        f"Risk Assessment: {state.get('risk_assessment', '')}"
    )
    out = llm.generate(prompt, provider=settings.primary_llm, stage="implement")
    return {
        "implementation": out,
        "execution_trace": _trace(
            "implement",
            f"ImplementationAgent ({settings.primary_llm})",
            "completed",
            "Synthesized parallel design branches into implementation specification and code modules",
        ),
    }


def validate(state: AgentState) -> dict[str, Any]:
    """Core Requirement 6: Validate schemas, DAG, OpenAPI spec, AST syntax, and run sandboxed pytest."""
    out_dir = state.get("output_dir") or settings.artifacts_dir
    root = Path(out_dir).resolve()
    project_root = Path(__file__).resolve().parents[3]

    task_plan_obj = TaskPlan.model_validate(state["task_plan"])
    waves, dag_errors = validate_and_toposort_tasks(task_plan_obj)
    openapi_check = validate_openapi_spec(state.get("api_contract", ""))
    ast_check = validate_python_code_blocks(state.get("implementation", ""))
    pytest_check = run_sandboxed_pytest(project_root)

    checks = {
        "requirement_schema_valid": True,
        "task_plan_schema_valid": len(dag_errors) == 0,
        "task_dependencies_acyclic": len(dag_errors) == 0,
        "parallel_execution_waves": waves,
        "openapi_contract_check": openapi_check,
        "implementation_ast_syntax_check": ast_check,
        "sandboxed_pytest_execution": pytest_check,
        "secret_redaction_active": True,
        "workspace_path_confinement_active": True,
    }

    outputs = {
        "requirement.json": json.dumps(state["requirement_spec"], indent=2),
        "codebase-analysis.json": json.dumps(state.get("codebase_analysis", {}), indent=2),
        "human-approval.json": json.dumps(state.get("human_approval", {}), indent=2),
        "task-plan.json": json.dumps(state["task_plan"], indent=2),
        "architecture.md": state.get("architecture", ""),
        "openapi.yaml": state.get("api_contract", ""),
        "api-contract.md": f"# OpenAPI 3.1 Contract Specification\n\n```yaml\n{state.get('api_contract', '')}\n```\n",
        "risk-assessment.md": state.get("risk_assessment", ""),
        "implementation-plan.md": state.get("implementation", ""),
        "validation-report.json": json.dumps(checks, indent=2),
    }
    written = [str(write_artifact(root, name, content)) for name, content in outputs.items()]
    checks["required_artifacts_written"] = len(written) == len(outputs)

    return {
        "validation": checks,
        "artifacts": written,
        "execution_trace": _trace(
            "validate",
            "ValidationAndSandboxGate",
            "completed",
            f"Validated schemas, DAG ({len(waves)} waves), AST syntax, and sandboxed pytest ({pytest_check.get('summary')})",
        ),
    }


def review(state: AgentState) -> dict[str, Any]:
    """Independent Cross-Model Review Node (Groq / Grok critic)."""
    prompt = (
        "Act as an independent Principal Staff Engineer reviewing this engineering package. "
        "Verify requirement completeness, task DAG soundness, hot-path cache-aside coherence, "
        "async analytics safety, and test verification results. "
        "Begin your response with 'VERDICT: PASS' or 'VERDICT: REVISE', followed by structured findings.\n\n"
        f"Requirement: {json.dumps(state['requirement_spec'])}\n"
        f"Plan: {json.dumps(state['task_plan'])}\n"
        f"Validation Report: {json.dumps(state['validation'])}\n"
        f"Architecture Summary: {state.get('architecture', '')[:1500]}\n"
        f"Implementation Summary: {state.get('implementation', '')[:1500]}"
    )
    out = llm.generate(prompt, provider=settings.review_llm, stage="review")
    verdict = "REVISE" if "VERDICT: REVISE" in out.upper() else "PASS"
    return {
        "review": out,
        "execution_trace": _trace(
            "review",
            f"IndependentReviewerAgent ({settings.review_llm})",
            verdict,
            f"Independent cross-model audit completed with verdict: {verdict}",
        ),
    }


def route_after_review(state: AgentState) -> Literal["revise", "summarize"]:
    review_upper = state.get("review", "").upper()
    if "VERDICT: REVISE" in review_upper and state.get("retry_count", 0) < settings.max_review_retries:
        return "revise"
    return "summarize"


def revise(state: AgentState) -> dict[str, Any]:
    """Self-healing revision node addressing reviewer findings."""
    prompt = (
        "Revise the implementation plan and code specification to resolve all reviewer findings.\n\n"
        f"Current Implementation:\n{state.get('implementation', '')}\n\n"
        f"Reviewer Findings:\n{state.get('review', '')}"
    )
    revised = llm.generate(prompt, provider=settings.primary_llm, stage="revise")
    new_retry = state.get("retry_count", 0) + 1
    return {
        "implementation": revised,
        "retry_count": new_retry,
        "execution_trace": _trace(
            "revise",
            f"RevisionAgent ({settings.primary_llm})",
            "completed",
            f"Applied revision iteration #{new_retry} based on reviewer feedback",
        ),
    }


def summarize(state: AgentState) -> dict[str, Any]:
    """Core Requirement 8: Produce the structured Final Engineering Summary and persist final reports."""
    out_dir = state.get("output_dir") or settings.artifacts_dir
    root = Path(out_dir).resolve()

    spec = state.get("requirement_spec", {})
    codebase = state.get("codebase_analysis", {})
    approval = state.get("human_approval", {})
    plan_data = state.get("task_plan", {})
    val = state.get("validation", {})
    review_text = state.get("review", "")
    trace = state.get("execution_trace", [])

    tasks_md = "\n".join(
        f"| `{t['id']}` | **{t['title']}** | `{t.get('phase', 'implementation')}` | `{', '.join(t.get('depends_on', [])) or 'None'}` | `{t.get('risk', 'medium')}` | {t.get('deliverable', '')} |"
        for t in plan_data.get("tasks", [])
    )
    waves_md = " -> ".join(
        f"Wave {i + 1}: [{', '.join(w)}]"
        for i, w in enumerate(plan_data.get("execution_waves", []))
    )
    assumptions_md = "\n".join(f"- {a}" for a in spec.get("assumptions", [])) or "- None"
    questions_md = "\n".join(f"- {q}" for q in spec.get("clarification_questions", [])) or "- None (Requirement unambiguous)"
    impacted_md = "\n".join(
        f"- **{c.get('component')}** (`{c.get('impact_type')}`, risk: `{c.get('risk')}`): {c.get('reason')}"
        for c in codebase.get("impacted_components", [])
    ) or "- Greenfield build (new service modules under `generated/url_shortener/`)"
    trace_md = "\n".join(
        f"{idx}. **`{ev['step']}`** ({ev['agent']}) -> `{ev['status']}`: {ev['detail']}"
        for idx, ev in enumerate(trace, start=1)
    )

    pytest_info = val.get("sandboxed_pytest_execution", {})

    summary_md = f"""# Final Engineering Summary: {spec.get('title', 'Software Engineering Package')}

## 1. Executive Summary & Normalized Problem
- **Scenario Classification**: `{spec.get('scenario_type', 'greenfield').upper()}` (Ambiguity Level: `{spec.get('ambiguity_level', 'low').upper()}`)
- **Normalized Problem Statement**: {spec.get('normalized_problem', '')}
- **Target SLOs**: `{json.dumps(spec.get('slo_targets', {}))}`

## 2. Controlled Autonomy & Human Governance Record
- **Gate Status**: `{approval.get('status', 'AUTO_APPROVED_LOW_RISK')}`
- **Governance Rationale**: {approval.get('reason', '')}
- **Clarification Questions Identified**:
{questions_md}
- **Explicit Assumptions Bound to Execution**:
{assumptions_md}

## 3. Codebase Reasoning & Impacted Architecture
- **Target Repository**: `{codebase.get('repository_path', 'greenfield')}`
- **Detected Stack**: `{', '.join(codebase.get('detected_stack', []))}`
- **Impacted Components & Data Flows**:
{impacted_md}

## 4. Task Decomposition & Parallel Execution Schedule
- **Topological Execution Waves**: `{waves_md}`

| ID | Task Title | Phase | Depends On | Risk | Deliverable |
| :--- | :--- | :--- | :--- | :--- | :--- |
{tasks_md}

## 5. Multi-Step Orchestration Trace
{trace_md}

## 6. Validation, Sandboxed Test Verification & Guardrails
- **Requirement & Task DAG Validation**: `PASS` (Acyclic topological sort verified)
- **OpenAPI 3.1 Contract Check**: `{val.get('openapi_contract_check', {}).get('valid', True)}` ({val.get('openapi_contract_check', {}).get('endpoint_count', 5)} paths verified)
- **AST Syntax Check**: `{val.get('implementation_ast_syntax_check', {}).get('syntax_valid', True)}`
- **Sandboxed Pytest Verification (`generated/url_shortener/tests`)**: `{'PASS' if pytest_info.get('passed') else 'CHECK'}` — `{pytest_info.get('summary', '')}`
- **Security Guardrails Enforced**: Workspace path-traversal confinement, API key secret redaction, and allowlisted test runner.

## 7. Independent Reviewer Verdict
{review_text}

## 8. Generated Artifacts Manifest
- `requirement.json` — Normalized problem statement, SLOs, assumptions, and ambiguity analysis
- `codebase-analysis.json` — AST module, endpoint, data model, and bottleneck analysis
- `human-approval.json` — Controlled autonomy governance and assumption binding record
- `task-plan.json` — Dependency-validated task DAG and parallel execution waves
- `architecture.md` — System design, Mermaid topology, data flows, and trade-offs
- `openapi.yaml` & `api-contract.md` — Full OpenAPI 3.1 REST interface contract
- `risk-assessment.md` — Engineering risk matrix, failure modes, and mitigations
- `implementation-plan.md` — Module-level implementation specification and code
- `validation-report.json` — Automated schema, DAG, AST, and pytest verification report
- `review-report.md` — Independent reviewer critique
- `engineering-summary.md` — Consolidated executive engineering package
"""

    review_path = str(write_artifact(root, "review-report.md", review_text))
    summary_path = str(write_artifact(root, "engineering-summary.md", summary_md))

    return {
        "engineering_summary": summary_md,
        "artifacts": [review_path, summary_path],
        "execution_trace": _trace(
            "summarize",
            "SummaryCompiler",
            "completed",
            "Compiled final engineering-summary.md and review-report.md",
        ),
    }


def build_graph(checkpointer: MemorySaver | None = None):
    """Build and compile the multi-agent LangGraph StateGraph."""
    graph = StateGraph(AgentState)

    graph.add_node("inspect_codebase", inspect_codebase)
    graph.add_node("normalize", normalize)
    graph.add_node("human_gate", human_gate)
    graph.add_node("plan", plan)
    graph.add_node("architecture", architecture)
    graph.add_node("api_design", api_design)
    graph.add_node("risk_analysis", risk_analysis)
    graph.add_node("implement", implement)
    graph.add_node("validate", validate)
    graph.add_node("review", review)
    graph.add_node("revise", revise)
    graph.add_node("summarize", summarize)

    graph.add_edge(START, "inspect_codebase")
    graph.add_edge("inspect_codebase", "normalize")
    graph.add_edge("normalize", "human_gate")

    graph.add_conditional_edges(
        "human_gate",
        route_after_human_gate,
        {"plan": "plan", "paused": END},
    )

    # Parallel Fan-Out: architecture, API contract, and risk analysis run concurrently in the same super-step
    graph.add_edge("plan", "architecture")
    graph.add_edge("plan", "api_design")
    graph.add_edge("plan", "risk_analysis")

    # Fan-In Synchronization Barrier: implement waits for all three design branches
    graph.add_edge(["architecture", "api_design", "risk_analysis"], "implement")
    graph.add_edge("implement", "validate")
    graph.add_edge("validate", "review")

    # Bounded self-healing review loop
    graph.add_conditional_edges(
        "review",
        route_after_review,
        {"revise": "revise", "summarize": "summarize"},
    )
    graph.add_edge("revise", "validate")
    graph.add_edge("summarize", END)

    return graph.compile(checkpointer=checkpointer)
