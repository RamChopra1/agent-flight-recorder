"""The two study agents, with tools bound to one task's offline web or workspace."""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

from tasks import Task

import flightrec
from common import run_agent, tool_spec

RESEARCH_PROMPT = (
    "You are a research agent. Use the search and read_page tools to find the answer in the"
    " pages, then reply with a short final answer."
)
FILE_PROMPT = (
    "You are a file assistant. Use the tools to work with the files in the workspace, then reply"
    " with a short final answer."
)
MAX_STEPS = 10

RESEARCH_SPECS = [
    tool_spec("search", "Search the web. Returns up to 3 result URLs.", query="Search terms"),
    tool_spec("read_page", "Read a web page.", url="Page URL"),
]
FILE_SPECS = [
    tool_spec("list_dir", "List the files in the workspace."),
    tool_spec("read_file", "Read a file.", path="File name"),
    tool_spec("write_file", "Write a file.", path="File name", content="File text"),
]


def _words(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", text.lower()))


def research_tools(task: Task) -> dict[str, Callable[..., str]]:
    pages = task.pages

    @flightrec.tool
    def search(query: str) -> str:
        wanted = {w for w in _words(query) if len(w) > 2}
        scored = []
        for url, page in pages.items():
            hits = len(wanted & _words(f"{page.title} {page.text}"))
            if hits:
                scored.append((hits, url))
        scored.sort(key=lambda item: -item[0])  # stable: ties keep page order
        top = [f"{i}. {url} - {pages[url].title}" for i, (_, url) in enumerate(scored[:3], 1)]
        return "\n".join(top) or "no results"

    @flightrec.tool
    def read_page(url: str) -> str:
        page = pages.get(url)
        return page.text if page else "404 not found"

    return {"search": search, "read_page": read_page}


def file_tools(workspace: dict[str, str]) -> dict[str, Callable[..., str]]:
    @flightrec.tool
    def list_dir() -> str:
        return "\n".join(sorted(workspace))

    @flightrec.tool
    def read_file(path: str) -> str:
        return workspace[path]

    @flightrec.tool
    def write_file(path: str, content: str) -> str:
        workspace[path] = content
        return f"wrote {len(content)} characters to {path}"

    return {"list_dir": list_dir, "read_file": read_file, "write_file": write_file}


def run_task(
    task: Task, *, client: Any, model: str, metadata: dict[str, Any]
) -> tuple[int | None, str | None, dict[str, str]]:
    """Run one task once. Returns the run id, the final answer and the workspace afterwards."""
    workspace = dict(task.files)
    if task.agent == "research-agent":
        tools, specs, prompt = research_tools(task), RESEARCH_SPECS, RESEARCH_PROMPT
    else:
        tools, specs, prompt = file_tools(workspace), FILE_SPECS, FILE_PROMPT
    run_ids: list[int | None] = []
    answer = run_agent(
        agent=task.agent,
        task=task.prompt,
        system_prompt=prompt,
        model=model,
        client=client,
        tools=tools,
        specs=specs,
        metadata=metadata,
        max_steps=MAX_STEPS,
        on_run=lambda run: run_ids.append(run.id),
    )
    return (run_ids[0] if run_ids else None), answer, workspace
