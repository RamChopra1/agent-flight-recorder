"""Pieces shared by the demo agents: client selection and the tool-calling loop."""

from __future__ import annotations

import json
import os
from collections.abc import Callable
from typing import Any

import flightrec
from flightrec.fake_llm import FakeClient, Policy

MAX_STEPS = 8


def default_model() -> str:
    return (
        "fake-model"
        if os.environ.get("FLIGHTREC_FAKE")
        else os.environ.get("FLIGHTREC_MODEL", "llama3.1")
    )


def make_client(scenarios: dict[str, Policy]) -> Any:
    """A scripted fake if FLIGHTREC_FAKE names a scenario, else an OpenAI-compatible client."""
    scenario = os.environ.get("FLIGHTREC_FAKE")
    if scenario:
        return FakeClient(scenarios[scenario])
    from openai import OpenAI

    return OpenAI(
        base_url=os.environ.get("OPENAI_BASE_URL", "http://localhost:11434/v1"),
        api_key=os.environ.get("OPENAI_API_KEY", "ollama"),
    )


def tool_spec(name: str, description: str, **params: str) -> dict[str, Any]:
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": {p: {"type": "string", "description": d} for p, d in params.items()},
                "required": list(params),
            },
        },
    }


def run_agent(
    *,
    agent: str,
    task: str,
    system_prompt: str,
    model: str | None,
    client: Any,
    tools: dict[str, Callable[..., str]],
    specs: list[dict[str, Any]],
    metadata: dict[str, Any] | None = None,
    max_steps: int = MAX_STEPS,
    on_run: Callable[[Any], None] | None = None,
) -> str | None:
    """Ask the model, run the tools it picks, repeat until it answers or steps run out.

    on_run receives the open run handle (its .id is the run id), for callers that need it.
    """
    client = flightrec.instrument(client)
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": task},
    ]
    with flightrec.run(task, agent=agent, metadata=metadata) as run:
        if on_run:
            on_run(run)
        for _ in range(max_steps):
            response = client.chat.completions.create(
                model=model or default_model(), messages=messages, tools=specs
            )
            message = response.choices[0].message
            messages.append(message.model_dump(exclude_none=True))
            if not message.tool_calls:
                return message.content
            for call in message.tool_calls:
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": call.id,
                        "content": _call_tool(tools, call.function.name, call.function.arguments),
                    }
                )
        run.set_status("step_limit")
    return None


def _call_tool(tools: dict[str, Callable[..., str]], name: str, raw_arguments: str) -> str:
    try:
        return tools[name](**json.loads(raw_arguments))
    except Exception as exc:
        return f"Error: {exc}"
