"""Research agent demo. Run with the fake model:  python examples/research_agent.py --fake loop

Fake scenarios: ok, loop (searches forever), bloat (pulls in huge pages),
skip (answers from memory without searching).
Without --fake it talks to the OpenAI-compatible endpoint in OPENAI_BASE_URL.
"""

from __future__ import annotations

import argparse
import os

import flightrec
from common import make_client, run_agent, tool_spec
from flightrec.fake_llm import RESEARCH

SYSTEM_PROMPT = "You are a research agent. Use the tools to find the answer, then reply."
TASK = "What does observability mean for AI agents?"

PAGES = {
    "https://example.com/observability": "Observability means recording every step an agent takes."
}


@flightrec.tool
def search(query: str) -> str:
    return f"1. https://example.com/observability - results for {query!r}"


@flightrec.tool
def read_page(url: str) -> str:
    if "long" in url:
        return "Lorem ipsum dolor sit amet. " * 400
    return PAGES.get(url, "404 not found")


SPECS = [
    tool_spec("search", "Search the web.", query="Search terms"),
    tool_spec("read_page", "Read a web page.", url="Page URL"),
]


@flightrec.entrypoint("research-agent")
def research_agent(task: str, *, model: str | None = None, system_prompt: str | None = None):
    return run_agent(
        agent="research-agent",
        task=task,
        system_prompt=system_prompt or SYSTEM_PROMPT,
        model=model,
        client=make_client(RESEARCH),
        tools={"search": search, "read_page": read_page},
        specs=SPECS,
    )


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--fake", choices=sorted(RESEARCH), help="use a scripted fake model")
    parser.add_argument("--task", default=TASK)
    args = parser.parse_args(argv)
    if args.fake:
        os.environ["FLIGHTREC_FAKE"] = args.fake
    print(research_agent(args.task) or "(no final answer)")


if __name__ == "__main__":
    main()
