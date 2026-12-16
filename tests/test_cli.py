from pathlib import Path

from typer.testing import CliRunner

import flightrec
from flightrec.cli import app

runner = CliRunner()


def test_runs_show_flags_and_export(store, config):
    @flightrec.tool
    def ping() -> str:
        return "pong"

    with flightrec.run("seeded task", agent="cli-agent", config=config) as run:
        for _ in range(3):
            ping()
        run.set_status("step_limit")
    db = ["--db", str(config.db_path)]

    runs = runner.invoke(app, ["runs", *db, "--flagged"])
    assert runs.exit_code == 0 and "cli-agent" in runs.output and "loop" in runs.output
    show = runner.invoke(app, ["show", "1", *db])
    assert "ping" in show.output and "no_exit" in show.output
    assert "retry_storm" not in runner.invoke(app, ["flags", *db]).output
    assert "execute_tool ping" in runner.invoke(app, ["export", "1", *db]).output
    assert runner.invoke(app, ["show", "42", *db]).exit_code == 1


def test_replay_command_shows_diff(store, config, monkeypatch):
    monkeypatch.setenv("FLIGHTREC_FAKE", "loop")
    monkeypatch.setenv("FLIGHTREC_DB", str(config.db_path))
    import research_agent

    research_agent.research_agent("Q?")
    prompt = Path(__file__).parent.parent / "examples" / "fixed_prompt.txt"
    result = runner.invoke(
        app,
        ["replay", "1", "--entry", "research_agent", "--system-prompt-file", str(prompt)],
    )
    assert result.exit_code == 0, result.output
    assert "flags fixed: " in result.output and "loop" in result.output


def test_analyze_reruns_detectors_without_duplicating_flags(store, config):
    db = config.db_path

    @flightrec.tool
    def search(q: str) -> str:
        return q

    with flightrec.run("t", agent="a", config=config):
        for _ in range(3):
            search("same")

    result = runner.invoke(app, ["analyze", "--db", str(db)])
    assert result.exit_code == 0, result.output
    assert "run 1:" in result.output and "loop" in result.output
    loops = [f for f in store.get_flags(1) if f.detector == "loop"]
    assert len(loops) == 1


def test_flow_prints_mermaid_for_a_run_and_an_agent(store, config):
    @flightrec.tool
    def ping() -> str:
        return "pong"

    with flightrec.run("t", agent="flow-agent", config=config):
        ping()
    db = ["--db", str(config.db_path)]
    one = runner.invoke(app, ["flow", "1", *db])
    merged = runner.invoke(app, ["flow", "--agent", "flow-agent", *db])
    assert one.exit_code == 0 and "```mermaid" in one.output and "ping" in one.output
    assert merged.exit_code == 0 and "flowchart LR" in merged.output
    assert runner.invoke(app, ["flow", *db]).exit_code == 1
