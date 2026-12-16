# Study plan: what goes wrong in 300 agent runs

Status: done (2026-12-16). 300 runs on ram's Mac; results in the README and study/results/.

## Question

When small local models run tool-using agents, **how often does each kind of failure happen, and how
many of those failures does the flight recorder catch on its own?**

Two results come out of one study:

1. **Model results:** success rate and failure types per model (for example "llama3.1 wrote tool calls
   as text in N% of file tasks").
2. **Tool results:** how good the detectors are. Of the runs that really failed, how many got a
   flag (recall)? Of the runs that got a flag, how many really failed (precision)? Every failure the
   detectors miss is a candidate for a new detector, as `text_tool_call` was.

## Design

| | Choice | Why |
| --- | --- | --- |
| Agents | `research-agent`, `file-agent` (the two in `examples/`) | Already instrumented; no adapters to write. Open-source agents can be a second round. |
| Models | `llama3.1` (8B), `qwen2.5:7b`, `llama3.2:3b` | Two families, and a small model that should fail more often. All run on the M5 32 GB, one at a time. |
| Tasks | 10 per agent, 20 in total | Enough variety that one odd task does not decide the result. |
| Repeats | 5 per task and model | Models are random; repeats show how consistent each one is. |
| Total | 2 agents x 10 tasks x 3 models x 5 repeats = **300 runs** | About 2 hours on the Mac at 10 to 30 s per run. |

### Tasks that can be checked automatically

Every task has a pass/fail check written in code, so nobody has to judge 300 answers by hand.

- **Research tasks** use a small offline "web" of pages with made-up facts (for example "The Kestrel
  protocol was published in 2031 by the Varn Institute"). The model cannot know these from training,
  so a correct answer proves it read the page. Pass = the answer contains the fact.
  This also makes run 3's failure (searched, never read the page, answered from memory) measurable.
- **File tasks** run in the in-memory workspace. Pass = the right file exists with the right content
  (for example `summary.md` mentions all three action items, `todo.md` lists only open items).
- Tasks range from easy (one tool call) to harder (3 to 5 calls, a missing file, two pages to combine),
  so we see where each model breaks.

### What gets recorded per run

All steps go to the flight recorder as usual. On top of that, each run gets metadata:
`study`, `task_id`, `model`, `repeat`, `passed`, `check_reason`. The runner also writes one row per
run to `study/results/runs.csv`.

## Features to build

1. `study/tasks.py`: the 20 tasks, the offline web pages and file workspaces, and one check per task.
2. `study/run_study.py`: runs every (task, model, repeat). It is **resumable**: if the Mac sleeps or
   Ollama crashes, rerunning skips finished runs. Options: `--models`, `--repeats`, `--pilot`
   (1 repeat, for a quick check).
3. `study/analyze.py`: reads the database and the CSV and writes `study/results/summary.md` with:
   - pass rate per model and per agent
   - flag counts per detector per model
   - detector recall and precision against the pass/fail checks
   - a list of **failed runs with no flag** (the misses), with links (`flightrec show <id>`)
   - 2 or 3 charts as PNG (pass rate by model; failure types by model)
4. Fake-model scenarios for the new tasks, so the runner and analysis are tested offline in CI.
5. **Flow charts** (`flightrec flow`): Mermaid diagrams, which GitHub draws inside Markdown.
   `flightrec flow 12` draws one run step by step, flagged steps in red. `flightrec flow --agent
   file-agent` merges many runs into one map with counts on the arrows ("what usually happens
   next"). `summary.md` includes one merged map per agent and model, so the README shows at a
   glance how llama and qwen behave differently.
6. Candidate new detector after the pilot: `ungrounded_answer`, for an answer that shares almost
   nothing with what the tools returned. Built only if the pilot shows the failure is common.

## How it runs (ram, on the Mac)

```bash
git pull
uv sync
ollama pull llama3.1
ollama pull qwen2.5:7b
ollama pull llama3.2:3b
uv run python study/run_study.py --pilot
uv run python study/analyze.py
uv run python study/run_study.py
uv run python study/analyze.py
```

1. **Pilot:** 20 tasks x 3 models x 1 repeat = 60 runs, about 20 minutes. Check that the tasks
   and checks make sense, fix anything broken.
2. **Full run:** the remaining 240 runs, about 1.5 to 2 hours. Keep the Mac awake and plugged in
   (`caffeinate -i uv run python study/run_study.py`). Do not run it at the same time as another
   benchmark that uses Ollama (such as the MCP memory server's): both would slow down and the
   timing numbers would be wrong. Results go to `study/results/` (`runs.csv`, `study.db`,
   `summary.md`, charts).
3. **Hand check (about 30 minutes, ram):** look at 30 random runs in the viewer and agree or disagree
   with the automatic pass/fail. This tells us how far to trust the checks.
4. **Write-up:** results section in the README, charts, and a LinkedIn post.

## Done when

- `uv run pytest` passes offline, including a fake-model mini study (2 tasks x 1 model x 2 repeats).
- The pilot runs on the Mac with no crashes.
- `summary.md` has the tables, the charts and the list of missed failures for all 300 runs.
- The README has a "Results" section with real numbers.

## Limits to state honestly in the write-up

- Two small home-made agents, not production agents; results show tendencies, not universal rates.
- Models run with Ollama's default settings; other settings could change the numbers.
- The made-up facts keep the test fair but make the research tasks less natural.
- 5 repeats per task is small; the write-up reports counts, not over-precise percentages.
