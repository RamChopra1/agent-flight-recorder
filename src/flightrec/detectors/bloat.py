"""context_bloat: the prompt keeps growing until it is several times its starting size."""

from __future__ import annotations

from flightrec.detectors.base import DetectionContext, detector, make_flag
from flightrec.models import LLM, Flag

GROWTH_FACTOR = 4
MIN_CALLS = 3
MIN_FINAL_TOKENS = 1000  # small prompts always look huge relative to a tiny first call


@detector
def context_bloat(ctx: DetectionContext) -> list[Flag]:
    calls = [s for s in ctx.steps if s.type == LLM and s.tokens_in > 0]
    if len(calls) < MIN_CALLS:
        return []
    sizes = [s.tokens_in for s in calls]
    always_growing = all(b > a for a, b in zip(sizes, sizes[1:], strict=False))
    if always_growing and sizes[-1] >= MIN_FINAL_TOKENS and sizes[-1] > GROWTH_FACTOR * sizes[0]:
        message = f"prompt grew from {sizes[0]} to {sizes[-1]} tokens over {len(calls)} calls"
        return [make_flag(ctx, "context_bloat", "medium", message, [calls[0], calls[-1]])]
    return []
