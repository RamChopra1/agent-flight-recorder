"""no_exit: the run did not end with a final answer."""

from __future__ import annotations

from flightrec.detectors.base import DetectionContext, detector, make_flag
from flightrec.models import LLM, Flag, Step


def _is_final_answer(step: Step) -> bool:
    return step.type == LLM and not step.error and not step.message.get("tool_calls")


@detector
def no_exit(ctx: DetectionContext) -> list[Flag]:
    last = ctx.steps[-1:]
    if ctx.run.status == "step_limit":
        reason = "hit the step limit"
    elif ctx.run.status == "error":
        reason = f"ended with an error: {ctx.run.metadata.get('error', 'unknown')}"
    elif not last or not _is_final_answer(last[0]):
        reason = "ended without a final answer"
    else:
        return []
    return [make_flag(ctx, "no_exit", "high", f"run {reason}", last)]
