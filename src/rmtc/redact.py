"""Masking secrets in logs before they are stored or shown."""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping

REDACTED = "[REDACTED]"

_SECRET_NAME = re.compile(
    r"(?i)(token|secret|password|passwd|api[_-]?key|credential|auth|private[_-]?key)"
)

_PATTERNS = (
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{16,}\b"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]{8,}"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----"),
)


def redact(
    text: str,
    *,
    env: Mapping[str, str] | None = None,
    extra_values: Iterable[str] = (),
) -> str:
    """Replace likely secrets with a fixed marker."""
    if not text:
        return text
    values: set[str] = {value for value in extra_values if value}
    if env:
        for name, value in env.items():
            if value and len(value) >= 4 and _SECRET_NAME.search(name):
                values.add(value)
    # Longest first, so a secret that contains another secret is fully masked.
    for value in sorted(values, key=len, reverse=True):
        text = text.replace(value, REDACTED)
    for pattern in _PATTERNS:
        text = pattern.sub(REDACTED, text)
    return text


def tail(text: str, *, max_lines: int = 80, max_chars: int = 8000) -> str:
    """Keep the end of a long log, which is where failures usually show."""
    if not text:
        return ""
    lines = text.splitlines()
    if len(lines) > max_lines:
        omitted = len(lines) - max_lines
        lines = [f"... ({omitted} earlier lines omitted) ...", *lines[-max_lines:]]
    result = "\n".join(lines)
    if len(result) > max_chars:
        result = "... (truncated) ...\n" + result[-max_chars:]
    return result
