"""Command line interface: everything the viewer shows, plus replay and export."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console
from rich.markup import escape
from rich.table import Table

from flightrec.config import Config
from flightrec.models import Run
from flightrec.otel import console_exporter, export_run, otlp_exporter
from flightrec.replay import load_entry, replay_run
from flightrec.store import Store

app = typer.Typer(help="Flight recorder for AI agents.", no_args_is_help=True)
console = Console()

DbOption = Annotated[
    Path | None, typer.Option("--db", envvar="FLIGHTREC_DB", help="SQLite file with the runs.")
]


def _open(db: Path | None) -> Store:
    config = Config.from_env()
    return Store(db or config.db_path)


def _need_run(store: Store, run_id: int) -> Run:
    run = store.get_run(run_id)
    if run is None:
        console.print(f"[red]run {run_id} not found[/red]")
        raise typer.Exit(1)
    return run


@app.command()
def runs(
    db: DbOption = None,
    agent: Annotated[str | None, typer.Option(help="Only this agent.")] = None,
    flagged: Annotated[bool, typer.Option(help="Only runs with flags.")] = False,
) -> None:
    """List recorded runs, newest first."""
    store = _open(db)
    flag_names = store.flag_names_by_run()
    table = Table("id", "agent", "name", "status", "cost $", "tokens in/out", "flags")
    for run in store.list_runs(agent=agent, flagged_only=flagged):
        table.add_row(
            str(run.id),
            run.agent,
            run.name,
            run.status,
            f"{run.total_cost:.4f}",
            f"{run.tokens_in}/{run.tokens_out}",
            ", ".join(flag_names.get(run.id or 0, [])),
        )
    console.print(table)


@app.command()
def show(run_id: int, db: DbOption = None) -> None:
    """Show one run: its steps and flags."""
    store = _open(db)
    run = _need_run(store, run_id)
    replay = f", replay of #{run.replay_of}" if run.replay_of else ""
    console.print(
        f"[bold]run {run.id}[/bold] {run.name} ({run.agent}, {run.status}{replay})  "
        f"cost ${run.total_cost:.4f}  tokens {run.tokens_in}/{run.tokens_out}"
    )
    flagged = {sid for f in store.get_flags(run_id) for sid in f.step_ids}
    table = Table("#", "type", "name", "ms", "tokens in/out", "cost $", "note")
    for step in store.get_steps(run_id):
        note = f"[red]{escape(step.error)}[/red]" if step.error else ""
        mark = "! " if step.id in flagged else ""
        table.add_row(
            f"{mark}{step.idx}",
            step.type,
            step.name,
            f"{step.duration_ms:.0f}",
            f"{step.tokens_in}/{step.tokens_out}",
            f"{step.cost:.4f}",
            note,
        )
    console.print(table)
    for flag in store.get_flags(run_id):
        console.print(f"[yellow]{flag.severity.upper()} {flag.detector}[/yellow]: {flag.message}")


@app.command()
def flags(db: DbOption = None, run_id: Annotated[int | None, typer.Option("--run")] = None) -> None:
    """List flags raised by the detectors."""
    table = Table("run", "detector", "severity", "message")
    for flag in _open(db).get_flags(run_id):
        table.add_row(str(flag.run_id), flag.detector, flag.severity, flag.message)
    console.print(table)


@app.command()
def analyze(
    run_ids: Annotated[
        list[int] | None, typer.Argument(help="Runs to check; all if omitted.")
    ] = None,
    db: DbOption = None,
) -> None:
    """Run the detectors again on recorded runs, for example after adding a detector."""
    from flightrec.detectors import analyze as run_detectors

    store = _open(db)
    config = Config.from_env()
    ids = run_ids or [r.id for r in reversed(store.list_runs(limit=1_000_000)) if r.id]
    for run_id in ids:
        _need_run(store, run_id)
        store.clear_flags(run_id)
        names = sorted({f.detector for f in run_detectors(store, run_id, config.cost_cap)})
        console.print(f"run {run_id}: {', '.join(names) or 'no flags'}")


@app.command()
def flow(
    run_id: Annotated[int | None, typer.Argument(help="One run, step by step.")] = None,
    db: DbOption = None,
    agent: Annotated[str | None, typer.Option(help="Merge all runs of this agent.")] = None,
    markdown: Annotated[bool, typer.Option(help="Wrap in a ```mermaid block.")] = True,
) -> None:
    """Print a Mermaid flowchart (GitHub renders these) of one run, or of all runs of an agent."""
    from flightrec.flow import fenced, run_flow, transition_flow

    store = _open(db)
    if run_id is not None:
        run = _need_run(store, run_id)
        diagram = run_flow(run, store.get_steps(run_id), store.get_flags(run_id))
    elif agent:
        runs = [r for r in store.list_runs(agent=agent, limit=1_000_000) if r.id]
        if not runs:
            console.print(f"[red]no runs for agent {agent}[/red]")
            raise typer.Exit(1)
        diagram = transition_flow(((r, store.get_steps(r.id or 0)) for r in runs), agent)
    else:
        console.print("[red]give a RUN_ID or --agent NAME[/red]")
        raise typer.Exit(1)
    print(fenced(diagram) if markdown else diagram)


@app.command()
def replay(
    run_id: int,
    entry: Annotated[
        str, typer.Option(help="Python file or module that registers the @entrypoint.")
    ],
    db: DbOption = None,
    model: Annotated[str | None, typer.Option(help="Model to use instead of the original.")] = None,
    system_prompt_file: Annotated[Path | None, typer.Option(help="New system prompt.")] = None,
    live_tools: Annotated[
        bool, typer.Option(help="Run tools the recording cannot answer.")
    ] = False,
) -> None:
    """Re-run a recorded run with recorded tool results, then show what changed."""
    store = _open(db)
    _need_run(store, run_id)
    load_entry(entry)
    prompt = system_prompt_file.read_text().strip() if system_prompt_file else None
    result = replay_run(store, run_id, model=model, system_prompt=prompt, live_tools=live_tools)
    if result.error:
        console.print(f"[red]replay error: {result.error}[/red]")
    if result.diff is None:
        raise typer.Exit(1)
    diff = result.diff
    console.print(f"[bold]replay run {result.new_run_id}[/bold] vs original {run_id}")
    for change in diff.steps:
        marker = {"same": " ", "changed": "~", "added": "+", "removed": "-"}[change.kind]
        text = change.b if change.kind == "added" else change.a
        arrow = f"  =>  {change.b}" if change.kind == "changed" else ""
        console.print(escape(f"  {marker} {text}{arrow}"), highlight=False)
    console.print(f"flags fixed: {', '.join(diff.flags_fixed) or 'none'}")
    console.print(f"flags new:   {', '.join(diff.flags_new) or 'none'}")
    console.print(f"flags kept:  {', '.join(diff.flags_kept) or 'none'}")
    console.print(
        f"status {diff.status[0]} -> {diff.status[1]}; cost {diff.cost_delta:+.4f} $; "
        f"tokens in {diff.tokens_in_delta:+d}, out {diff.tokens_out_delta:+d}"
    )


@app.command()
def serve(
    db: DbOption = None,
    host: str = "127.0.0.1",
    port: int = 8765,
) -> None:
    """Serve the web viewer and JSON API."""
    import uvicorn

    from flightrec.server import create_app

    uvicorn.run(create_app(_open(db)), host=host, port=port)


@app.command()
def export(
    run_id: int,
    db: DbOption = None,
    otlp: Annotated[
        bool, typer.Option(help="Send to the OTLP endpoint instead of printing.")
    ] = False,
) -> None:
    """Export a run as OpenTelemetry spans (printed as JSON, or sent with --otlp)."""
    store = _open(db)
    run = _need_run(store, run_id)
    export_run(run, store.get_steps(run_id), otlp_exporter() if otlp else console_exporter())
