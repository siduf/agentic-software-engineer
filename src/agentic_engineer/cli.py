"""CLI entrypoint for the Agentic Software Engineering System."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

from .config import settings
from .orchestrator.graph import build_graph


def run(
    requirement: str,
    repository_path: str | None = None,
    output_dir: str | None = None,
    pause_on_ambiguity: bool = False,
    human_approved: bool = False,
    human_notes: str = "",
) -> dict[str, Any]:
    """Execute the end-to-end LangGraph engineering workflow and return a structured summary."""
    graph = build_graph()
    target_dir = output_dir or settings.artifacts_dir
    result = graph.invoke(
        {
            "requirement": requirement,
            "repository_path": repository_path,
            "output_dir": target_dir,
            "pause_on_ambiguity": pause_on_ambiguity,
            "human_approved": human_approved,
            "human_notes": human_notes,
            "retry_count": 0,
            "artifacts": [],
            "execution_trace": [],
            "errors": [],
        }
    )
    return {
        "requirement": result.get("requirement_spec"),
        "codebase_analysis": {
            "repository_path": result.get("codebase_analysis", {}).get("repository_path"),
            "is_brownfield_repo": result.get("codebase_analysis", {}).get("is_brownfield_repo"),
            "detected_stack": result.get("codebase_analysis", {}).get("detected_stack"),
            "endpoints_discovered": len(result.get("codebase_analysis", {}).get("api_endpoints", [])),
            "impacted_components": result.get("codebase_analysis", {}).get("impacted_components", []),
        },
        "human_approval": result.get("human_approval"),
        "tasks": result.get("task_plan"),
        "validation": result.get("validation"),
        "review": result.get("review"),
        "execution_trace": result.get("execution_trace", []),
        "artifacts": result.get("artifacts", []),
        "approval_required": result.get("approval_required", False),
    }


def run_all_example_scenarios(project_root: Path) -> dict[str, Any]:
    """Execute Greenfield, Brownfield, and Ambiguous scenarios and persist outputs under examples/outputs/."""
    examples_dir = project_root / "examples"
    outputs_root = examples_dir / "outputs"
    scenarios = [
        (
            "greenfield",
            (examples_dir / "greenfield.txt").read_text(encoding="utf-8").strip(),
            None,
            False,
            "",
        ),
        (
            "brownfield",
            (examples_dir / "brownfield.txt").read_text(encoding="utf-8").strip(),
            str(project_root / "generated" / "url_shortener"),
            False,
            "",
        ),
        (
            "ambiguous",
            (examples_dir / "ambiguous.txt").read_text(encoding="utf-8").strip(),
            str(project_root / "generated" / "url_shortener"),
            True,
            "Approved baseline assumptions (5,000 peak redirect QPS, p99 < 15ms, 90-day raw analytics retention).",
        ),
    ]
    results: dict[str, Any] = {}
    for name, req_text, repo_path, approved, notes in scenarios:
        out_dir = outputs_root / name
        summary = run(
            requirement=req_text,
            repository_path=repo_path,
            output_dir=str(out_dir),
            human_approved=approved,
            human_notes=notes,
        )
        results[name] = {
            "scenario_type": summary["requirement"]["scenario_type"],
            "human_approval_status": summary["human_approval"]["status"],
            "execution_waves": summary["tasks"]["execution_waves"],
            "pytest_passed": summary["validation"]["sandboxed_pytest_execution"]["passed"],
            "artifact_count": len(summary["artifacts"]),
            "output_dir": str(out_dir),
        }
    return results


def main() -> None:
    load_dotenv()
    parser = argparse.ArgumentParser(
        description="Agentic Software Engineering System: Transform requirements into validated engineering packages"
    )
    parser.add_argument("requirement", nargs="?", help="Software requirement in natural language")
    parser.add_argument("--file", help="Read requirement from a text file")
    parser.add_argument(
        "--repository",
        help="Path to an existing repository for Brownfield AST & architecture impact analysis",
    )
    parser.add_argument("--output-dir", help="Directory to write generated engineering artifacts")
    parser.add_argument(
        "--pause-on-ambiguity",
        action="store_true",
        help="Pause execution at the Controlled Autonomy gate if requirement is ambiguous",
    )
    parser.add_argument(
        "--approve",
        action="store_true",
        help="Provide human sign-off on ambiguous/high-risk requirements",
    )
    parser.add_argument("--notes", default="", help="Optional human reviewer notes for approval gate")
    parser.add_argument(
        "--offline",
        action="store_true",
        help="Run using deterministic replay engine without live LLM API calls",
    )
    parser.add_argument(
        "--run-all-examples",
        action="store_true",
        help="Execute Greenfield, Brownfield, and Ambiguous example scenarios and save to examples/outputs/",
    )

    args = parser.parse_args()
    if args.offline:
        os.environ["MOCK_LLM"] = "true"

    project_root = Path(__file__).resolve().parents[2]
    if args.run_all_examples:
        batch_summary = run_all_example_scenarios(project_root)
        print(json.dumps(batch_summary, indent=2))
        return

    requirement = args.requirement or (
        Path(args.file).read_text(encoding="utf-8") if args.file else None
    )
    if not requirement:
        parser.error("Provide a requirement argument, --file, or --run-all-examples")

    result = run(
        requirement=requirement,
        repository_path=args.repository,
        output_dir=args.output_dir,
        pause_on_ambiguity=args.pause_on_ambiguity,
        human_approved=args.approve,
        human_notes=args.notes,
    )
    print(json.dumps(result, indent=2))
    target = Path(args.output_dir or settings.artifacts_dir).resolve()
    print(f"\nArtifacts saved under: {target}")


if __name__ == "__main__":
    main()
