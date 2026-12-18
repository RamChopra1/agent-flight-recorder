# Agent Flight Recorder

A black box for AI agents. It records every model call and tool call into a local SQLite file,
flags trouble automatically (loops, retry storms, made-up arguments, ignored errors, made-up facts),
and replays a failed run with a changed prompt or model to check that a fix works.

I tested it on 300 runs of three local models: every flag it raised was a real failure, and it
caught 43% of all failures without knowing the right answers.

| Real study runs, flagged automatically | llama3.1 wrote a placeholder instead of the file | Same task: llama3.1 (flagged) vs. qwen2.5 (passed) |
| --- | --- | --- |
| ![Run list](docs/img/viewer-runs.png) | ![One run](docs/img/viewer-run.png) | ![Compare two runs](docs/img/viewer-compare.png) |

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

## Quickstart (fake model, no network)

```bash
uv sync
export FLIGHTREC_DB=demo.db
uv run python examples/research_agent.py --fake loop
uv run flightrec runs
uv run flightrec show 1
uv run flightrec serve
```

The fake agent searches forever, so run 1 gets `loop` and `no_exit` flags. The viewer is at
http://localhost:8765. Replay the run with a prompt that tells the model not to repeat itself:

```bash
FLIGHTREC_FAKE=loop uv run flightrec replay 1 --entry examples/research_agent.py --system-prompt-file examples/fixed_prompt.txt
```

It prints each step as same, changed, added or removed, then `flags fixed: loop, no_exit`.

To use a local model instead, start Ollama, `ollama pull qwen2.5:7b`, copy `.env.example` to `.env`,
and run `uv run --env-file .env python examples/research_agent.py`. Any OpenAI-compatible server works.

## Use it in your own agent

```python
import flightrec
from openai import OpenAI

client = flightrec.instrument(OpenAI(base_url="http://localhost:11434/v1", api_key="ollama"))


@flightrec.tool
def search(query: str) -> str: ...


@flightrec.entrypoint("my-agent")
def my_agent(task: str, *, model=None, system_prompt=None):
    with flightrec.run(task, agent="my-agent") as run:
        ...
```

- Not using the OpenAI client? Call `flightrec.record_llm(...)` and `flightrec.record_tool(...)`.
- Secrets (API keys, tokens, passwords) are redacted before anything is saved.
- Recording errors are logged and never reach the agent.
- Thread pools don't copy the current run: submit work with `contextvars.copy_context().run`.
- `prices.json` is an example price table; point `FLIGHTREC_PRICES` at your own copy.

## Results: 300 runs on 3 local models

20 tasks with automatic checks ([STUDY.md](STUDY.md)) x 3 models x 5 repeats, run with Ollama on a
MacBook. Full report: [study/results/summary.md](study/results/summary.md).

| model | research tasks | file tasks | all |
| --- | --- | --- | --- |
| qwen2.5:7b | 37/50 | 24/50 | **61/100** |
| llama3.1 (8B) | 42/50 | 4/50 | **46/100** |
| llama3.2:3b | 0/50 | 5/50 | **5/100** |

![Pass rate by model](study/results/pass_rate.png)

- **Each model fails in its own way.** llama3.1 was the best researcher but almost never finished a
  file task: it wrote tool calls as text (12 runs). llama3.2:3b skipped reading and made up answers
  (24 runs flagged `ungrounded_answer`). qwen2.5:7b failed quietly: a dropped `name=` in a config
  file, the wrong items from a CSV.
- **No false alarms:** 80 of 80 flagged runs really failed. Recall was 43%, and 39% on the 240 runs
  the newer detectors were not designed from.
- **Most missed failures look like success:** a plausible wrong number, a summary missing one item.
  Tracing tells you *how* a run went; it takes an evaluation to tell you *whether it was right*.

![Failures caught by the detectors](study/results/detector_catch.png)

Limits: two small agents, default Ollama settings, 5 repeats per task. Read the numbers as
tendencies, not universal rates.

## Detectors

| Flag | Fires when |
| --- | --- |
| `loop` | the same tool with the same arguments runs 3+ times, or two calls alternate A-B-A-B |
| `retry_storm` | 3+ tool errors in a row, or the same failing call 3+ times |
| `no_exit` | the run hit the step limit, raised, or ended without a non-empty answer |
| `cost_spike` | run cost is over 3x the median of the agent's last 5+ runs, or over `FLIGHTREC_COST_CAP` |
| `slow_step` | a step takes over 5x the median for that tool or model (and over 100 ms) |
| `context_bloat` | prompt tokens grow on every call to over 4x the first call and over 1000 tokens |
| `text_tool_call` | the model wrote a tool call as text instead of making it |
| `no_tool_use` | tools were offered but the model answered without calling any |
| `ignored_error` | a tool failed and the agent carried on as if it worked |
| `placeholder_arg` | a tool got a placeholder (`[item name]`, `(contents of x)`) instead of real data |
| `ungrounded_answer` | the answer states names or 4+ digit numbers found nowhere in the task or tool results |

Detectors are pure functions over a run's steps (`src/flightrec/detectors/`), so adding one is a
function and a test. `flightrec analyze` re-checks old runs after you add one.

## CLI

```
flightrec runs [--agent NAME] [--flagged]      list runs
flightrec show RUN_ID                          steps, costs and flags of one run
flightrec flags [--run RUN_ID]                 all flags
flightrec analyze [RUN_ID ...]                 run the detectors again
flightrec flow RUN_ID | --agent NAME           Mermaid flowchart of a run, or of all runs of an agent
flightrec replay RUN_ID --entry FILE [--model M] [--system-prompt-file P] [--live-tools]
flightrec serve [--port 8765]                  web viewer + JSON API
flightrec export RUN_ID [--otlp]               OpenTelemetry spans (gen_ai.* attributes)
```

Replay answers each tool call from the recording by tool name, arguments and call number. A call
the recording doesn't have becomes a `CassetteMiss` error, or runs for real with `--live-tools`.

## Development

```bash
uv run pytest
uv run ruff check .
```

Tests run offline against a scripted fake model. To rebuild the viewer: `cd viewer && npm install && npm run build`,
then copy `viewer/dist` into `src/flightrec/static`. Design notes: [docs/design.md](docs/design.md). The job posts that inspired it: [docs/inspiration.md](docs/inspiration.md).

## How it compares

Langfuse, Arize Phoenix and LangSmith are mature tracing platforms with hosting, teams and eval
suites; this project has none of that. What it adds: failure detectors that run on every run with no
setup, and deterministic replay of a whole agent run with a step diff. It also exports OpenTelemetry
spans, so its runs can go to those tools.
