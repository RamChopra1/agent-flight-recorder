"""File-ops agent demo. Run with the fake model:  python examples/file_agent.py --fake retry

Fake scenarios: ok, retry (keeps reading a file that does not exist),
text_call (writes the tool call as text instead of making it).
The files live in an in-memory workspace, so the demo never touches your disk.
"""

from __future__ import annotations

import argparse
import os

import flightrec
from common import make_client, run_agent, tool_spec
from flightrec.fake_llm import FILES

SYSTEM_PROMPT = "You are a file assistant. Use the tools to work with files, then reply."
TASK = "Summarise notes.txt into summary.md"

WORKSPACE = {"notes.txt": "Meeting at 10. Ship the recorder. Write the README."}


@flightrec.tool
def list_dir() -> str:
    return "\n".join(sorted(WORKSPACE))


@flightrec.tool
def read_file(path: str) -> str:
    return WORKSPACE[path]


@flightrec.tool
def write_file(path: str, content: str) -> str:
    WORKSPACE[path] = content
    return f"wrote {len(content)} characters to {path}"


SPECS = [
    tool_spec("list_dir", "List the files in the workspace."),
    tool_spec("read_file", "Read a file.", path="File name"),
    tool_spec("write_file", "Write a file.", path="File name", content="File text"),
]


@flightrec.entrypoint("file-agent")
def file_agent(task: str, *, model: str | None = None, system_prompt: str | None = None):
    return run_agent(
        agent="file-agent",
        task=task,
        system_prompt=system_prompt or SYSTEM_PROMPT,
        model=model,
        client=make_client(FILES),
        tools={"list_dir": list_dir, "read_file": read_file, "write_file": write_file},
        specs=SPECS,
    )


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--fake", choices=sorted(FILES), help="use a scripted fake model")
    parser.add_argument("--task", default=TASK)
    args = parser.parse_args(argv)
    if args.fake:
        os.environ["FLIGHTREC_FAKE"] = args.fake
    print(file_agent(args.task) or "(no final answer)")


if __name__ == "__main__":
    main()
