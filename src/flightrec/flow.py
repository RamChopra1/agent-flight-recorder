"""Mermaid flowcharts of what agents did, for GitHub READMEs and reports.

GitHub renders ```mermaid blocks, so a run (or many runs) can be read as a diagram without opening
the viewer. Two views:

- run_flow: one run, step by step, flagged steps in red.
- transition_flow: many runs merged into one map of "what usually happens next", with counts on
  the arrows, so the paths of two models can be compared at a glance.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable

from flightrec.models import LLM, Flag, Run, Step, canonical_json

MAX_STEPS_SHOWN = 30
_CLASSES = (
    "classDef flagged fill:#fde2e2,stroke:#d33,color:#000\n"
    "classDef bad fill:#fde2e2,stroke:#d33,color:#000\n"
    "classDef good fill:#e3f5e8,stroke:#2a7,color:#000"
)


def _text(value: str, limit: int = 48) -> str:
    """Make text safe inside a quoted mermaid label."""
    value = " ".join(value.split())
    if len(value) > limit:
        value = value[: limit - 1] + "…"
    return value.replace('"', "#quot;").replace("<", "#lt;").replace(">", "#gt;")


def _calls(step: Step) -> list[str]:
    return [c["function"]["name"] for c in step.message.get("tool_calls") or []]


def _step_label(step: Step) -> str:
    if step.type == LLM:
        calls = _calls(step)
        if step.error:
            return f"model error: {step.error}"
        return f"model: call {', '.join(calls)}" if calls else "model: answer"
    if isinstance(step.input, dict):
        args = ", ".join(f"{k}={v}" for k, v in step.input.items())
    else:
        args = canonical_json(step.input)
    suffix = " ✗" if step.error else ""
    return f"{step.name}({args}){suffix}"


def _end_label(run: Run) -> str:
    return {"ok": "done", "step_limit": "stopped: step limit", "error": "crashed"}.get(
        run.status, run.status
    )


def run_flow(run: Run, steps: list[Step], flags: list[Flag]) -> str:
    """One run as a top-down flowchart; steps named in a flag are drawn red."""
    flagged = {sid for f in flags for sid in f.step_ids}
    lines = ["flowchart TD", f'    start(["{_text(run.name)}"])']
    shown = steps[:MAX_STEPS_SHOWN]
    previous = "start"
    red = []
    for step in shown:
        node = f"s{step.idx}"
        shape = ('["', '"]') if step.type == LLM else ('[/"', '"/]')
        label = _text(f"{step.idx}. {_step_label(step)}")
        lines.append(f"    {previous} --> {node}{shape[0]}{label}{shape[1]}")
        if step.id in flagged:
            red.append(node)
        previous = node
    if len(steps) > len(shown):
        lines.append(f'    {previous} --> more["… {len(steps) - len(shown)} more steps"]')
        previous = "more"
    end_class = "good" if run.status == "ok" and not flags else "bad"
    lines.append(f'    {previous} --> finish(["{_text(_end_label(run))}"]):::{end_class}')
    lines.append("    " + _CLASSES.replace("\n", "\n    "))
    if red:
        lines.append(f"    class {','.join(red)} flagged")
    if flags:
        names = ", ".join(sorted({f.detector for f in flags}))
        lines.append(f'    finish -.- flags{{{{"{_text("flags: " + names, 80)}"}}}}:::bad')
    return "\n".join(lines)


def _state(step: Step) -> str:
    if step.type == LLM:
        if step.error:
            return "model error"
        return "model picks a tool" if _calls(step) else "model answers"
    return f"tool: {step.name}" + (" (error)" if step.error else "")


def transition_flow(runs: Iterable[tuple[Run, list[Step]]], title: str | None = None) -> str:
    """Many runs merged into one left-to-right map, arrows labelled with how often they happened."""
    edges: Counter[tuple[str, str]] = Counter()
    total = 0
    for run, steps in runs:
        total += 1
        states = ["start", *(_state(s) for s in steps), f"end: {_end_label(run)}"]
        edges.update(zip(states, states[1:], strict=False))
    ids: dict[str, str] = {}

    def node(state: str) -> str:
        if state not in ids:
            ids[state] = re.sub(r"\W+", "_", state).strip("_") or "n"
            if list(ids.values()).count(ids[state]) > 1:
                ids[state] += f"_{len(ids)}"
        return ids[state]

    lines = ["flowchart LR"]
    if title:
        lines.append(f"    %% {title}: {total} runs")
    for (a, b), n in sorted(edges.items(), key=lambda e: -e[1]):
        lines.append(f'    {node(a)}["{_text(a)}"] -->|{n}| {node(b)}["{_text(b)}"]')
    lines.append("    " + _CLASSES.replace("\n", "\n    "))
    good = [ids[s] for s in ids if s == "end: done"]
    bad = [ids[s] for s in ids if s.startswith("end: ") and s != "end: done"]
    bad += [ids[s] for s in ids if "error" in s]
    if good:
        lines.append(f"    class {','.join(good)} good")
    if bad:
        lines.append(f"    class {','.join(bad)} bad")
    return "\n".join(lines)


def fenced(diagram: str) -> str:
    """Wrap a diagram in a ```mermaid block for Markdown."""
    return f"```mermaid\n{diagram}\n```"
