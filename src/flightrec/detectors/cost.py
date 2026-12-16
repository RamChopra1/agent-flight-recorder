"""cost_spike: a run costs far more than that agent's usual run, or breaks a hard cap."""

from __future__ import annotations

from statistics import median

from flightrec.detectors.base import DetectionContext, detector, make_flag
from flightrec.models import Flag

SPIKE_FACTOR = 3
MIN_HISTORY = 5


@detector
def cost_spike(ctx: DetectionContext) -> list[Flag]:
    cost = ctx.run.total_cost
    if ctx.cost_cap is not None and cost > ctx.cost_cap:
        return [
            make_flag(
                ctx,
                "cost_spike",
                "high",
                f"cost ${cost:.4f} is over the cap ${ctx.cost_cap:.4f}",
                [],
            )
        ]
    if len(ctx.history) < MIN_HISTORY:
        return []
    typical = median(h.run.total_cost for h in ctx.history)
    if typical > 0 and cost > SPIKE_FACTOR * typical:
        message = f"cost ${cost:.4f} is {cost / typical:.1f}x the median ${typical:.4f}"
        return [make_flag(ctx, "cost_spike", "medium", message, [])]
    return []
