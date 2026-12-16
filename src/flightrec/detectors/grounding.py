"""Failures where the run looks finished but the work was not really done.

All three were found in the study pilot (60 runs with llama3.1, qwen2.5:7b and llama3.2:3b),
where the first detectors caught only 4 of 38 failed runs:

- ignored_error: a tool failed (for example "file not found") and the agent carried on with other
  tools anyway, such as writing a summary of the file it could not read.
- placeholder_arg: a tool was given a placeholder or an unevaluated call instead of real data,
  such as write_file(content="[item name]") or write_file(content='read_file(path="a.txt")').
- ungrounded_answer: the final answer states names or numbers that appear nowhere in the task or in
  what the tools returned, so the model made them up (it searched, then answered from memory).
"""

from __future__ import annotations

import re
from typing import Any

from flightrec.detectors.base import DetectionContext, detector, make_flag
from flightrec.detectors.tools import offered_tools
from flightrec.models import LLM, TOOL, Flag, Step

_PLACEHOLDER = re.compile(
    r"\[[^\]\n]*\b(name|content|contents|text|item|insert|here|placeholder|your)\b[^\]\n]*\]"
    r"|\((contents?|text) of [^)\n]*\)"
    r"|<[^>\n]*\b(name|content|insert|placeholder)\b[^>\n]*>"
    r"|\{\{[^}\n]*\}\}",
    re.I,
)
_SKIP_WORDS = {
    "i", "the", "a", "an", "it", "this", "that", "these", "here", "there", "however", "final",
    "answer", "unfortunately", "based", "according", "note", "summary", "action", "items",
}  # fmt: skip


@detector
def ignored_error(ctx: DetectionContext) -> list[Flag]:
    if ctx.run.status != "ok":
        return []  # no_exit already explains runs that crashed or hit the step limit
    tools = [s for s in ctx.steps if s.type == TOOL]
    for i, step in enumerate(tools):
        if not step.error:
            continue
        later = tools[i + 1 :]
        recovered = any(s.name == step.name and not s.error for s in later)
        acted = [s for s in later if s.name != step.name and not s.error]
        if not recovered and acted:
            message = (
                f"{step.name} failed ({step.error.splitlines()[0][:60]}) and the agent went on"
                f" to call {acted[0].name} anyway"
            )
            return [make_flag(ctx, "ignored_error", "high", message, [step, acted[0]])]
    return []


def _strings(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [s for v in value.values() for s in _strings(v)]
    if isinstance(value, list):
        return [s for v in value for s in _strings(v)]
    return []


@detector
def placeholder_arg(ctx: DetectionContext) -> list[Flag]:
    tool_names = {n for s in ctx.steps if s.type == LLM for n in offered_tools(s)}
    flags = []
    for step in ctx.steps:
        if step.type != TOOL:
            continue
        for text in _strings(step.input):
            found = _PLACEHOLDER.search(text)
            call = next(
                (n for n in tool_names if text.strip() == n or re.search(rf"\b{n}\s*\(", text)),
                None,
            )
            if found or call:
                what = f"a {call}(...) call" if call else f"the placeholder {found.group(0)!r}"
                message = f"{step.name} was given {what} instead of real data"
                flags.append(make_flag(ctx, "placeholder_arg", "high", message[:160], [step]))
                break
    return flags


def _evidence(step: Step) -> str:
    """Everything the model was shown before its answer: task, prompt and tool results."""
    request = step.input if isinstance(step.input, dict) else {}
    parts = [
        m.get("content") or ""
        for m in request.get("messages") or []
        if isinstance(m, dict) and m.get("role") in ("system", "user", "tool")
    ]
    return " ".join(p for p in parts if isinstance(p, str))


def _claims(answer: str) -> list[str]:
    """Numbers of 4+ digits, and capitalised words that are not at the start of a sentence."""
    numbers = re.findall(r"\b\d{1,3}(?:,\d{3})+\b|\b\d{4,}\b", answer)
    names = [
        m.group(2)
        for m in re.finditer(r"([a-z,]\s+)([A-Z][a-z]{2,})", answer)
        if m.group(2).lower() not in _SKIP_WORDS
    ]
    return [*numbers, *names]


@detector
def ungrounded_answer(ctx: DetectionContext) -> list[Flag]:
    if not any(s.type == TOOL for s in ctx.steps):
        return []  # no_tool_use covers answers given without any tool
    last = ctx.steps[-1] if ctx.steps else None
    if last is None or last.type != LLM or last.message.get("tool_calls"):
        return []
    answer = last.message.get("content")
    if not isinstance(answer, str) or not answer.strip():
        return []
    evidence = _evidence(last).lower().replace(",", "")
    unsupported = [
        c for c in dict.fromkeys(_claims(answer)) if c.lower().replace(",", "") not in evidence
    ]
    if not unsupported:
        return []
    shown = ", ".join(unsupported[:3])
    message = f"answer states {shown}, found nowhere in the task or the tool results"
    return [make_flag(ctx, "ungrounded_answer", "medium", message, [last])]
