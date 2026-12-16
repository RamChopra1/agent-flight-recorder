"""Turn the study's runs into a report: tables, flow diagrams and charts.

    uv run python study/analyze.py                   # writes study/results/summary.md (+ PNGs)
    uv run python study/analyze.py --redetect        # first re-run today's detectors on every run

Reads runs.csv (one row per run, with the pass/fail check) and study.db (every recorded step).
Charts need matplotlib (`uv sync --group study`); without it the report is written without them.
"""

from __future__ import annotations

import argparse
import csv
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from flightrec.flow import fenced, run_flow, transition_flow  # noqa: E402
from flightrec.store import Store  # noqa: E402

RESULTS = Path(__file__).parent / "results"
SERIES = ["#257de0", "#f47230", "#00b894"]  # categorical slots 1-3, validated light palette
DIFFICULTIES = ("easy", "medium", "hard")
INK, MUTED, GRID = "#1f2328", "#59636e", "#e6e8eb"


def load_rows(csv_path: Path) -> list[dict[str, str]]:
    with csv_path.open(newline="") as f:
        return list(csv.DictReader(f))


def pct(part: int, whole: int) -> str:
    return f"{part}/{whole} ({100 * part / whole:.0f}%)" if whole else "-"


def rate(rows: list[dict[str, str]], **match: str) -> str:
    """Pass rate of the rows whose columns equal the given values, e.g. model="qwen2.5:7b"."""
    mine = [r for r in rows if all(r[k] == v for k, v in match.items())]
    return pct(sum(r["passed"] == "1" for r in mine), len(mine))


def table(header: list[str], rows: list[list[str]]) -> str:
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    lines += ["| " + " | ".join(str(c) for c in row) + " |" for row in rows]
    return "\n".join(lines)


def detector_quality(rows: list[dict[str, str]]) -> dict[str, int]:
    """Compare 'has a flag' with the automatic check: did the detectors notice the failures?"""
    q = Counter()
    for r in rows:
        failed, flagged = r["passed"] != "1", bool(r["flags"])
        q[("failed" if failed else "passed") + ("_flagged" if flagged else "_quiet")] += 1
    return q


def charts(rows: list[dict[str, str]], models: list[str], out: Path) -> list[str]:
    try:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        print("matplotlib not installed: skipping charts (uv sync --group study)")
        return []
    plt.rcParams.update(
        {
            "font.size": 11,
            "axes.edgecolor": GRID,
            "axes.labelcolor": MUTED,
            "xtick.color": MUTED,
            "ytick.color": MUTED,
            "axes.spines.top": False,
            "axes.spines.right": False,
        }
    )
    files = []

    # 1. pass rate by agent, one bar per model
    agents = sorted({r["agent"] for r in rows})
    fig, ax = plt.subplots(figsize=(7.5, 4))
    width = 0.8 / len(models)
    for i, model in enumerate(models):
        rates = []
        for agent in agents:
            mine = [r for r in rows if r["model"] == model and r["agent"] == agent]
            rates.append(100 * sum(r["passed"] == "1" for r in mine) / len(mine) if mine else 0)
        xs = [a + (i - (len(models) - 1) / 2) * width for a in range(len(agents))]
        bars = ax.bar(xs, rates, width - 0.03, color=SERIES[i % 3], label=model)
        ax.bar_label(bars, labels=[f"{v:.0f}%" for v in rates], padding=3, color=INK, fontsize=9)
    ax.set_xticks(range(len(agents)), agents)
    ax.set_ylim(0, 110)
    ax.set_ylabel("tasks passed (%)")
    ax.yaxis.grid(True, color=GRID)
    ax.set_axisbelow(True)
    ax.legend(frameon=False, loc="upper center", ncols=len(models), bbox_to_anchor=(0.5, 1.12))
    ax.set_title("Pass rate by model", color=INK, loc="left", pad=28)
    fig.tight_layout()
    fig.savefig(out / "pass_rate.png", dpi=160)
    files.append("pass_rate.png")
    plt.close(fig)

    # 2. of the failed runs, how many did the detectors flag?
    caught, missed = [], []
    for model in models:
        failed = [r for r in rows if r["model"] == model and r["passed"] != "1"]
        caught.append(sum(bool(r["flags"]) for r in failed))
        missed.append(sum(not r["flags"] for r in failed))
    fig, ax = plt.subplots(figsize=(7.5, 1.4 + 0.7 * len(models)))
    ys = range(len(models))
    ax.barh(ys, caught, 0.6, color=SERIES[0], label="flagged by a detector")
    ax.barh(ys, missed, 0.6, left=caught, color=SERIES[1], label="missed (no flag)")
    for y, c, m in zip(ys, caught, missed, strict=True):
        label = f"{c} of {c + m} caught" if c + m else "no failures"
        ax.text(c + m + 0.3, y, label, va="center", color=INK, fontsize=9)
    ax.set_yticks(list(ys), models)
    ax.invert_yaxis()
    ax.set_xlabel("failed runs")
    ax.set_xlim(0, max([c + m for c, m in zip(caught, missed, strict=True)] + [1]) * 1.35)
    ax.legend(frameon=False, loc="upper center", ncols=2, bbox_to_anchor=(0.5, 1.16))
    ax.set_title("Did the flight recorder notice the failures?", color=INK, loc="left", pad=30)
    fig.tight_layout()
    fig.savefig(out / "detector_catch.png", dpi=160)
    files.append("detector_catch.png")
    plt.close(fig)
    return files


def report(rows: list[dict[str, str]], store: Store, out: Path) -> str:
    models = list(dict.fromkeys(r["model"] for r in rows))
    agents = sorted({r["agent"] for r in rows})
    passed = sum(r["passed"] == "1" for r in rows)
    parts = [
        "# Study results",
        "",
        f"{len(rows)} runs: {len(models)} models x {len({r['task_id'] for r in rows})} tasks"
        f" x up to {max(int(r['repeat']) for r in rows)} repeats."
        f" Passed: {pct(passed, len(rows))}.",
        "",
        "## Pass rate",
        "",
        table(
            ["model", *agents, "all", "avg steps", "avg seconds"],
            [
                [
                    m,
                    *[rate(rows, model=m, agent=a) for a in agents],
                    rate(rows, model=m),
                    f"{_mean(rows, m, 'steps'):.1f}",
                    f"{_mean(rows, m, 'seconds'):.1f}",
                ]
                for m in models
            ],
        ),
        "",
        "By difficulty:",
        "",
        table(
            ["model", "easy", "medium", "hard"],
            [[m, *[rate(rows, model=m, difficulty=d) for d in DIFFICULTIES]] for m in models],
        ),
    ]
    images = charts(rows, models, out)
    if images:
        parts += ["", *[f"![{name}]({name})" for name in images]]

    flag_counts: dict[str, Counter[str]] = defaultdict(Counter)
    for r in rows:
        for name in filter(None, r["flags"].split(";")):
            flag_counts[r["model"]][name] += 1
    detectors = sorted({d for c in flag_counts.values() for d in c})
    parts += ["", "## Flags raised (runs with each flag)", ""]
    parts.append(
        table(["model", *detectors], [[m, *[flag_counts[m][d] for d in detectors]] for m in models])
        if detectors
        else "No flags were raised."
    )

    q = detector_quality(rows)
    failed = q["failed_flagged"] + q["failed_quiet"]
    flagged = q["failed_flagged"] + q["passed_flagged"]
    parts += [
        "",
        "## How good are the detectors?",
        "",
        "The automatic task check says whether a run really failed. A good detector set flags",
        "failed runs (recall) and leaves passing runs alone (precision).",
        "",
        table(
            ["", "flagged", "no flag"],
            [
                ["failed", q["failed_flagged"], q["failed_quiet"]],
                ["passed", q["passed_flagged"], q["passed_quiet"]],
            ],
        ),
        "",
        f"- Recall: {pct(q['failed_flagged'], failed)} of failed runs got a flag.",
        f"- Precision: {pct(q['failed_flagged'], flagged)} of flagged runs really failed.",
    ]
    held_out = [r for r in rows if int(r["repeat"]) > 1]
    if held_out:
        h = detector_quality(held_out)
        parts += [
            f"- On repeats 2 and later only (runs the detectors were not designed from):"
            f" recall {pct(h['failed_flagged'], h['failed_flagged'] + h['failed_quiet'])},"
            f" precision {pct(h['failed_flagged'], h['failed_flagged'] + h['passed_flagged'])}.",
        ]

    parts += ["", "## How each model works (all runs merged)", ""]
    parts.append(
        "Each arrow counts how often one step followed another. Read left to right: a healthy run"
        " goes start, tool, model, answer, done."
    )
    for agent in agents:
        for model in models:
            pairs = []
            for r in rows:
                if r["agent"] == agent and r["model"] == model and r["run_id"]:
                    run = store.get_run(int(r["run_id"]))
                    if run:
                        pairs.append((run, store.get_steps(run.id or 0)))
            if pairs:
                parts += ["", f"### {agent}, {model} ({len(pairs)} runs)", ""]
                parts.append(fenced(transition_flow(pairs, f"{agent} {model}")))

    misses = [r for r in rows if r["passed"] != "1" and not r["flags"]]
    parts += ["", f"## Failures no detector caught ({len(misses)})", ""]
    if misses:
        parts.append(
            "These are the candidates for new detectors."
            " Open one with `flightrec show <run> --db study/results/study.db`."
        )
        parts += ["", table(
            ["run", "model", "task", "why it failed"],
            [[r["run_id"], r["model"], r["task_id"], r["reason"]] for r in misses[:40]],
        )]  # fmt: skip
        example = next((r for r in misses if r["run_id"]), None)
        if example:
            run_id = int(example["run_id"])
            run = store.get_run(run_id)
            if run:
                where = f"{example['model']}, {example['task_id']}"
                parts += ["", f"Example, run {run_id} ({where}):", ""]
                parts.append(
                    fenced(run_flow(run, store.get_steps(run_id), store.get_flags(run_id)))
                )
    else:
        parts.append("None: every failed run got at least one flag.")
    return "\n".join(parts) + "\n"


def _mean(rows: list[dict[str, str]], model: str, key: str) -> float:
    values = [float(r[key] or 0) for r in rows if r["model"] == model]
    return sum(values) / len(values) if values else 0.0


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=RESULTS, help="folder with runs.csv, study.db")
    parser.add_argument(
        "--redetect", action="store_true", help="re-run the detectors on every run first"
    )
    args = parser.parse_args(argv)
    rows = load_rows(args.out / "runs.csv")
    if not rows:
        sys.exit("No runs yet. Run: uv run python study/run_study.py --pilot")
    store = Store(args.out / "study.db")
    if args.redetect:
        from flightrec.detectors import analyze as run_detectors

        for r in rows:
            if r["run_id"]:
                store.clear_flags(int(r["run_id"]))
                run_detectors(store, int(r["run_id"]))
    # flags come from the database, so detectors added after a run still count
    names = store.flag_names_by_run()
    for r in rows:
        r["flags"] = ";".join(names.get(int(r["run_id"]), [])) if r["run_id"] else ""
    summary = args.out / "summary.md"
    summary.write_text(report(rows, store, args.out))
    print(f"Wrote {summary}")


if __name__ == "__main__":
    main()
