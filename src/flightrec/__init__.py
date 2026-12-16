"""Flight recorder for AI agents: record runs, flag failures, replay them."""

from flightrec.instrument import instrument
from flightrec.recorder import configure, record_llm, record_tool, run, tool
from flightrec.replay import entrypoint

__all__ = [
    "configure",
    "entrypoint",
    "instrument",
    "record_llm",
    "record_tool",
    "run",
    "tool",
]
