"""Turn arbitrary Python values into JSON-safe data with secrets removed."""

from __future__ import annotations

import re
from typing import Any

REDACTED = "[REDACTED]"
_SECRET_KEY = re.compile(
    r"api[_-]?key|authorization|secret|password|passwd|(access|auth|refresh)[_-]?token", re.I
)
_SECRET_VALUE = re.compile(
    r"sk-[A-Za-z0-9_-]{16,}|Bearer\s+[A-Za-z0-9._~+/=-]{16,}|gh[pousr]_[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16}"
)


def sanitize(value: Any) -> Any:
    """Return a JSON-safe copy of value with secret keys and key-like strings redacted."""
    if isinstance(value, dict):
        return {
            str(k): REDACTED if _SECRET_KEY.search(str(k)) else sanitize(v)
            for k, v in value.items()
        }
    if isinstance(value, list | tuple | set):
        return [sanitize(v) for v in value]
    if isinstance(value, str):
        return _SECRET_VALUE.sub(REDACTED, value)
    if value is None or isinstance(value, bool | int | float):
        return value
    if callable(getattr(value, "model_dump", None)):
        return sanitize(value.model_dump(exclude_none=True))
    return sanitize(str(value))
