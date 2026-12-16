"""SQLite storage for runs, steps and flags."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from flightrec.models import Flag, Run, Step

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL, agent TEXT NOT NULL,
    started_at REAL NOT NULL, ended_at REAL,
    status TEXT NOT NULL DEFAULT 'running',
    total_cost REAL NOT NULL DEFAULT 0,
    tokens_in INTEGER NOT NULL DEFAULT 0, tokens_out INTEGER NOT NULL DEFAULT 0,
    metadata_json TEXT NOT NULL DEFAULT '{}',
    replay_of INTEGER REFERENCES runs(id)
);
CREATE TABLE IF NOT EXISTS steps (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id INTEGER NOT NULL REFERENCES runs(id),
    idx INTEGER NOT NULL, type TEXT NOT NULL, name TEXT NOT NULL,
    started_at REAL NOT NULL, duration_ms REAL NOT NULL DEFAULT 0,
    input_json TEXT, output_json TEXT, error TEXT, model TEXT,
    tokens_in INTEGER NOT NULL DEFAULT 0, tokens_out INTEGER NOT NULL DEFAULT 0,
    cost REAL NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS steps_by_run ON steps(run_id, idx);
CREATE TABLE IF NOT EXISTS flags (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id INTEGER NOT NULL REFERENCES runs(id),
    detector TEXT NOT NULL, severity TEXT NOT NULL, message TEXT NOT NULL,
    step_ids_json TEXT NOT NULL DEFAULT '[]'
);
CREATE INDEX IF NOT EXISTS flags_by_run ON flags(run_id);
"""


@dataclass
class RunHistory:
    """A finished run together with its steps."""

    run: Run
    steps: list[Step]


def _loads(text: str | None) -> Any:
    return None if text is None else json.loads(text)


def _dumps(value: Any) -> str:
    return json.dumps(value, default=str)


def _run(row: sqlite3.Row) -> Run:
    return Run(
        id=row["id"],
        name=row["name"],
        agent=row["agent"],
        started_at=row["started_at"],
        ended_at=row["ended_at"],
        status=row["status"],
        total_cost=row["total_cost"],
        tokens_in=row["tokens_in"],
        tokens_out=row["tokens_out"],
        metadata=_loads(row["metadata_json"]),
        replay_of=row["replay_of"],
    )


def _step(row: sqlite3.Row) -> Step:
    return Step(
        id=row["id"],
        run_id=row["run_id"],
        idx=row["idx"],
        type=row["type"],
        name=row["name"],
        started_at=row["started_at"],
        duration_ms=row["duration_ms"],
        input=_loads(row["input_json"]),
        output=_loads(row["output_json"]),
        error=row["error"],
        model=row["model"],
        tokens_in=row["tokens_in"],
        tokens_out=row["tokens_out"],
        cost=row["cost"],
    )


def _flag(row: sqlite3.Row) -> Flag:
    return Flag(
        id=row["id"],
        run_id=row["run_id"],
        detector=row["detector"],
        severity=row["severity"],
        message=row["message"],
        step_ids=_loads(row["step_ids_json"]),
    )


class Store:
    def __init__(self, path: Path | str) -> None:
        self.path = Path(path)
        with self._connect() as conn:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.executescript(SCHEMA)

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.path, timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA synchronous=NORMAL")
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def create_run(
        self,
        name: str,
        agent: str,
        started_at: float,
        metadata: dict[str, Any],
        replay_of: int | None = None,
    ) -> int:
        with self._connect() as conn:
            cur = conn.execute(
                "INSERT INTO runs (name, agent, started_at, metadata_json, replay_of)"
                " VALUES (?, ?, ?, ?, ?)",
                (name, agent, started_at, _dumps(metadata), replay_of),
            )
            return cur.lastrowid or 0

    def add_step(self, step: Step) -> int:
        with self._connect() as conn:
            cur = conn.execute(
                "INSERT INTO steps (run_id, idx, type, name, started_at, duration_ms, input_json,"
                " output_json, error, model, tokens_in, tokens_out, cost)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    step.run_id,
                    step.idx,
                    step.type,
                    step.name,
                    step.started_at,
                    step.duration_ms,
                    _dumps(step.input),
                    _dumps(step.output),
                    step.error,
                    step.model,
                    step.tokens_in,
                    step.tokens_out,
                    step.cost,
                ),
            )
            return cur.lastrowid or 0

    def finish_run(
        self, run_id: int, status: str, ended_at: float, metadata: dict[str, Any]
    ) -> None:
        """Close a run and total up its steps."""
        with self._connect() as conn:
            conn.execute(
                "UPDATE runs SET status = :status, ended_at = :ended_at, metadata_json = :meta,"
                " total_cost = (SELECT COALESCE(SUM(cost), 0) FROM steps WHERE run_id = :id),"
                " tokens_in = (SELECT COALESCE(SUM(tokens_in), 0) FROM steps WHERE run_id = :id),"
                " tokens_out = (SELECT COALESCE(SUM(tokens_out), 0) FROM steps WHERE run_id = :id)"
                " WHERE id = :id",
                {
                    "id": run_id,
                    "status": status,
                    "ended_at": ended_at,
                    "meta": _dumps(metadata),
                },
            )

    def add_flags(self, flags: list[Flag]) -> None:
        with self._connect() as conn:
            conn.executemany(
                "INSERT INTO flags (run_id, detector, severity, message, step_ids_json)"
                " VALUES (?, ?, ?, ?, ?)",
                [(f.run_id, f.detector, f.severity, f.message, _dumps(f.step_ids)) for f in flags],
            )

    def update_metadata(self, run_id: int, extra: dict[str, Any]) -> None:
        """Merge extra keys into a run's metadata, for example a result checked after the run."""
        run = self.get_run(run_id)
        if run is None:
            raise LookupError(f"run {run_id} not found")
        with self._connect() as conn:
            conn.execute(
                "UPDATE runs SET metadata_json = ? WHERE id = ?",
                (_dumps({**run.metadata, **extra}), run_id),
            )

    def clear_flags(self, run_id: int) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM flags WHERE run_id = ?", (run_id,))

    def get_run(self, run_id: int) -> Run | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
        return _run(row) if row else None

    def list_runs(
        self, agent: str | None = None, flagged_only: bool = False, limit: int = 200
    ) -> list[Run]:
        clauses, params = [], []
        if agent:
            clauses.append("agent = ?")
            params.append(agent)
        if flagged_only:
            clauses.append("id IN (SELECT run_id FROM flags)")
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with self._connect() as conn:
            rows = conn.execute(
                f"SELECT * FROM runs {where} ORDER BY id DESC LIMIT ?", (*params, limit)
            ).fetchall()
        return [_run(r) for r in rows]

    def get_steps(self, run_id: int) -> list[Step]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM steps WHERE run_id = ? ORDER BY idx", (run_id,)
            ).fetchall()
        return [_step(r) for r in rows]

    def get_flags(self, run_id: int | None = None) -> list[Flag]:
        with self._connect() as conn:
            if run_id is None:
                rows = conn.execute("SELECT * FROM flags ORDER BY run_id DESC, id").fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM flags WHERE run_id = ? ORDER BY id", (run_id,)
                ).fetchall()
        return [_flag(r) for r in rows]

    def flag_names_by_run(self) -> dict[int, list[str]]:
        """Distinct detector names per run id, sorted, for run lists."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT DISTINCT run_id, detector FROM flags ORDER BY run_id, detector"
            ).fetchall()
        names: dict[int, list[str]] = {}
        for row in rows:
            names.setdefault(row["run_id"], []).append(row["detector"])
        return names

    def agent_history(self, agent: str, before_id: int, limit: int = 50) -> list[RunHistory]:
        """Recent finished, non-replay runs of an agent, newest first."""
        with self._connect() as conn:
            run_rows = conn.execute(
                "SELECT * FROM runs WHERE agent = ? AND id < ? AND status != 'running'"
                " AND replay_of IS NULL ORDER BY id DESC LIMIT ?",
                (agent, before_id, limit),
            ).fetchall()
            ids = [r["id"] for r in run_rows]
            marks = ",".join("?" * len(ids))
            step_rows = conn.execute(
                f"SELECT * FROM steps WHERE run_id IN ({marks}) ORDER BY run_id, idx", ids
            ).fetchall()
        steps_by_run: dict[int, list[Step]] = {i: [] for i in ids}
        for row in step_rows:
            steps_by_run[row["run_id"]].append(_step(row))
        return [RunHistory(_run(r), steps_by_run[r["id"]]) for r in run_rows]
