"""Replay a recorded run with tool results served from a cassette, and diff two runs."""

from __future__ import annotations

import difflib
import importlib
import importlib.util
import sys
from collections import Counter
from collections.abc import Callable
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from flightrec.models import TOOL, Flag, Run, Step, canonical_json
from flightrec.store import Store

Entrypoint = Callable[..., Any]
ENTRYPOINTS: dict[str, Entrypoint] = {}


class RecordedToolError(Exception):
    """A tool error that happened in the original run, raised again during replay."""


class CassetteMiss(Exception):
    """Replay made a tool call that the recording has no answer for."""


class ToolCassette:
    """Recorded tool results, matched by (tool, arguments, occurrence number)."""

    def __init__(self, steps: list[Step], live_tools: bool = False) -> None:
        self.live_tools = live_tools
        self._recorded = {}
        seen: Counter[tuple[str, str]] = Counter()
        for step in steps:
            if step.type == TOOL:
                seen[step.signature] += 1
                self._recorded[(*step.signature, seen[step.signature])] = step
        self._calls: Counter[tuple[str, str]] = Counter()

    def answer(self, name: str, arguments: Any, run_live: Callable[[], Any]) -> Any:
        key = (name, canonical_json(arguments))
        self._calls[key] += 1
        recorded = self._recorded.get((*key, self._calls[key]))
        if recorded is None:
            if self.live_tools:
                return run_live()
            raise CassetteMiss(
                f"no recorded result for call #{self._calls[key]} of {name}({key[1]});"
                " replay with --live-tools to run unmatched tools for real"
            )
        if recorded.error:
            raise RecordedToolError(recorded.error)
        return recorded.output


@dataclass
class ReplayState:
    original_run_id: int
    cassette: ToolCassette
    new_run_id: int | None = None


_replay_state: ContextVar[ReplayState | None] = ContextVar("flightrec_replay", default=None)


def current_replay() -> ReplayState | None:
    return _replay_state.get()


def entrypoint(target: Entrypoint | str) -> Any:
    """Register an agent function so `flightrec replay` can call it.

    Use as @entrypoint or @entrypoint("agent-name"); the name must match the agent= given to
    flightrec.run(). The function is called as fn(task, model=..., system_prompt=...), where
    task is the original run's name, and must open its own flightrec.run().
    """

    def register(func: Entrypoint, name: str | None = None) -> Entrypoint:
        ENTRYPOINTS[name or func.__name__] = func
        return func

    if callable(target):
        return register(target)
    return lambda func: register(func, target)


def load_entry(target: str) -> None:
    """Import a module name or a .py file so its @entrypoint functions register."""
    if not target.endswith(".py"):
        importlib.import_module(target)
        return
    path = Path(target).resolve()
    sys.path.insert(0, str(path.parent))
    spec = importlib.util.spec_from_file_location(path.stem, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {target}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)


@dataclass
class StepChange:
    kind: str  # same | changed | added | removed
    a: str | None
    b: str | None


@dataclass
class RunDiff:
    a_id: int
    b_id: int
    steps: list[StepChange]
    flags_fixed: list[str]
    flags_new: list[str]
    flags_kept: list[str]
    cost_delta: float
    tokens_in_delta: int
    tokens_out_delta: int
    status: tuple[str, str]
    counts: dict[str, int] = field(default_factory=dict)


def _label(step: Step) -> str:
    if step.type == TOOL:
        suffix = " [error]" if step.error else ""
        return f"tool {step.name}({canonical_json(step.input)}){suffix}"
    calls = [c["function"]["name"] for c in step.message.get("tool_calls") or []]
    return (
        f"llm -> {', '.join(calls)}" if calls else f"llm -> answer: {step.message.get('content')}"
    )


def _signature(step: Step) -> tuple[str, str]:
    return step.type, _label(step)


def diff_runs(
    a: Run,
    a_steps: list[Step],
    a_flags: list[Flag],
    b: Run,
    b_steps: list[Step],
    b_flags: list[Flag],
) -> RunDiff:
    """Align two runs step by step and summarise what changed."""
    matcher = difflib.SequenceMatcher(
        None, [_signature(s) for s in a_steps], [_signature(s) for s in b_steps], autojunk=False
    )
    changes: list[StepChange] = []
    for op, i1, i2, j1, j2 in matcher.get_opcodes():
        old, new = a_steps[i1:i2], b_steps[j1:j2]
        if op == "equal":
            changes += [
                StepChange("same", _label(s), _label(t)) for s, t in zip(old, new, strict=True)
            ]
            continue
        for k in range(max(len(old), len(new))):
            left = _label(old[k]) if k < len(old) else None
            right = _label(new[k]) if k < len(new) else None
            kind = "changed" if left and right else "removed" if left else "added"
            changes.append(StepChange(kind, left, right))
    a_names, b_names = {f.detector for f in a_flags}, {f.detector for f in b_flags}
    return RunDiff(
        a_id=a.id or 0,
        b_id=b.id or 0,
        steps=changes,
        flags_fixed=sorted(a_names - b_names),
        flags_new=sorted(b_names - a_names),
        flags_kept=sorted(a_names & b_names),
        cost_delta=b.total_cost - a.total_cost,
        tokens_in_delta=b.tokens_in - a.tokens_in,
        tokens_out_delta=b.tokens_out - a.tokens_out,
        status=(a.status, b.status),
        counts=dict(Counter(c.kind for c in changes)),
    )


def diff_stored(store: Store, a_id: int, b_id: int) -> RunDiff:
    a, b = store.get_run(a_id), store.get_run(b_id)
    if a is None or b is None:
        raise LookupError(f"run {a_id if a is None else b_id} not found")
    return diff_runs(
        a,
        store.get_steps(a_id),
        store.get_flags(a_id),
        b,
        store.get_steps(b_id),
        store.get_flags(b_id),
    )


@dataclass
class ReplayResult:
    new_run_id: int | None
    diff: RunDiff | None
    error: str | None = None


@contextmanager
def replaying(original_run_id: int, cassette: ToolCassette):
    state = ReplayState(original_run_id, cassette)
    token = _replay_state.set(state)
    try:
        yield state
    finally:
        _replay_state.reset(token)


def replay_run(
    store: Store,
    run_id: int,
    *,
    model: str | None = None,
    system_prompt: str | None = None,
    live_tools: bool = False,
) -> ReplayResult:
    """Re-run the run's agent with recorded tool results and diff the new run against the old."""
    original = store.get_run(run_id)
    if original is None:
        raise LookupError(f"run {run_id} not found")
    fn = ENTRYPOINTS.get(original.agent)
    if fn is None:
        known = ", ".join(sorted(ENTRYPOINTS)) or "none"
        raise LookupError(
            f"no @entrypoint registered for agent {original.agent!r} (known: {known})"
        )
    cassette = ToolCassette(store.get_steps(run_id), live_tools=live_tools)
    error = None
    with replaying(run_id, cassette) as state:
        try:
            fn(original.name, model=model, system_prompt=system_prompt)
        except Exception as exc:
            error = f"{type(exc).__name__}: {exc}"
    if state.new_run_id is None:
        return ReplayResult(None, None, error or "the entrypoint did not open a flightrec.run()")
    return ReplayResult(state.new_run_id, diff_stored(store, run_id, state.new_run_id), error)
