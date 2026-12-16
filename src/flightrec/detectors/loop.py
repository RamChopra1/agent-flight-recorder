"""loop: the agent keeps calling the same tool the same way."""

from __future__ import annotations

from collections import defaultdict

from flightrec.detectors.base import DetectionContext, detector, make_flag
from flightrec.models import TOOL, Flag, Step

MIN_REPEATS = 3
MIN_CYCLE_STEPS = 4


@detector
def loop(ctx: DetectionContext) -> list[Flag]:
    tool_steps = [s for s in ctx.steps if s.type == TOOL]
    return [*_repeats(ctx, tool_steps), *_cycles(ctx, tool_steps)]


def _repeats(ctx: DetectionContext, tool_steps: list[Step]) -> list[Flag]:
    groups: dict[tuple[str, str], list[Step]] = defaultdict(list)
    for step in tool_steps:
        groups[step.signature].append(step)
    return [
        make_flag(
            ctx,
            "loop",
            "high",
            f"{name} called {len(steps)} times with identical arguments",
            steps,
        )
        for (name, _), steps in groups.items()
        # a call that fails every time is a retry storm, not a loop: leave it to retry_storm
        if len(steps) >= MIN_REPEATS and not all(s.error for s in steps)
    ]


def _cycles(ctx: DetectionContext, tool_steps: list[Step]) -> list[Flag]:
    """Find A-B-A-B runs: two different calls alternating at least MIN_CYCLE_STEPS times."""
    flags = []
    sigs = [s.signature for s in tool_steps]
    start = 0
    while start + MIN_CYCLE_STEPS <= len(sigs):
        if sigs[start] == sigs[start + 1]:
            start += 1
            continue
        end = start + 2
        while end < len(sigs) and sigs[end] == sigs[end - 2]:
            end += 1
        if end - start >= MIN_CYCLE_STEPS:
            names = f"{sigs[start][0]} / {sigs[start + 1][0]}"
            flags.append(
                make_flag(
                    ctx,
                    "loop",
                    "high",
                    f"alternating cycle of {end - start} calls ({names})",
                    tool_steps[start:end],
                )
            )
            start = end
        else:
            start += 1
    return flags
