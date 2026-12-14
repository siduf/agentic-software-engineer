from pathlib import Path

from agentic_engineer.tools.codebase_analyzer import analyze_repository


def test_brownfield_ast_analyzer_discovers_endpoints_and_models():
    repo_root = Path(__file__).resolve().parents[1] / "generated" / "url_shortener"
    analysis = analyze_repository(
        repo_root,
        requirement="Inspect the repository, identify the hot path, and implement Redis caching.",
    )
    assert analysis.is_brownfield_repo is True
    assert "FastAPI" in analysis.detected_stack
    assert "SQLAlchemy 2.0" in analysis.detected_stack

    paths = {ep["path"] for ep in analysis.api_endpoints}
    assert "/api/v1/urls" in paths
    assert "/r/{code}" in paths
    assert "/api/v1/urls/{code}/analytics" in paths

    model_names = {m["name"] for m in analysis.data_models}
    assert "URLRecord" in model_names
    assert "ClickEvent" in model_names
    assert len(analysis.impacted_components) >= 3
