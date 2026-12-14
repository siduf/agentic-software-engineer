"""Programmatic validation gates for task DAGs, OpenAPI contracts, Python AST, and sandboxed pytest runs."""
from __future__ import annotations

import ast
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

from ..schemas import TaskPlan


def validate_and_toposort_tasks(plan: TaskPlan) -> tuple[list[list[str]], list[str]]:
    """Validate task IDs, dependencies, and acyclicity via Kahn's algorithm; return parallel execution waves."""
    errors: list[str] = []
    if not plan.tasks:
        return [], ["Task plan cannot be empty."]

    ids = [t.id for t in plan.tasks]
    id_set = set(ids)
    if len(ids) != len(id_set):
        errors.append("Task IDs must be unique.")

    deps_map: dict[str, set[str]] = {}
    for task in plan.tasks:
        deps = set(task.depends_on)
        unknown = deps - id_set
        if unknown:
            errors.append(f"Task {task.id} references unknown dependencies: {sorted(unknown)}")
        if task.id in deps:
            errors.append(f"Task {task.id} cannot depend on itself.")
        deps_map[task.id] = deps & id_set

    if errors:
        return [], errors

    # Kahn's algorithm grouped by level to compute parallel execution waves
    remaining = {tid: set(deps) for tid, deps in deps_map.items()}
    waves: list[list[str]] = []
    visited = 0

    while remaining:
        ready = sorted(tid for tid, deps in remaining.items() if not deps)
        if not ready:
            errors.append("Task dependency graph contains a cycle.")
            break
        waves.append(ready)
        visited += len(ready)
        for tid in ready:
            del remaining[tid]
        for deps in remaining.values():
            deps.difference_update(ready)

    return waves, errors


def validate_openapi_spec(content: str) -> dict[str, Any]:
    """Verify structural integrity of generated OpenAPI specification."""
    has_version = bool(re.search(r"openapi:\s*3\.", content))
    has_paths = "paths:" in content
    endpoints = re.findall(r"^\s{2}(/[a-zA-Z0-9_{}/\-]*):", content, flags=re.MULTILINE)
    return {
        "valid": has_version and has_paths and len(endpoints) >= 2,
        "openapi_3_detected": has_version,
        "paths_defined": endpoints,
        "endpoint_count": len(endpoints),
    }


def validate_python_code_blocks(markdown_text: str) -> dict[str, Any]:
    """Extract fenced Python blocks from markdown and verify AST syntax validity."""
    blocks = re.findall(r"```python\s*\n(.*?)```", markdown_text, flags=re.DOTALL)
    syntax_errors: list[str] = []
    for idx, code in enumerate(blocks, start=1):
        try:
            ast.parse(code)
        except SyntaxError as exc:
            syntax_errors.append(f"Block #{idx} line {exc.lineno}: {exc.msg}")
    return {
        "blocks_checked": len(blocks),
        "syntax_valid": len(syntax_errors) == 0,
        "errors": syntax_errors,
    }


def run_sandboxed_pytest(project_root: Path) -> dict[str, Any]:
    """Execute the allowlisted URL shortener unit/integration test suite with a strict timeout."""
    project_root = project_root.resolve()
    test_dir = (project_root / "generated" / "url_shortener" / "tests").resolve()
    if not test_dir.exists():
        return {"executed": False, "passed": False, "summary": "Test directory not found"}

    try:
        proc = subprocess.run(
            [sys.executable, "-m", "pytest", str(test_dir), "-q"],
            cwd=str(project_root),
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        output_lines = [line.strip() for line in proc.stdout.splitlines() if line.strip()]
        summary_line = output_lines[-1] if output_lines else proc.stderr.strip()
        return {
            "executed": True,
            "passed": proc.returncode == 0,
            "exit_code": proc.returncode,
            "summary": summary_line,
        }
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        return {"executed": False, "passed": False, "summary": f"Sandboxed test execution error: {exc}"}
