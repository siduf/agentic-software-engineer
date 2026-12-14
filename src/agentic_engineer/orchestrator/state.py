"""Typed state definition for the LangGraph multi-agent software engineering workflow."""
from __future__ import annotations

import operator
from typing import Annotated, Any, TypedDict


def _merge_unique_list(left: list[str] | None, right: list[str] | None) -> list[str]:
    combined = list(left or [])
    for item in right or []:
        if item not in combined:
            combined.append(item)
    return combined


class AgentState(TypedDict, total=False):
    requirement: str
    repository_path: str | None
    output_dir: str | None
    pause_on_ambiguity: bool
    human_approved: bool
    human_notes: str

    codebase_analysis: dict[str, Any]
    requirement_spec: dict[str, Any]
    human_approval: dict[str, Any]
    task_plan: dict[str, Any]

    architecture: str
    api_contract: str
    risk_assessment: str
    implementation: str
    review: str
    engineering_summary: str

    validation: dict[str, Any]
    artifacts: Annotated[list[str], _merge_unique_list]
    execution_trace: Annotated[list[dict[str, Any]], operator.add]
    errors: Annotated[list[str], operator.add]
    retry_count: int
    approval_required: bool
