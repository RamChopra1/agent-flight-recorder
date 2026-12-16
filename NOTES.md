# Build notes

What broke while building v1, and what changed because of it.

## Things that broke

- **Package not importable after the first `uv sync`.** I ran `uv sync` before `src/flightrec`
  existed, so nothing was installed and `import flightrec` failed. Re-running `uv sync` fixed it.
- **`@flightrec.entrypoint("name")` crashed** with `'str' object has no attribute '__name__'`: the
  decorator only handled the bare form. It now accepts both `@entrypoint` and `@entrypoint("name")`.
- **Run metadata was lost.** A test caught that `finish_run` overwrote the metadata passed to
  `flightrec.run(..., metadata=...)` with an empty dict. The handle now starts from the sanitized
  metadata and only adds to it (for example the error text).
- **`no_exit` crashed on hand-recorded model calls.** `record_llm(..., response="text")` stores a
  string, and the detector assumed a dict. `Step.message` now normalises both shapes. The run itself
  was fine: a detector that raises is logged and skipped, so one bad detector cannot hide the others.
- **`context_bloat` flagged healthy runs.** The plan's rule (prompt grows on every call and ends over
  4x the first) fires on almost any multi-step agent, because history always grows and the first
  prompt is tiny. I added a floor: the last prompt must also be at least 1000 tokens.
- **Demo costs were all $0.** The agents defaulted to the model name `llama3.1`, which is free by
  design. With the fake model they now use `fake-model`, which has a small price in `prices.json`,
  so cost columns and the cost detector show real numbers in demos.
- **CLI bugs from rich:** `Table.add_row` has no `markup` argument, and printing step text containing
  `[error]` was parsed as markup. Error text is now escaped.
- **Secrets test read a missing file.** SQLite had checkpointed the WAL file away; the test now reads
  every `flightrec.db*` file that exists.
- **Tooling:** `rsync` is not installed in the build container, so static files and the final copy use
  `cp`.

## Design decisions worth knowing

- **Replay only matches what was recorded.** The fixed prompt in the demo works because the looping
  scenario starts with the same `search` and `read_page` calls a good run makes, so the cassette can
  answer them. A prompt change that makes the agent call different tools needs `--live-tools`.
- **A replay is a normal run** with `replay_of` set, so detectors run on it and the viewer lists it.
  Replays are excluded from the history that `cost_spike` and `slow_step` compare against.
- **Run ids are integers** (SQLite autoincrement) so `flightrec show 3` is typeable.
- **Recording cost:** about 1.3 ms per step on this container (one SQLite connection and commit per
  step), under the 5 ms target, measured with `@tool` calls and WAL mode.
- **Fake model:** it is a policy function over the message list (`fake_llm.py`) that returns real
  `openai` `ChatCompletion` objects, so `instrument()` is tested against the real response shape.
  Token counts are estimated as characters / 4.

## Not verified

- No real Ollama or hosted model was available here; everything ran against the fake model.
- The viewer has no automated tests; it was checked by hand with headless Chrome and Playwright.

## Handoff (2026-12-16, from the research thread)

Built: v1 per PLAN.md. 53 tests pass offline, ruff clean, viewer builds and is served by `flightrec serve`.
All 6 detectors, replay + diff, OTel export (in-memory tested), CLI, examples with fake model.
Left: Opus code review not done yet; never run against a real model (Ollama on ram's Mac);
OTLP export untested; viewer has no tests and drawers overlap in compare view; step storage keeps
full message history per LLM step (grows quadratically); the 300-run study (milestone 5).
No git repo or commits yet. Commits must be authored by ram only, no Co-Authored-By trailer.

## Review (2026-12-16, Opus pass after the handoff)

Checked: every module, the 3 "Done when" items, the viewer in headless Chrome, and OTLP export.

- **Double flags on one failure.** A call that failed 4 times got `loop` plus two `retry_storm`
  flags for the same 4 steps. A call that fails every time is now only a retry storm, and the
  "same call failed N times" flag is skipped when the error-streak flag already covers those steps.
- **OTLP sent one HTTP request per span** (SimpleSpanProcessor). Switched to a batch processor that
  flushes on shutdown: one request per run. Added a test that sends a run to a stub OTLP/HTTP
  collector and decodes the protobuf.
- **Compare view drawers overlapped.** Each side had its own drawer, both fixed to the right edge,
  and the drawer covered the right-hand run so it could not be clicked. The compare view now has one
  shared drawer, and an open drawer pushes the page left instead of covering it.
- **Run list cost grew with runs x flags** (the API and CLI filtered every flag for every run). One
  `SELECT DISTINCT run_id, detector` query now feeds both.
- **Docs:** the plan said threads inherit the current run; thread pools do not copy contextvars.
  README now shows `copy_context()`. Also noted that hand-recorded tools are not replayed and that
  `prices.json` holds example prices.

Known limits kept for v1: each llm step stores the whole message list, so storage grows with the
square of the run length; fine for the study's run sizes, worth changing (store only new messages)
if runs get long.

## First real runs (2026-12-16, ram's Mac, Ollama)

- llama3.1 (8B), research agent: called `search` once, got a link, never opened it with
  `read_page`, and answered from its own knowledge (generic, partly off-topic). No detector flags
  this; catching it needs a check that the answer uses the tool results (a grounding check), which
  is future work. (I first guessed it never searched; the recorded steps showed otherwise.) llama3.1, file agent: wrote `{"name": "write_file", "parameters": {...}}` as its reply
  instead of calling the tool, so `summary.md` was never written. Both runs ended "ok" with no flags.
- qwen2.5:7b, file agent: called `read_file` and `write_file` for real; the "summary" was a copy of
  the notes, and it read the file a second time after writing.
- What changed: two detectors, `text_tool_call` and `no_tool_use`, plus `flightrec analyze` to re-run
  detectors on runs recorded before a detector existed. Fake scenarios `skip` and `text_call`
  reproduce the two llama3.1 failures offline.

## Study pilot (2026-12-16, 60 runs on ram's Mac)

- Pass rates: qwen2.5:7b 13/20, llama3.1 8/20, llama3.2:3b 1/20. Hard tasks (two pages, or
  several file steps) failed most.
- The detectors flagged only 4 of 38 failed runs (no false flags). Reading the 34 misses showed
  patterns: answers with made-up names and numbers, placeholder text written to files, carrying on
  after "file not found", empty final answers, and JSON "calls" to tools that do not exist.
- Added `ignored_error`, `placeholder_arg`, `ungrounded_answer`; `no_exit` now counts an empty
  answer; `text_tool_call` also catches invented tools. On the same 60 runs: 21 of 38 failures
  flagged, still no false flags. These detectors were designed from these runs, so the honest test
  is the 240 new runs (repeats 2 to 5); `summary.md` reports those separately.
- What remains unflagged is mostly plain wrong answers (a wrong subtraction, a missed action item),
  which only a task-specific check can catch, plus llama3.2 writing files without reading anything
  first (a possible `blind_write` detector, not added because it needs read/write tool semantics).
