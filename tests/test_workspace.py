from pathlib import Path

import pytest

from agentic_engineer.tools.workspace import redact_secrets, write_artifact


def test_write_artifact_stays_inside_root(tmp_path: Path):
    target = write_artifact(tmp_path, "nested/result.md", "ok")
    assert target.read_text() == "ok"
    assert tmp_path.resolve() in target.parents


def test_reject_path_traversal(tmp_path: Path):
    with pytest.raises(ValueError):
        write_artifact(tmp_path, "../outside.txt", "bad")


def test_secret_redaction_guardrail(tmp_path: Path):
    fake_groq_key = "gsk_" + "A" * 32
    fake_openai_key = "sk-" + "B" * 32
    leaked = f"Key is {fake_groq_key} and {fake_openai_key}"
    sanitized = redact_secrets(leaked)
    assert fake_groq_key not in sanitized
    assert fake_openai_key not in sanitized
    assert "[REDACTED_SECRET]" in sanitized

    target = write_artifact(tmp_path, "safe.txt", leaked)
    assert "[REDACTED_SECRET]" in target.read_text()
