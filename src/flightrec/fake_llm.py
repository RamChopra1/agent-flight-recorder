"""A scripted stand-in for an OpenAI-compatible client, so demos and tests need no network.

A policy looks at the conversation so far and returns the next Reply. FakeClient turns that
into a real openai ChatCompletion, with token counts estimated from text length.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from itertools import count
from types import SimpleNamespace
from typing import Any

from openai.types.chat import ChatCompletion

MODEL = "fake-model"
FIX_MARKER = "never repeat"  # a system prompt containing this makes the looping model behave


@dataclass
class Reply:
    content: str | None = None
    tool_calls: list[tuple[str, dict[str, Any]]] = field(default_factory=list)


Policy = Callable[[list[dict[str, Any]]], Reply]


def _call(name: str, **arguments: Any) -> Reply:
    return Reply(tool_calls=[(name, arguments)])


def _turn(messages: list[dict[str, Any]]) -> int:
    return sum(1 for m in messages if m["role"] == "assistant")


def _system_prompt(messages: list[dict[str, Any]]) -> str:
    return next((m["content"] for m in messages if m["role"] == "system"), "")


def scripted(*replies: Reply) -> Policy:
    """Play the replies in order; after the last one, keep repeating it."""
    return lambda messages: replies[min(_turn(messages), len(replies) - 1)]


SEARCH = _call("search", query="agent observability")
READ = _call("read_page", url="https://example.com/observability")
ANSWER = Reply(content="Final answer: observability for agents means recording every step.")


def research_loop(messages: list[dict[str, Any]]) -> Reply:
    """Searches again and again, unless the system prompt tells it not to repeat itself."""
    if FIX_MARKER in _system_prompt(messages).lower():
        return RESEARCH["ok"](messages)
    return [SEARCH, READ][_turn(messages)] if _turn(messages) < 2 else SEARCH


RESEARCH: dict[str, Policy] = {
    "ok": scripted(SEARCH, READ, ANSWER),
    "loop": research_loop,
    "bloat": scripted(
        SEARCH,
        _call("read_page", url="https://example.com/long-1"),
        _call("read_page", url="https://example.com/long-2"),
        _call("read_page", url="https://example.com/long-3"),
        ANSWER,
    ),
    # answers from memory without searching, as llama3.1 did on a real run
    "skip": scripted(Reply(content="Observability means monitoring an agent's behaviour.")),
}

FILES: dict[str, Policy] = {
    "ok": scripted(
        _call("list_dir"),
        _call("read_file", path="notes.txt"),
        _call("write_file", path="summary.md", content="Notes were read and summarised."),
        Reply(content="Final answer: wrote summary.md."),
    ),
    "retry": scripted(
        _call("list_dir"),
        *[_call("read_file", path="report.csv")] * 4,
        Reply(content="Final answer: I could not read report.csv."),
    ),
    # writes the tool call as text instead of making it, as llama3.1 did on a real run
    "text_call": scripted(
        Reply(
            content='The correct way to use it is: {"name": "write_file", "parameters":'
            ' {"path": "summary.md", "content": "read_file(path=\'notes.txt\')"}}'
        )
    ),
}


def _tokens(text: str) -> int:
    return max(1, len(text) // 4)


class _Completions:
    def __init__(self, policy: Policy, model: str) -> None:
        self._policy = policy
        self._model = model
        self._ids = count(1)

    def create(self, *, messages: list[dict[str, Any]], model: str | None = None, **_: Any) -> Any:
        reply = self._policy(messages)
        tool_calls = [
            {
                "id": f"call_{next(self._ids)}",
                "type": "function",
                "function": {"name": name, "arguments": json.dumps(arguments)},
            }
            for name, arguments in reply.tool_calls
        ]
        message: dict[str, Any] = {"role": "assistant", "content": reply.content}
        if tool_calls:
            message["tool_calls"] = tool_calls
        prompt_tokens = _tokens(json.dumps(messages, default=str))
        completion_tokens = _tokens(json.dumps(message))
        return ChatCompletion.model_validate(
            {
                "id": f"chatcmpl-fake-{next(self._ids)}",
                "object": "chat.completion",
                "created": 0,
                "model": model or self._model,
                "choices": [
                    {
                        "index": 0,
                        "finish_reason": "tool_calls" if tool_calls else "stop",
                        "message": message,
                    }
                ],
                "usage": {
                    "prompt_tokens": prompt_tokens,
                    "completion_tokens": completion_tokens,
                    "total_tokens": prompt_tokens + completion_tokens,
                },
            }
        )


class FakeClient:
    """Quacks like OpenAI(): client.chat.completions.create(model=..., messages=...)."""

    def __init__(self, policy: Policy, model: str = MODEL) -> None:
        self.chat = SimpleNamespace(completions=_Completions(policy, model))
