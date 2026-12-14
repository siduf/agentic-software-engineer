"""Sandboxed workspace file operations and secret-redaction guardrails."""
from __future__ import annotations

import re
from pathlib import Path

SECRET_PATTERNS = [
    re.compile(r"gsk_[A-Za-z0-9]{20,}"),
    re.compile(r"AQ\.[A-Za-z0-9_\-]{20,}"),
    re.compile(r"AIza[0-9A-Za-z_\-]{30,}"),
    re.compile(r"sk-[A-Za-z0-9_\-]{20,}"),
    re.compile(r"xai-[A-Za-z0-9_\-]{20,}"),
]


def redact_secrets(content: str) -> str:
    """Ensure API keys or tokens are never persisted into generated artifacts."""
    sanitized = content
    for pattern in SECRET_PATTERNS:
        sanitized = pattern.sub("[REDACTED_SECRET]", sanitized)
    return sanitized


def write_artifact(root: Path, relative_path: str, content: str) -> Path:
    """Write only inside the designated artifact root; reject path traversal."""
    root = root.resolve()
    target = (root / relative_path).resolve()
    if target != root and root not in target.parents:
        raise ValueError(f"Unsafe artifact path rejected: {relative_path}")
    target.parent.mkdir(parents=True, exist_ok=True)
    safe_content = redact_secrets(content)
    target.write_text(safe_content, encoding="utf-8")
    return target
