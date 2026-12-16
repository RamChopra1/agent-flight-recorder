"""retry_storm: tool errors pile up, or the same failing call is retried."""

from __future__ import annotations

from collections import defaultdict

from flightrec.detectors.base import DetectionContext, detector, make_flag
from flightrec.models import TOOL, Flag, Step

MIN_ERRORS = 3


@detector
def retry_storm(ctx: DetectionContext) -> list[Flag]:
    tool_steps = [s for s in ctx.steps if s.type == TOOL]
    flags = []
    streak = _longest_error_streak(tool_steps)
    if len(streak) >= MIN_ERRORS:
        flags.append(
            make_flag(ctx, "retry_storm", "medium", f"{len(streak)} tool errors in a row", streak)
        )
    failures: dict[tuple[str, str], list[Step]] = defaultdict(list)
    for step in tool_steps:
        if step.error:
            failures[step.signature].append(step)
    for (name, _), steps in failures.items():
        # skip when the streak flag above already covers exactly these steps
        if len(steps) >= MIN_ERRORS and steps != streak:
            flags.append(
                make_flag(
                    ctx,
                    "retry_storm",
                    "medium",
                    f"{name} failed {len(steps)} times with the same arguments",
                    steps,
                )
            )
    return flags


def _longest_error_streak(tool_steps: list[Step]) -> list[Step]:
    best: list[Step] = []
    current: list[Step] = []
    for step in tool_steps:
        current = [*current, step] if step.error else []
        best = max(best, current, key=len)
    return best
