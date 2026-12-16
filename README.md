# Agent Flight Recorder

A black box for AI agents. It records every model call and tool call of an agent run into a local
SQLite file, flags trouble automatically (loops, cost spikes, retry storms, runs that never finish),
and replays a failed run against a changed prompt or model so you can check that a fix works.

## Why

Agents fail in boring, repeatable ways: they call the same tool forever, retry a broken call, or
quietly burn tokens until a step limit stops them. Tracing tools show you the trace if you go and
look. This project looks for you, and then lets you re-run the failure cheaply: tool results are
answered from the recording, so a replay needs no live tools and only pays for the model.

## Install

```bash
uv sync                       # Python 3.11+
cp .env.example .env          # optional, see the variables inside
```

The viewer is already built into `src/flightrec/static`. To rebuild it after changing `viewer/`:

```bash
cd viewer && npm install && npm run build && cd ..
cp -r viewer/dist/. src/flightrec/static/
```

## Quickstart: fake model (no network, no key)

```bash
export FLIGHTREC_DB=demo.db
uv run python examples/research_agent.py --fake loop   # an agent that searches forever
uv run flightrec runs                                   # run 1 has loop and no_exit flags
uv run flightrec show 1                                 # steps, with flagged ones marked
uv run flightrec serve                                  # viewer at http://localhost:8765
```

Replay the failed run with a prompt that tells the model not to repeat itself:

```bash
FLIGHTREC_FAKE=loop uv run flightrec replay 1 \
  --entry examples/research_agent.py \
  --system-prompt-file examples/fixed_prompt.txt
```

The output lists each step as same, changed, added or removed, then `flags fixed: loop, no_exit`.
The scripted fake model behaves badly unless its system prompt contains "never repeat", which is how
the demo shows a prompt fix. Other fake scenarios: `--fake ok`, `--fake bloat` (context growth) for the
research agent, and `file_agent.py --fake ok|retry` (retry storm).

## Quickstart: local model (Ollama)

```bash
ollama pull llama3.1
ollama serve &                                   # serves http://localhost:11434/v1
uv run --env-file .env python examples/research_agent.py
```

`.env` sets `OPENAI_BASE_URL`, `OPENAI_API_KEY` and `FLIGHTREC_MODEL`; any OpenAI-compatible server
(LM Studio, vLLM, a hosted API) works the same way. Local models cost $0 because they are not in the
price table. Note: the demo agents were tested against the scripted fake model only, not against a real
Ollama server.

## Using it in your own agent

```python
import flightrec
from openai import OpenAI

client = flightrec.instrument(OpenAI(base_url="http://localhost:11434/v1", api_key="ollama"))


@flightrec.tool
def search(query: str) -> str: ...


@flightrec.entrypoint("my-agent")  # lets `flightrec replay` call the agent again
def my_agent(task: str, *, model=None, system_prompt=None):
    with flightrec.run(task, agent="my-agent") as run:
        ...  # model calls and @tool calls are recorded
        if out_of_steps:
            run.set_status("step_limit")  # feeds the no_exit detector
```

- Not using the OpenAI client? Call `flightrec.record_llm(...)` and `flightrec.record_tool(...)` by hand.
- Outside a `flightrec.run()` block everything passes through unrecorded.
- Recording errors are logged and swallowed; they never reach the agent.
- Secrets are redacted before storage: keys such as `api_key`, `Authorization`, `password`, and
  values that look like API keys or bearer tokens.
- For replay, an entrypoint is called as `fn(task, model=..., system_prompt=...)` where `task` is the
  original run name, and it must open its own `flightrec.run()`. Replay answers tools that use
  `@flightrec.tool`; tools recorded by hand with `record_tool` run live during a replay.
- Threads: `asyncio` tasks see the current run, but a plain thread pool does not copy it. Submit
  work with `ctx = contextvars.copy_context()` and `pool.submit(ctx.run, fn, *args)` so tool calls in
  worker threads land in the right run.
- `prices.json` is an example table (USD per million tokens). Check current prices for the models you
  use and point `FLIGHTREC_PRICES` at your own copy.

## Results: 300 agent runs on 3 local models

20 tasks with automatic checks ([STUDY.md](STUDY.md)) x 3 models x 5 repeats, run with Ollama on a
MacBook (M5, 32 GB). Full report: [study/results/summary.md](study/results/summary.md).

| model | research tasks | file tasks | all |
| --- | --- | --- | --- |
| qwen2.5:7b | 37/50 | 24/50 | **61/100** |
| llama3.1 (8B) | 42/50 | 4/50 | **46/100** |
| llama3.2:3b | 0/50 | 5/50 | **5/100** |

![Pass rate by model](study/results/pass_rate.png)

What the runs showed:

- **Each model fails in its own way.** llama3.1 was the best researcher but almost never finished a
  file task: it wrote tool calls as text (12 runs) or wrote placeholders such as
  `read_file(path="a.txt")` into files. llama3.2:3b searched, skipped reading, and made up answers
  (24 runs flagged `ungrounded_answer`). qwen2.5:7b failed more quietly: empty answers, a dropped
  `name=` in a config file, the wrong items from a CSV.
- **Five tasks no model ever passed**: counting words in a short poem, fixing one typo without
  damaging the rest of a config file, copying a file exactly, filtering a CSV by a number, and
  saying "that file does not exist" instead of inventing a summary of it.
- **The detectors never raised a false alarm** (80 of 80 flagged runs really failed) but flagged
  only 43% of failures; 39% on the 240 runs that the newer detectors were not designed from. The
  pilot drove the detector count from 6 to 9 and recall on the pilot from 4/38 to 21/38.
- **Most unflagged failures look like success**: a plausible wrong number, a summary missing one
  item. Nothing in the trace looks odd, so only a task-specific check catches them. Tracing tells
  you *how* a run went; it takes an evaluation to tell you *whether it was right*.

![Failures caught by the detectors](study/results/detector_catch.png)

Limits: two small home-made agents, Ollama default settings, 5 repeats per task, and made-up facts
in the research tasks. Read the numbers as tendencies, not universal rates.

## How it fits together

```mermaid
flowchart LR
    agent["your agent"] -->|model calls| inst["instrument(client)"]
    agent -->|tool calls| tool["@flightrec.tool"]
    inst --> rec["recorder"]
    tool --> rec
    rec --> db[("SQLite: runs, steps, flags")]
    db --> det["detectors"] --> db
    db --> cli["CLI"]
    db --> api["JSON API"] --> viewer["React viewer"]
    db --> flow["flow charts (Mermaid)"]
    db --> otel["OpenTelemetry export"]
    db --> replay["replay with recorded tool results"] --> db
```

## Flow charts

`flightrec flow RUN_ID` prints a Mermaid flowchart of one run (GitHub draws these in Markdown),
with flagged steps in red. `flightrec flow --agent NAME` merges every run of an agent into one map,
with counts on the arrows, to show what the agent usually does next. Paste the output into any
`.md` file on GitHub.

## Study

[STUDY.md](STUDY.md) runs 20 checked tasks x 3 local models x 5 repeats (300 runs) to measure how
often each model fails and how many failures the detectors catch.
`uv run python study/run_study.py --pilot` then `uv run python study/analyze.py`.

## Detectors

| Flag | Fires when |
| --- | --- |
| `loop` | the same tool with the same arguments runs 3+ times, or two calls alternate A-B-A-B |
| `cost_spike` | run cost is over 3x the median of that agent's last runs (needs 5 runs), or over `FLIGHTREC_COST_CAP` |
| `retry_storm` | 3+ tool errors in a row, or the same failing call 3+ times |
| `no_exit` | the run hit the step limit, raised, or did not end with a final (non-empty) answer |
| `slow_step` | a step takes over 5x the agent's median for that tool or model (and over 100 ms) |
| `context_bloat` | prompt tokens grow on every model call to over 4x the first call and over 1000 tokens |
| `text_tool_call` | the model wrote a tool call as text (`{"name": "write_file", ...}` or `read_file(path=...)`) instead of making it |
| `no_tool_use` | tools were offered but the model answered without calling any of them |
| `ignored_error` | a tool failed and the agent went on to call other tools anyway (e.g. summarised a file it could not read) |
| `placeholder_arg` | a tool got a placeholder (`[item name]`, `(contents of x)`) or an unevaluated call (`read_file(...)`) instead of real data |
| `ungrounded_answer` | the answer states names or 4+ digit numbers found nowhere in the task or the tool results |

`text_tool_call` came from a real run: on Ollama, llama3.1 wrote a `write_file` call as text on the
file task, so the file was never written, and the run still ended "ok". `no_tool_use` covers the
related case of a model that ignores its tools entirely.
qwen2.5:7b did the same file task correctly (read, then write). Try them offline with
`research_agent.py --fake skip` and `file_agent.py --fake text_call`.

Each flag stores a severity, a message and the ids of the steps that triggered it. Detectors are pure
functions over a list of steps (`src/flightrec/detectors/`), so adding one is a function and a test.

## CLI

```
flightrec runs [--agent NAME] [--flagged]      list runs
flightrec show RUN_ID                          steps, costs and flags of one run
flightrec flags [--run RUN_ID]                 all flags
flightrec analyze [RUN_ID ...]                 run the detectors again (all runs if none given)
flightrec flow RUN_ID | --agent NAME           Mermaid flowchart of a run, or of all runs of an agent
flightrec replay RUN_ID --entry FILE_OR_MODULE [--model M] [--system-prompt-file P] [--live-tools]
flightrec serve [--port 8765]                  web viewer + JSON API
flightrec export RUN_ID [--otlp]               OpenTelemetry spans: JSON to stdout, or OTLP/HTTP
```

All commands take `--db PATH` (default `$FLIGHTREC_DB`, else `flightrec.db`). `--otlp` needs
`pip install 'flightrec[otlp]'` and the standard `OTEL_EXPORTER_OTLP_*` variables. Spans use the
`gen_ai.*` attributes (`gen_ai.operation.name`, `gen_ai.request.model`, `gen_ai.usage.input_tokens`,
`gen_ai.tool.name`, and so on).

Replay answers a tool call from the recording when the tool name, arguments and occurrence number
match. If the changed agent makes a call the recording does not have, replay records a clear
`CassetteMiss` error for that step, or runs the tool for real with `--live-tools`.

Prices live in `src/flightrec/prices.json` (USD per million tokens); point `FLIGHTREC_PRICES` at your
own file to change them.

## Development

```bash
uv run pytest          # offline, uses the fake model
uv run ruff check .
cd viewer && npm run dev   # Vite dev server, proxies /api to a running `flightrec serve`
```

## How it compares

Langfuse, Arize Phoenix and LangSmith are mature tracing platforms. If you need hosted storage,
teams, auth, prompt management, datasets, evaluation suites or an SDK for every framework, use them;
this project has none of that. What it does differently:

- It runs detectors on every run and stores the flags with evidence. Others can alert on metrics you
  configure; here the loop, retry and no-exit checks work out of the box.
- It has deterministic replay with a step diff and a "flags fixed" summary. Phoenix and Langfuse let
  you re-run a prompt in a playground; they do not replay a whole agent run with recorded tool results.
- It is one `pip install`, one SQLite file and no server to operate.

What it lacks: streaming and async clients (v1), multi-user access, a query language, sampling, and
years of polish. It also exports OpenTelemetry spans, so you can send its runs to Phoenix or Langfuse.
