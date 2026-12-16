"""slow_step: a step takes far longer than usual for that agent."""

from __future__ import annotations

from collections import defaultdict
from statistics import median

from flightrec.detectors.base import DetectionContext, detector, make_flag
from flightrec.models import Flag

SLOW_FACTOR = 5
MIN_SAMPLES = 5
MIN_DURATION_MS = 100


@detector
def slow_step(ctx: DetectionContext) -> list[Flag]:
    """Compare each step with the agent's past steps of the same type and name."""
    past: dict[tuple[str, str], list[float]] = defaultdict(list)
    for entry in ctx.history:
        for step in entry.steps:
            past[(step.type, step.name)].append(step.duration_ms)
    flags = []
    for step in ctx.steps:
        durations = past[(step.type, step.name)]
        if len(durations) < MIN_SAMPLES or step.duration_ms < MIN_DURATION_MS:
            continue
        typical = median(durations)
        if typical > 0 and step.duration_ms > SLOW_FACTOR * typical:
            message = (
                f"{step.type} step {step.name} took {step.duration_ms:.0f} ms,"
                f" {step.duration_ms / typical:.1f}x the median {typical:.0f} ms"
            )
            flags.append(make_flag(ctx, "slow_step", "low", message, [step]))
    return flags
