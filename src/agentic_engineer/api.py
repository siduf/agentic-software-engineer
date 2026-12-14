"""FastAPI control plane with Controlled Autonomy pause/resume approval endpoints."""
from __future__ import annotations

import uuid
from typing import Any

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from .cli import run

app = FastAPI(
    title="Agentic Software Engineering System Control Plane",
    version="1.0.0",
    description="Orchestrates multi-agent requirement analysis, brownfield AST reasoning, parallel design, validation, and human-in-the-loop approval.",
)

RUN_STORE: dict[str, dict[str, Any]] = {}


class RunRequest(BaseModel):
    requirement: str = Field(min_length=10, max_length=12000)
    repository_path: str | None = None
    output_dir: str | None = None
    pause_on_ambiguity: bool = False
    human_approved: bool = False
    human_notes: str = ""


class ApproveRequest(BaseModel):
    notes: str = "Approved by human engineer after reviewing assumptions and clarification questions."


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/runs")
def create_run(request: RunRequest) -> dict[str, Any]:
    run_id = uuid.uuid4().hex[:12]
    try:
        result = run(
            requirement=request.requirement,
            repository_path=request.repository_path,
            output_dir=request.output_dir,
            pause_on_ambiguity=request.pause_on_ambiguity,
            human_approved=request.human_approved,
            human_notes=request.human_notes,
        )
        payload = {"run_id": run_id, "request": request.model_dump(), **result}
        RUN_STORE[run_id] = payload
        return payload
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.get("/runs/{run_id}")
def get_run(run_id: str) -> dict[str, Any]:
    if run_id not in RUN_STORE:
        raise HTTPException(status_code=404, detail=f"Run '{run_id}' not found")
    return RUN_STORE[run_id]


@app.post("/runs/{run_id}/approve")
def approve_and_resume_run(run_id: str, approval: ApproveRequest) -> dict[str, Any]:
    if run_id not in RUN_STORE:
        raise HTTPException(status_code=404, detail=f"Run '{run_id}' not found")
    stored = RUN_STORE[run_id]
    orig_req = stored["request"]
    result = run(
        requirement=orig_req["requirement"],
        repository_path=orig_req.get("repository_path"),
        output_dir=orig_req.get("output_dir"),
        pause_on_ambiguity=False,
        human_approved=True,
        human_notes=approval.notes,
    )
    updated = {"run_id": run_id, "request": orig_req, **result}
    RUN_STORE[run_id] = updated
    return updated
