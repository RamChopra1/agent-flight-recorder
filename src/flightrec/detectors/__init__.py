"""Failure detectors and the entry point that runs them after a run ends."""

from __future__ import annotations

import logging

from flightrec.detectors import (  # noqa: F401  (register)
    bloat,
    cost,
    exit,
    grounding,
    loop,
    retry,
    slow,
    tools,
)
from flightrec.detectors.base import REGISTRY, DetectionContext
from flightrec.models import Flag
from flightrec.store import Store

log = logging.getLogger("flightrec")


def detect_all(ctx: DetectionContext) -> list[Flag]:
    """Run every registered detector; a detector that crashes is logged and skipped."""
    flags: list[Flag] = []
    for detector in REGISTRY:
        try:
            flags.extend(detector(ctx))
        except Exception:
            log.exception("detector %s failed", detector.__name__)
    return flags


def analyze(store: Store, run_id: int, cost_cap: float | None = None) -> list[Flag]:
    """Run all detectors on a finished run and store the flags they raise."""
    run = store.get_run(run_id)
    if run is None:
        return []
    ctx = DetectionContext(
        run=run,
        steps=store.get_steps(run_id),
        history=store.agent_history(run.agent, run_id),
        cost_cap=cost_cap,
    )
    flags = detect_all(ctx)
    store.add_flags(flags)
    return flags
