"""Every study task is solvable by its fake model, and its check can tell right from wrong."""

from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / "study"))
import tasks  # noqa: E402

MAX_TURNS = 12


def _search(query: str, pages: dict[str, tasks.Page]) -> list[str]:
    words = {w for w in re.findall(r"[a-z0-9]+", query.lower()) if len(w) > 2}
    scored = []
    for url, page in pages.items():
        hay = set(re.findall(r"[a-z0-9]+", f"{page.title} {page.text}".lower()))
        if words & hay:
            scored.append((len(words & hay), url))
    scored.sort(key=lambda item: -item[0])
    return [url for _, url in scored[:3]]


def simulate(task: tasks.Task) -> tuple[str | None, dict[str, str], list[str], list[str]]:
    """Run the task's fake policy. Returns answer, workspace, urls read, urls ever searched."""
    files = dict(task.files)
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": "You are an agent."},
        {"role": "user", "content": task.prompt},
    ]
    read_urls: list[str] = []
    found_urls: list[str] = []
    for _ in range(MAX_TURNS):
        reply = task.fake(messages)
        if not reply.tool_calls:
            return reply.content, files, read_urls, found_urls
        calls = [{"function": {"name": n, "arguments": a}} for n, a in reply.tool_calls]
        messages.append({"role": "assistant", "content": None, "tool_calls": calls})
        for name, args in reply.tool_calls:
            if name == "search":
                urls = _search(args["query"], task.pages)
                found_urls += urls
                result = "\n".join(
                    f"{i}. {u} - {task.pages[u].title}" for i, u in enumerate(urls, 1)
                )
                result = result or "no results"
            elif name == "read_page":
                read_urls.append(args["url"])
                page = task.pages.get(args["url"])
                result = page.text if page else "404 not found"
            elif name == "list_dir":
                result = "\n".join(sorted(files))
            elif name == "read_file":
                try:
                    result = files[args["path"]]
                except KeyError as exc:
                    result = f"Error: {exc!r}"
            elif name == "write_file":
                files[args["path"]] = args["content"]
                result = f"wrote {len(args['content'])} characters to {args['path']}"
            else:
                raise AssertionError(f"unknown tool {name}")
            messages.append({"role": "tool", "content": result})
    raise AssertionError("fake policy did not finish")


IDS = [t.id for t in tasks.TASKS]


@pytest.mark.parametrize("task_id", IDS)
def test_fake_solves_task(task_id: str) -> None:
    task = tasks.get(task_id)
    answer, files, read_urls, found_urls = simulate(task)
    ok, reason = task.check(answer, files)
    assert ok, reason
    for url in read_urls:
        assert url in tasks.PAGES
        assert url in found_urls, f"{url} was never in a search result"


@pytest.mark.parametrize("task_id", IDS)
def test_check_rejects_wrong_runs(task_id: str) -> None:
    task = tasks.get(task_id)
    ok, reason = task.check(None, dict(task.files))
    assert not ok and reason
    ok, _ = task.check("I don't know", dict(task.files))
    assert not ok


def test_task_set_shape() -> None:
    research = [t for t in tasks.TASKS if t.agent == "research-agent"]
    file_tasks = [t for t in tasks.TASKS if t.agent == "file-agent"]
    assert len(research) == 10 and len(file_tasks) == 10
    assert len(set(IDS)) == 20
    assert [f"r{i:02d}" for i in range(1, 11)] + [f"f{i:02d}" for i in range(1, 11)] == IDS
    assert all(t.pages is tasks.PAGES for t in research)
    assert all(t.files for t in file_tasks)
    assert {t.difficulty for t in tasks.TASKS} == {"easy", "medium", "hard"}


def test_checks_are_strict_but_flexible() -> None:
    teth = tasks.get("r02")
    assert teth.check("about 3420 km", {})[0]
    assert not teth.check("about 3,000 km", {})[0]
    years = tasks.get("r07")
    assert years.check("Twelve years.", {})[0]
    assert not years.check("It was in 2012.", {})[0]
    missing = tasks.get("f06")
    assert not missing.check("report.txt not found", {**missing.files, "report_summary.md": "x"})[0]
