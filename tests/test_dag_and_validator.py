from agentic_engineer.schemas import Task, TaskPlan
from agentic_engineer.tools.validator import (
    validate_and_toposort_tasks,
    validate_openapi_spec,
    validate_python_code_blocks,
)


def test_toposort_computes_parallel_waves():
    plan = TaskPlan(
        tasks=[
            Task(id="T1", title="API", description="d", depends_on=[], deliverable="openapi"),
            Task(id="T2", title="DB", description="d", depends_on=[], deliverable="models"),
            Task(id="T3", title="App", description="d", depends_on=["T1", "T2"], deliverable="app"),
        ]
    )
    waves, errors = validate_and_toposort_tasks(plan)
    assert errors == []
    assert waves == [["T1", "T2"], ["T3"]]


def test_cycle_detection_in_task_dag():
    plan = TaskPlan(
        tasks=[
            Task(id="T1", title="A", description="d", depends_on=["T2"], deliverable="a"),
            Task(id="T2", title="B", description="d", depends_on=["T1"], deliverable="b"),
        ]
    )
    waves, errors = validate_and_toposort_tasks(plan)
    assert waves == []
    assert any("cycle" in e.lower() for e in errors)


def test_openapi_and_ast_validators():
    yaml_spec = "openapi: 3.1.0\ninfo:\n  title: Demo\npaths:\n  /api/v1/urls:\n    post: {}\n  /r/{code}:\n    get: {}\n"
    res = validate_openapi_spec(yaml_spec)
    assert res["valid"] is True
    assert res["endpoint_count"] == 2

    md = "```python\ndef add(a: int, b: int) -> int:\n    return a + b\n```"
    ast_res = validate_python_code_blocks(md)
    assert ast_res["blocks_checked"] == 1
    assert ast_res["syntax_valid"] is True
