"""Plain data records shared by the store, recorder, detectors and replay."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

LLM = "llm"
TOOL = "tool"


def canonical_json(value: Any) -> str:
    """Stable JSON text, so equal values always compare equal as strings."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), default=str)


@dataclass
class Step:
    run_id: int
    idx: int
    type: str
    name: str
    started_at: float
    duration_ms: float = 0.0
    input: Any = None
    output: Any = None
    error: str | None = None
    model: str | None = None
    tokens_in: int = 0
    tokens_out: int = 0
    cost: float = 0.0
    id: int | None = None

    @property
    def message(self) -> dict[str, Any]:
        """The assistant message of an llm step ({} for tool steps)."""
        if isinstance(self.output, dict):
            return self.output.get("message") or {}
        return {"content": self.output} if self.type == LLM and self.output else {}

    @property
    def signature(self) -> tuple[str, str]:
        """Identity of a call: its name and canonical arguments."""
        return self.name, canonical_json(self.input)


@dataclass
class Run:
    name: str
    agent: str
    started_at: float
    status: str = "running"
    ended_at: float | None = None
    total_cost: float = 0.0
    tokens_in: int = 0
    tokens_out: int = 0
    metadata: dict[str, Any] = field(default_factory=dict)
    replay_of: int | None = None
    id: int | None = None


@dataclass
class Flag:
    run_id: int
    detector: str
    severity: str
    message: str
    step_ids: list[int] = field(default_factory=list)
    id: int | None = None
