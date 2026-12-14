"""Pydantic v2 schemas defining contracts across all agentic workflow nodes."""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class RequirementSpec(BaseModel):
    title: str
    normalized_problem: str
    scenario_type: Literal["greenfield", "brownfield", "ambiguous"]
    ambiguity_level: Literal["low", "medium", "high"] = "low"
    functional_requirements: list[str] = Field(default_factory=list)
    non_functional_requirements: list[str] = Field(default_factory=list)
    slo_targets: dict[str, str] = Field(default_factory=dict)
    assumptions: list[str] = Field(default_factory=list)
    clarification_questions: list[str] = Field(default_factory=list)
    acceptance_criteria: list[str] = Field(default_factory=list)


class CodebaseAnalysis(BaseModel):
    repository_path: str
    is_brownfield_repo: bool = False
    detected_stack: list[str] = Field(default_factory=list)
    modules: list[dict[str, Any]] = Field(default_factory=list)
    api_endpoints: list[dict[str, str]] = Field(default_factory=list)
    data_models: list[dict[str, Any]] = Field(default_factory=list)
    data_flows: list[str] = Field(default_factory=list)
    hot_paths_and_bottlenecks: list[str] = Field(default_factory=list)
    impacted_components: list[dict[str, str]] = Field(default_factory=list)


class Task(BaseModel):
    id: str
    title: str
    phase: Literal[
        "design",
        "data",
        "implementation",
        "caching_and_async",
        "testing",
        "documentation",
    ] = "implementation"
    description: str
    depends_on: list[str] = Field(default_factory=list)
    deliverable: str
    verification_step: str = "Automated unit and integration test verification"
    risk: Literal["low", "medium", "high"] = "medium"


class TaskPlan(BaseModel):
    tasks: list[Task]
    execution_waves: list[list[str]] = Field(default_factory=list)
    execution_notes: list[str] = Field(default_factory=list)


class HumanApprovalRecord(BaseModel):
    required: bool = False
    status: Literal[
        "AUTO_APPROVED_LOW_RISK",
        "APPROVED_WITH_DOCUMENTED_ASSUMPTIONS",
        "APPROVED_BY_HUMAN",
        "PAUSED_FOR_APPROVAL",
    ] = "AUTO_APPROVED_LOW_RISK"
    reason: str = ""
    unresolved_questions: list[str] = Field(default_factory=list)
    bound_assumptions: list[str] = Field(default_factory=list)
    reviewer_note: str = ""
