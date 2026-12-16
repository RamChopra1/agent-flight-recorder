"""Detector interface and registry. A detector is a pure function over a finished run."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from flightrec.models import Flag, Run, Step
from flightrec.store import RunHistory


@dataclass(frozen=True)
class DetectionContext:
    run: Run
    steps: list[Step]
    history: list[RunHistory]
    cost_cap: float | None = None


Detector = Callable[[DetectionContext], list[Flag]]

REGISTRY: list[Detector] = []


def detector(fn: Detector) -> Detector:
    """Register a detector so analyze() runs it."""
    REGISTRY.append(fn)
    return fn


def make_flag(
    ctx: DetectionContext, name: str, severity: str, message: str, steps: list[Step]
) -> Flag:
    assert ctx.run.id is not None
    return Flag(
        run_id=ctx.run.id,
        detector=name,
        severity=severity,
        message=message,
        step_ids=[s.id for s in steps if s.id is not None],
    )
