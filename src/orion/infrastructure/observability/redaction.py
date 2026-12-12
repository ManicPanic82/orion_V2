"""Secret redaction — applied at LOG HANDLER (PLAN.md §7).

Redacts denylist patterns + `secret=True` marker fields.
Logs contain hashes/lengths only, never bodies.
"""

from __future__ import annotations

import re
from typing import Any

_DENY_PATTERNS = [
    re.compile(r"(?i)(password|passwd|pwd)\s*[:=]\s*\S+"),
    re.compile(r"(?i)(api[_-]?key|apikey|secret|token)\s*[:=]\s*\S+"),
    re.compile(r"(?i)authorization\s*:\s*bearer\s+\S+"),
    re.compile(r"(?i)bearer\s+[A-Za-z0-9\-._~+/]+=*"),
    re.compile(r"ghp_[A-Za-z0-9]{20,}"),
    re.compile(r"sk-[A-Za-z0-9]{20,}"),
]


def redact_text(text: str) -> str:
    out = text
    for pat in _DENY_PATTERNS:
        out = pat.sub("<redacted>", out)
    return out


def redact(obj: Any) -> Any:
    """Deep-redact dict/list/str values; keys containing secret markers too."""
    if isinstance(obj, dict):
        return {k: ("<redacted>" if _is_secret_key(k) else redact(v)) for k, v in obj.items()}
    if isinstance(obj, list):
        return [redact(v) for v in obj]
    if isinstance(obj, str):
        return redact_text(obj)
    return obj


def _is_secret_key(key: str) -> bool:
    lk = key.lower()
    return any(s in lk for s in ("secret", "password", "token", "api_key", "apikey", "credential"))
