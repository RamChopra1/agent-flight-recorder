"""no_exit: the run did not end with a final answer."""

from __future__ import annotations

from flightrec.detectors.base import DetectionContext, detector, make_flag
from flightrec.models import LLM, Flag, Step


def _is_final_answer(step: Step) -> bool:
    content = step.message.get("content")
    has_text = isinstance(content, str) and content.strip() != ""
    return step.type == LLM and not step.error and not step.message.get("tool_calls") and has_text


@detector
def no_exit(ctx: DetectionContext) -> list[Flag]:
    last = ctx.steps[-1:]
    if ctx.run.status == "step_limit":
        reason = "hit the step limit"
    elif ctx.run.status == "error":
        reason = f"ended with an error: {ctx.run.metadata.get('error', 'unknown')}"
    elif not last or not _is_final_answer(last[0]):
        empty = last and last[0].type == LLM and not last[0].message.get("tool_calls")
        reason = "ended with an empty answer" if empty else "ended without a final answer"
    else:
        return []
    return [make_flag(ctx, "no_exit", "high", f"run {reason}", last)]
