"""Builders for steps, runs and detection contexts used across the tests."""

from __future__ import annotations

from typing import Any

from flightrec.detectors.base import DetectionContext
from flightrec.models import LLM, TOOL, Run, Step
from flightrec.store import RunHistory


def tool_step(idx: int, name: str = "search", args: Any = None, **fields: Any) -> Step:
    fields = {"run_id": 1, "id": 100 + idx, **fields}
    return Step(
        idx=idx,
        type=TOOL,
        name=name,
        started_at=0,
        input={"q": "x"} if args is None else args,
        **fields,
    )


def llm_step(idx: int, tokens_in: int = 10, answer: bool = False, **fields: Any) -> Step:
    message = {"content": "done"} if answer else {"tool_calls": [{"function": {"name": "search"}}]}
    fields = {"run_id": 1, "id": 100 + idx, **fields}
    return Step(
        idx=idx,
        type=LLM,
        name="m",
        started_at=0,
        model="m",
        tokens_in=tokens_in,
        output={"message": message},
        **fields,
    )


def make_run(run_id: int = 1, cost: float = 0.0, status: str = "ok", **fields: Any) -> Run:
    return Run(
        id=run_id, name="task", agent="a", started_at=0, status=status, total_cost=cost, **fields
    )


def history(costs: list[float] | None = None, durations: list[float] | None = None):
    """Past runs: one per cost, each holding one tool step per duration."""
    runs = []
    for i, cost in enumerate(costs or [0.0] * len(durations or [])):
        steps = [tool_step(0, duration_ms=d) for d in durations or []]
        runs.append(RunHistory(make_run(run_id=-i, cost=cost), steps))
    return runs


def context(steps: list[Step], run: Run | None = None, **fields: Any) -> DetectionContext:
    return DetectionContext(
        run=run or make_run(), steps=steps, history=fields.pop("history", []), **fields
    )
