"""Run context and step capture. Recording errors are logged, never raised into the agent."""

from __future__ import annotations

import functools
import inspect
import logging
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any, TypeVar

from flightrec.config import Config
from flightrec.detectors import analyze
from flightrec.models import LLM, TOOL, Step
from flightrec.pricing import PriceTable
from flightrec.replay import RecordedToolError, current_replay
from flightrec.sanitize import sanitize
from flightrec.store import Store

log = logging.getLogger("flightrec")
F = TypeVar("F", bound=Callable[..., Any])

_current_run: ContextVar[RunHandle | None] = ContextVar("flightrec_run", default=None)
_config: Config | None = None


def configure(config: Config) -> None:
    """Use this config for runs that do not pass their own."""
    global _config
    _config = config


def current_run() -> RunHandle | None:
    return _current_run.get()


class RunHandle:
    """The open run that steps are recorded into."""

    def __init__(
        self,
        store: Store | None,
        prices: PriceTable,
        run_id: int | None,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        self._store = store
        self._prices = prices
        self.id = run_id
        self.status = "ok"
        self.metadata: dict[str, Any] = metadata or {}
        self._next_idx = 0

    def set_status(self, status: str) -> None:
        """Mark how the run ended, for example "step_limit" when the agent ran out of turns."""
        self.status = status

    def add_step(
        self, step_type: str, name: str, started_at: float, input: Any, output: Any, **fields: Any
    ) -> None:
        if self._store is None or self.id is None:
            return
        try:
            idx, self._next_idx = self._next_idx, self._next_idx + 1
            step = Step(
                run_id=self.id,
                idx=idx,
                type=step_type,
                name=name,
                started_at=started_at,
                input=sanitize(input),
                output=sanitize(output),
                **fields,
            )
            step.id = self._store.add_step(step)
        except Exception:
            log.exception("flightrec could not record a step")

    def add_llm_step(
        self,
        model: str,
        request: dict[str, Any],
        output: Any,
        *,
        tokens_in: int = 0,
        tokens_out: int = 0,
        started_at: float,
        duration_ms: float,
        error: str | None = None,
    ) -> None:
        self.add_step(
            LLM,
            model,
            started_at,
            request,
            output,
            error=sanitize(error),
            model=model,
            tokens_in=tokens_in,
            tokens_out=tokens_out,
            duration_ms=duration_ms,
            cost=self._prices.cost(model, tokens_in, tokens_out),
        )

    def add_tool_step(
        self,
        name: str,
        arguments: dict[str, Any],
        result: Any,
        *,
        started_at: float,
        duration_ms: float,
        error: str | None = None,
    ) -> None:
        self.add_step(
            TOOL,
            name,
            started_at,
            arguments,
            result,
            error=sanitize(error),
            duration_ms=duration_ms,
        )

    def finish(self, config: Config, error: BaseException | None) -> None:
        if self._store is None or self.id is None:
            return
        try:
            if error is not None:
                self.status = "error"
                self.metadata["error"] = f"{type(error).__name__}: {error}"
            self._store.finish_run(self.id, self.status, time.time(), self.metadata)
            analyze(self._store, self.id, config.cost_cap)
        except Exception:
            log.exception("flightrec could not finish the run")


@contextmanager
def run(
    name: str,
    agent: str = "default",
    metadata: dict[str, Any] | None = None,
    *,
    config: Config | None = None,
) -> Iterator[RunHandle]:
    """Group everything the agent does inside the block into one recorded run."""
    config = config or _config or Config.from_env()
    handle = RunHandle(None, PriceTable({}), None)
    clean_metadata = sanitize(metadata or {})
    try:
        store = Store(config.db_path)
        replay = current_replay()
        run_id = store.create_run(
            name,
            agent,
            time.time(),
            clean_metadata,
            replay.original_run_id if replay else None,
        )
        handle = RunHandle(store, PriceTable.load(config.prices_path), run_id, clean_metadata)
        if replay:
            replay.new_run_id = run_id
    except Exception:
        log.exception("flightrec could not start a run; this run will not be recorded")
    token = _current_run.set(handle)
    error: BaseException | None = None
    try:
        yield handle
    except BaseException as exc:
        error = exc
        raise
    finally:
        _current_run.reset(token)
        handle.finish(config, error)


def record_llm(
    model: str,
    messages: list[Any],
    response: Any = None,
    *,
    tokens_in: int = 0,
    tokens_out: int = 0,
    duration_ms: float = 0.0,
    error: str | None = None,
    params: dict[str, Any] | None = None,
) -> None:
    """Record a model call by hand, for clients that instrument() does not cover."""
    handle = current_run()
    if handle is not None:
        handle.add_llm_step(
            model,
            {"model": model, "messages": messages, **(params or {})},
            response,
            tokens_in=tokens_in,
            tokens_out=tokens_out,
            started_at=time.time() - duration_ms / 1000,
            duration_ms=duration_ms,
            error=error,
        )


def record_tool(
    name: str,
    arguments: dict[str, Any],
    result: Any = None,
    *,
    duration_ms: float = 0.0,
    error: str | None = None,
) -> None:
    """Record a tool call by hand, when the @tool decorator does not fit."""
    handle = current_run()
    if handle is not None:
        handle.add_tool_step(
            name,
            arguments,
            result,
            started_at=time.time() - duration_ms / 1000,
            duration_ms=duration_ms,
            error=error,
        )


def tool(fn: F | None = None, *, name: str | None = None) -> Any:
    """Record each call to the decorated function as a tool step of the current run.

    During a replay the result comes from the recording instead of running the function.
    """

    def decorate(func: F) -> F:
        tool_name = name or func.__name__
        signature = inspect.signature(func)

        @functools.wraps(func)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            handle = current_run()
            if handle is None:
                return func(*args, **kwargs)
            bound = signature.bind(*args, **kwargs)
            bound.apply_defaults()
            arguments = dict(bound.arguments)
            started_at, t0 = time.time(), time.perf_counter()
            replay = current_replay()
            try:
                if replay:
                    result = replay.cassette.answer(
                        tool_name, sanitize(arguments), lambda: func(*args, **kwargs)
                    )
                else:
                    result = func(*args, **kwargs)
            except Exception as exc:
                handle.add_tool_step(
                    tool_name,
                    arguments,
                    None,
                    started_at=started_at,
                    duration_ms=(time.perf_counter() - t0) * 1000,
                    error=str(exc)
                    if isinstance(exc, RecordedToolError)
                    else f"{type(exc).__name__}: {exc}",
                )
                raise
            handle.add_tool_step(
                tool_name,
                arguments,
                result,
                started_at=started_at,
                duration_ms=(time.perf_counter() - t0) * 1000,
            )
            return result

        return wrapper  # type: ignore[return-value]

    return decorate(fn) if fn else decorate
