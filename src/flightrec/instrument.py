"""Wrap an OpenAI-compatible client so its chat completions are recorded."""

from __future__ import annotations

import functools
import time
from typing import Any, TypeVar

from flightrec.recorder import current_run

C = TypeVar("C")


def _usage(response: Any) -> tuple[int, int]:
    usage = getattr(response, "usage", None)
    return (getattr(usage, "prompt_tokens", 0) or 0, getattr(usage, "completion_tokens", 0) or 0)


def _output(response: Any) -> dict[str, Any]:
    choice = response.choices[0]
    return {
        "message": choice.message.model_dump(exclude_none=True),
        "finish_reason": choice.finish_reason,
    }


def instrument(client: C) -> C:
    """Record every chat.completions.create call made inside a flightrec.run().

    Streaming calls and calls outside a run pass through untouched.
    """
    completions = client.chat.completions  # type: ignore[attr-defined]
    create = completions.create
    if getattr(create, "_flightrec", False):
        return client

    @functools.wraps(create)
    def recorded_create(*args: Any, **kwargs: Any) -> Any:
        handle = current_run()
        if handle is None or kwargs.get("stream"):
            return create(*args, **kwargs)
        model = kwargs.get("model", "unknown")
        started_at, t0 = time.time(), time.perf_counter()
        try:
            response = create(*args, **kwargs)
        except Exception as exc:
            handle.add_llm_step(
                model,
                kwargs,
                None,
                started_at=started_at,
                duration_ms=(time.perf_counter() - t0) * 1000,
                error=f"{type(exc).__name__}: {exc}",
            )
            raise
        tokens_in, tokens_out = _usage(response)
        handle.add_llm_step(
            getattr(response, "model", None) or model,
            kwargs,
            _output(response),
            tokens_in=tokens_in,
            tokens_out=tokens_out,
            started_at=started_at,
            duration_ms=(time.perf_counter() - t0) * 1000,
        )
        return response

    recorded_create._flightrec = True  # type: ignore[attr-defined]
    completions.create = recorded_create
    return client
