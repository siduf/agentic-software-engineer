from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from agentic_engineer.api import app as control_plane_app
from agentic_engineer.cli import run
from agentic_engineer.llm import llm


def test_greenfield_e2e_workflow(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("MOCK_LLM", "true")
    result = run(
        requirement="Build a scalable URL shortener service with APIs, persistence, and analytics.",
        output_dir=str(tmp_path),
    )
    assert result["requirement"]["scenario_type"] == "greenfield"
    assert len(result["tasks"]["tasks"]) >= 4
    assert len(result["tasks"]["execution_waves"]) >= 2
    assert result["validation"]["task_dependencies_acyclic"] is True
    assert result["validation"]["sandboxed_pytest_execution"]["passed"] is True
    assert (tmp_path / "engineering-summary.md").exists()
    assert (tmp_path / "openapi.yaml").exists()


def test_brownfield_e2e_workflow(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("MOCK_LLM", "true")
    repo_dir = Path(__file__).resolve().parents[1] / "generated" / "url_shortener"
    result = run(
        requirement="An existing URL shortener has high redirect latency. Inspect the repository, identify the hot path, propose and implement Redis caching with safe cache invalidation.",
        repository_path=str(repo_dir),
        output_dir=str(tmp_path),
    )
    assert result["requirement"]["scenario_type"] == "brownfield"
    assert result["codebase_analysis"]["is_brownfield_repo"] is True
    assert result["codebase_analysis"]["endpoints_discovered"] >= 4
    assert (tmp_path / "codebase-analysis.json").exists()


def test_ambiguous_pause_and_resume_controlled_autonomy(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("MOCK_LLM", "true")
    ambiguous_req = (
        "Make our URL service faster and more scalable. We have some traffic growth "
        "but no agreed latency target, peak QPS, analytics retention, or cloud budget."
    )
    # 1. Pause at Controlled Autonomy gate when pause_on_ambiguity=True
    paused = run(
        requirement=ambiguous_req,
        output_dir=str(tmp_path / "paused"),
        pause_on_ambiguity=True,
    )
    assert paused["human_approval"]["status"] == "PAUSED_FOR_APPROVAL"
    assert len(paused["human_approval"]["unresolved_questions"]) >= 2
    assert paused["tasks"] is None  # Halted prior to task execution

    # 2. Resume with explicit human approval
    approved = run(
        requirement=ambiguous_req,
        output_dir=str(tmp_path / "approved"),
        pause_on_ambiguity=True,
        human_approved=True,
        human_notes="Approved with 5k QPS and 90-day retention.",
    )
    assert approved["human_approval"]["status"] == "APPROVED_BY_HUMAN"
    assert len(approved["tasks"]["tasks"]) >= 4
    assert (tmp_path / "approved" / "engineering-summary.md").exists()


def test_reviewer_revision_self_healing_loop(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("MOCK_LLM", "true")
    orig_generate = llm.generate
    review_calls = {"count": 0}

    def fake_generate(prompt: str, provider: str | None = None, system: str = "", stage: str = "general") -> str:
        if stage == "review":
            review_calls["count"] += 1
            if review_calls["count"] == 1:
                return "VERDICT: REVISE\nPlease add explicit DELETE cache invalidation details."
            return "VERDICT: PASS\nAll findings resolved."
        return orig_generate(prompt, provider=provider, system=system, stage=stage)

    monkeypatch.setattr(llm, "generate", fake_generate)
    result = run(
        requirement="Build a scalable URL shortener service with APIs, persistence, and analytics.",
        output_dir=str(tmp_path),
    )
    steps = [ev["step"] for ev in result["execution_trace"]]
    assert "revise" in steps
    assert review_calls["count"] == 2


def test_control_plane_api_pause_and_approve(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("MOCK_LLM", "true")
    client = TestClient(control_plane_app)

    res = client.post(
        "/runs",
        json={
            "requirement": "Make our URL service faster with no agreed latency target or cloud budget.",
            "output_dir": str(tmp_path),
            "pause_on_ambiguity": True,
        },
    )
    assert res.status_code == 200
    run_id = res.json()["run_id"]
    assert res.json()["human_approval"]["status"] == "PAUSED_FOR_APPROVAL"

    resumed = client.post(
        f"/runs/{run_id}/approve",
        json={"notes": "Approved via REST control plane."},
    )
    assert resumed.status_code == 200
    assert resumed.json()["human_approval"]["status"] == "APPROVED_BY_HUMAN"
    assert len(resumed.json()["artifacts"]) >= 10
