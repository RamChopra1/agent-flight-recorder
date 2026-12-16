"""Tool-use failures that end with a normal-looking answer, so no_exit cannot see them.

Both were found on real runs with llama3.1 on Ollama: the model wrote a tool call as plain text
instead of making it, and the model answered from memory without using any tool.
"""

from __future__ import annotations

import re

from flightrec.detectors.base import DetectionContext, detector, make_flag
from flightrec.models import LLM, TOOL, Flag, Step


def offered_tools(step: Step) -> list[str]:
    """Names of the tools the request offered to the model."""
    request = step.input if isinstance(step.input, dict) else {}
    names = []
    for spec in request.get("tools") or []:
        name = (spec.get("function") or {}).get("name") if isinstance(spec, dict) else None
        if name:
            names.append(name)
    return names


def text_call(step: Step) -> str | None:
    """The tool named in a call the model wrote as text instead of making it, if any."""
    if step.type != LLM or step.message.get("tool_calls"):
        return None
    content = step.message.get("content")
    if not isinstance(content, str):
        return None
    # prefer a JSON call ({"name": "write_file", ...}); its arguments may mention other tools
    for name in offered_tools(step):
        if re.search(rf'"name"\s*:\s*"{re.escape(name)}"', content):
            return name
    # else the earliest python-style call, such as read_file(path="a.md")
    found = []
    for name in offered_tools(step):
        match = re.search(rf'\b{re.escape(name)}\s*\(\s*(\w+\s*=|["{{])', content)
        if match:
            found.append((match.start(), name))
    if found:
        return min(found)[1]
    # a JSON call to a tool the agent does not have, e.g. {"name": "wc", "parameters": {...}}
    invented = re.search(r'"name"\s*:\s*"([\w.-]+)"\s*,\s*"(parameters|arguments)"\s*:', content)
    return invented.group(1) if invented else None


@detector
def text_tool_call(ctx: DetectionContext) -> list[Flag]:
    flags = []
    for step in ctx.steps:
        name = text_call(step)
        if name:
            if name in offered_tools(step):
                message = f"model wrote a {name} call as text instead of calling the tool"
            else:
                message = f"model wrote a call to {name}, a tool it does not have, as text"
            flags.append(make_flag(ctx, "text_tool_call", "high", message, [step]))
    return flags


@detector
def no_tool_use(ctx: DetectionContext) -> list[Flag]:
    llm_steps = [s for s in ctx.steps if s.type == LLM]
    tools = sorted({name for s in llm_steps for name in offered_tools(s)})
    if not tools or any(s.type == TOOL for s in ctx.steps):
        return []
    if any(text_call(s) for s in llm_steps):
        return []  # text_tool_call already explains this run
    message = f"model answered without calling any of its {len(tools)} tools ({', '.join(tools)})"
    return [make_flag(ctx, "no_tool_use", "medium", message, llm_steps[-1:])]
