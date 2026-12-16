# Agent Flight Recorder: plan

A black box for AI agents. It records every step of an agent run, flags trouble on its own
(loops, cost spikes, retry storms, runs that never finish), and replays a failed run against a
changed prompt or model to check the fix.

## Why (evidence)

- Honeycomb LLM observability: surface "cost, token usage, errors, and anomalies"; OpenTelemetry a plus.
- Cekura (YC): "real-time monitoring systems that catch failures before users do".
- ShyftLabs (Toronto): "Improve the observability and traceability of agent decisions, tool calls".
- Interview guides: agent rounds ask about looping on a tool call, capping spend, replaying failed cases.
- 34-post count on LinkedIn: observability in 47% of agent job posts.

Honest positioning: tracing tools exist (Langfuse, Arize Phoenix, LangSmith). This project's value is
automatic failure detection + deterministic replay + a published study of real failures.

## 1. Requirements

Functional
- R1 Record a run: every model call (messages in, response out, model, tokens in/out, latency, cost)
  and every tool call (name, arguments, result, error, latency) as ordered steps under one run id.
- R2 Work with any OpenAI-compatible client with one line of setup; also allow manual
  `record_tool` / `record_llm` calls for agents that use other clients.
- R3 Store runs locally in SQLite; export spans in OpenTelemetry format (OTLP optional, off by default).
- R4 Detect problems automatically after each run (see detectors) and store the flags with evidence.
- R5 Replay a recorded run: re-run the agent with tool calls answered from the recording
  (so replay is cheap and repeatable), using a new prompt and/or model; show a step-by-step diff.
- R6 Show runs in a web viewer: run list, timeline per run, step details, flags, cost per step.
- R7 CLI for everything the viewer shows.
- R8 Cost from a price table (per model, per million tokens, input/output), editable JSON; local
  models cost 0.

Non-functional
- N1 Recording overhead < 5 ms per step (excluding disk flush).
- N2 Recording must never crash the agent: recorder errors are logged and swallowed.
- N3 Works fully offline with the scripted fake model; tests need no network.
- N4 Secrets never stored: redact `api_key`, `Authorization`, and values matching key patterns.
- N5 Python 3.11+, single `pip install`; viewer is built static files served by the same package.

## 2. Features (v1)

1. `flightrec.instrument(client)` wraps an OpenAI-compatible client's `chat.completions.create`.
2. `with flightrec.run("task name", agent="my-agent", metadata={...}) as run:` groups steps.
3. `@flightrec.tool` decorator records tool calls (args, result, error, time).
4. Detectors (each returns flags with severity and the step ids as evidence):
   - **loop**: same tool with same arguments >= 3 times in a run, or an A-B-A-B cycle of >= 4 steps.
   - **cost_spike**: run cost > 3x the median of that agent's previous runs (needs >= 5 runs), or
     over an absolute cap set in config.
   - **retry_storm**: >= 3 tool errors in a row, or the same failing call retried >= 3 times.
   - **no_exit**: run ended at the step limit, by exception, or without a final answer.
   - **slow_step**: a step slower than 5x the agent's median for that step type.
   - **context_bloat**: prompt tokens grow on every model call and end > 4x the first call.
5. Replay: `flightrec replay <run_id> --model X --system-prompt-file p.txt` re-runs the agent
   entrypoint (registered with `@flightrec.entrypoint`) with a ToolCassette that returns recorded
   results in order for matching (tool, args); unmatched calls either run live (`--live-tools`) or
   fail clearly. Output: new run linked to the original + diff (steps added/removed/changed,
   flags fixed/new, cost and token change).
6. CLI: `flightrec runs`, `flightrec show <id>`, `flightrec flags`, `flightrec replay`,
   `flightrec serve` (viewer at localhost:8765), `flightrec export <id> --otlp`.
7. Viewer: run list (filters: agent, flagged only), run timeline (bars sized by time, coloured by
   step type, flagged steps marked), step drawer (full messages, args, results), cost and token
   totals, replay comparison view (two runs side by side).
8. Demo agents in `examples/`: a research agent and a file-ops agent, each runnable with the fake
   model (scripted to show each failure) and with a real local model.

Out of scope for v1: hosted service, auth, multi-user, streaming responses (record final only),
async clients (v1.1).

## 3. Design (how it works)

```
agent code ──> instrumented client / @tool ──> Recorder ──> SQLite (runs, steps, flags)
                                                   │              │
                                                   └─ OTel spans ─┘ (optional OTLP export)
after run end ──> Detectors ──> flags table
CLI / FastAPI JSON API ──> React viewer
replay: entrypoint(new prompt/model) + ToolCassette(recorded results) ──> new run ──> diff
```

Package layout
```
agent-flight-recorder/
  pyproject.toml  README.md  STUDY.md  LICENSE  .env.example  docs/design.md
  src/flightrec/
    __init__.py        public API: instrument, run, tool, entrypoint
    recorder.py        Run context (contextvars), step capture, redaction
    instrument.py      OpenAI-compatible client wrapper
    store.py           SQLite schema + queries
    pricing.py         price table load + cost calc (prices.json)
    detectors/         loop.py cost.py retry.py exit.py slow.py bloat.py  base.py (registry)
    replay.py          ToolCassette, entrypoint registry, diff
    otel.py            span conversion (gen_ai.* attributes)
    server.py          FastAPI: /api/runs, /api/runs/{id}, /api/flags, /api/compare
    cli.py             typer CLI
    fake_llm.py        scripted fake OpenAI-compatible client for tests/demos
    static/            built viewer (copied from viewer/dist)
  viewer/              Vite + React + TS source
  examples/            research_agent.py, file_agent.py
  tests/               unit tests per module + end-to-end with fake_llm
```

Data model (SQLite)
- runs(id, name, agent, started_at, ended_at, status, total_cost, tokens_in, tokens_out, metadata_json, replay_of)
- steps(id, run_id, idx, type['llm'|'tool'], name, started_at, duration_ms, input_json, output_json,
  error, model, tokens_in, tokens_out, cost)
- flags(id, run_id, detector, severity, message, step_ids_json)

Key choices
- contextvars for the current run, so nested calls and asyncio tasks attach to the right run
  (thread pools need `contextvars.copy_context()`, see README).
- Detectors are pure functions over a list of steps: easy to test, easy to add.
- Replay matches tool calls by (name, canonical JSON of args, occurrence number).

## 4. Milestones

1. Recorder + store + fake LLM + tests.
2. Detectors + CLI.
3. API + viewer.
4. Replay + diff.
5. Study (on a Mac): run 3 open-source agents ~300 times with a local model, publish
   "what went wrong in 300 agent runs".

## 5. Done when

- `uv run pytest` passes offline; ruff clean.
- `examples/research_agent.py --fake loop` produces a run with a `loop` flag, visible in the viewer.
- Replay of that run with the fixed prompt shows the flag removed in the diff.
