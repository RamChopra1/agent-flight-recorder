"""Run the study: every task x model x repeat, recorded by flightrec and checked automatically.

    uv run python study/run_study.py --pilot        # 1 repeat: 60 runs, about 20 minutes
    uv run python study/run_study.py                # the rest, up to 5 repeats: 300 runs in total
    uv run python study/run_study.py --fake         # offline, scripted models, for a quick check

It is resumable: finished (task, model, repeat) rows in runs.csv are skipped, so after a crash or
a sleeping Mac just run the same command again.
"""

from __future__ import annotations

import argparse
import csv
import os
import sys
import time
from pathlib import Path
from typing import Any

sys.path[:0] = [str(Path(__file__).parent), str(Path(__file__).parents[1] / "examples")]

from agents import run_task  # noqa: E402
from tasks import TASKS, Task  # noqa: E402

import flightrec  # noqa: E402
from flightrec.config import Config  # noqa: E402
from flightrec.fake_llm import MODEL as FAKE_MODEL  # noqa: E402
from flightrec.fake_llm import FakeClient  # noqa: E402
from flightrec.store import Store  # noqa: E402

STUDY = "study-v1"
MODELS = ["llama3.1", "qwen2.5:7b", "llama3.2:3b"]
RESULTS = Path(__file__).parent / "results"
FIELDS = [
    "study", "task_id", "agent", "difficulty", "model", "repeat", "run_id", "passed", "reason",
    "status", "steps", "tool_calls", "tokens_in", "tokens_out", "seconds", "flags",
]  # fmt: skip


def done_keys(csv_path: Path) -> set[tuple[str, str, int]]:
    if not csv_path.exists():
        return set()
    with csv_path.open(newline="") as f:
        return {(r["task_id"], r["model"], int(r["repeat"])) for r in csv.DictReader(f)}


def make_client(task: Task, fake: bool, model: str = FAKE_MODEL) -> Any:
    if fake:
        return FakeClient(task.fake, model)
    from openai import OpenAI

    return OpenAI(
        base_url=os.environ.get("OPENAI_BASE_URL", "http://localhost:11434/v1"),
        api_key=os.environ.get("OPENAI_API_KEY", "ollama"),
        timeout=300,
        max_retries=1,
    )


def check_models(models: list[str]) -> None:
    """Stop early, with the fix, if Ollama is down or a model was not pulled."""
    client = make_client(TASKS[0], fake=False)
    try:
        available = {m.id for m in client.models.list()}
    except Exception as exc:
        sys.exit(f"Cannot reach the model server ({exc}). Is Ollama running? Try: ollama serve")
    missing = [m for m in models if m not in available and f"{m}:latest" not in available]
    if missing:
        sys.exit("Missing models. Run: " + " && ".join(f"ollama pull {m}" for m in missing))


def run_one(store: Store, task: Task, model: str, repeat: int, fake: bool) -> dict[str, Any]:
    metadata = {"study": STUDY, "task_id": task.id, "model": model, "repeat": repeat}
    started = time.perf_counter()
    try:
        run_id, answer, workspace = run_task(
            task, client=make_client(task, fake, model), model=model, metadata=metadata
        )
        passed, reason = task.check(answer, workspace)
    except Exception as exc:  # the run is still recorded, with status "error"
        run_id, passed, reason = None, False, f"crashed: {type(exc).__name__}: {exc}"
        latest = store.list_runs(agent=task.agent, limit=1)
        if latest and latest[0].metadata.get("task_id") == task.id:
            run_id = latest[0].id
    seconds = time.perf_counter() - started
    row: dict[str, Any] = {
        "study": STUDY, "task_id": task.id, "agent": task.agent, "difficulty": task.difficulty,
        "model": model, "repeat": repeat, "run_id": run_id, "passed": int(passed),
        "reason": reason, "seconds": round(seconds, 1),
    }  # fmt: skip
    if run_id is not None:
        store.update_metadata(run_id, {"passed": passed, "check": reason})
        run, steps = store.get_run(run_id), store.get_steps(run_id)
        row |= {
            "status": run.status if run else "",
            "steps": len(steps),
            "tool_calls": sum(1 for s in steps if s.type == "tool"),
            "tokens_in": run.tokens_in if run else 0,
            "tokens_out": run.tokens_out if run else 0,
            "flags": ";".join(sorted({f.detector for f in store.get_flags(run_id)})),
        }
    return row


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--models", nargs="+", help=f"default: {' '.join(MODELS)}")
    parser.add_argument("--repeats", type=int, default=5)
    parser.add_argument("--pilot", action="store_true", help="only repeat 1 of every task")
    parser.add_argument("--tasks", nargs="+", help="only these task ids, e.g. r01 f06")
    parser.add_argument("--fake", action="store_true", help="scripted models, no Ollama needed")
    parser.add_argument("--out", type=Path, default=RESULTS, help="folder for study.db, runs.csv")
    args = parser.parse_args(argv)

    models = args.models or ([FAKE_MODEL] if args.fake else MODELS)
    repeats = 1 if args.pilot else args.repeats
    tasks = [t for t in TASKS if not args.tasks or t.id in args.tasks]
    args.out.mkdir(parents=True, exist_ok=True)
    db, csv_path = args.out / "study.db", args.out / "runs.csv"
    flightrec.configure(Config(db_path=db))
    store = Store(db)
    if not args.fake:
        check_models(models)

    done = done_keys(csv_path)
    todo = [
        (model, repeat, task)
        for model in models  # one model at a time, so Ollama keeps it loaded
        for repeat in range(1, repeats + 1)
        for task in tasks
        if (task.id, model, repeat) not in done
    ]
    print(f"{len(todo)} runs to do ({len(done)} already in {csv_path})")
    new_file = not csv_path.exists()
    with csv_path.open("a", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        if new_file:
            writer.writeheader()
        for i, (model, repeat, task) in enumerate(todo, 1):
            row = run_one(store, task, model, repeat, args.fake)
            writer.writerow(row)
            f.flush()
            mark = "pass" if row["passed"] else "FAIL"
            flags = f" [{row.get('flags')}]" if row.get("flags") else ""
            print(
                f"[{i}/{len(todo)}] {model} {task.id} #{repeat}: {mark} {row['seconds']}s"
                f" run {row['run_id']}{flags} - {row['reason']}"
            )
    print(f"Done. Next: uv run python study/analyze.py --out {args.out}")


if __name__ == "__main__":
    main()
