"""JSON API for the viewer, and the built viewer itself."""

from __future__ import annotations

from dataclasses import asdict
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles

from flightrec.replay import diff_stored
from flightrec.store import Store

STATIC_DIR = Path(__file__).parent / "static"


def create_app(store: Store) -> FastAPI:
    app = FastAPI(title="flightrec")

    def run_detail(run_id: int) -> dict:
        run = store.get_run(run_id)
        if run is None:
            raise HTTPException(404, f"run {run_id} not found")
        return {
            "run": asdict(run),
            "steps": [asdict(s) for s in store.get_steps(run_id)],
            "flags": [asdict(f) for f in store.get_flags(run_id)],
        }

    @app.get("/api/runs")
    def list_runs(agent: str | None = None, flagged: bool = False) -> list[dict]:
        names = store.flag_names_by_run()
        runs = store.list_runs(agent=agent, flagged_only=flagged)
        return [{**asdict(run), "flags": names.get(run.id or 0, [])} for run in runs]

    @app.get("/api/runs/{run_id}")
    def get_run(run_id: int) -> dict:
        return run_detail(run_id)

    @app.get("/api/flags")
    def list_flags() -> list[dict]:
        return [asdict(f) for f in store.get_flags()]

    @app.get("/api/compare")
    def compare(a: int, b: int) -> dict:
        try:
            diff = diff_stored(store, a, b)
        except LookupError as exc:
            raise HTTPException(404, str(exc)) from exc
        return {"a": run_detail(a), "b": run_detail(b), "diff": asdict(diff)}

    if (STATIC_DIR / "index.html").exists():
        app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="viewer")
    return app
