"""End to end: the demo agents with the scripted fake model."""

import pytest

import research_agent
from file_agent import file_agent
from flightrec import replay
from flightrec.store import Store


@pytest.fixture(autouse=True)
def env(config, monkeypatch):
    monkeypatch.setenv("FLIGHTREC_DB", str(config.db_path))


def detectors(store: Store, run_id: int) -> set[str]:
    return {f.detector for f in store.get_flags(run_id)}


def test_loop_scenario_is_flagged_and_replay_with_fixed_prompt_clears_it(
    store: Store, monkeypatch, capsys
):
    monkeypatch.setenv("FLIGHTREC_DB", str(store.path))
    research_agent.main(["--fake", "loop"])
    assert "loop" in detectors(store, 1)
    assert store.get_run(1).status == "step_limit"
    assert "no_exit" in detectors(store, 1)

    fixed = "You are a research agent. Never repeat a search you already ran."
    result = replay.replay_run(store, 1, system_prompt=fixed)

    assert result.error is None
    assert "loop" in result.diff.flags_fixed
    assert "no_exit" in result.diff.flags_fixed
    assert detectors(store, result.new_run_id) == set()
    assert store.get_run(result.new_run_id).replay_of == 1


def test_ok_scenario_has_no_flags(store: Store, monkeypatch):
    monkeypatch.setenv("FLIGHTREC_FAKE", "ok")
    assert "Final answer" in research_agent.research_agent("Q?")
    assert store.get_flags() == []


def test_bloat_scenario_flags_context_bloat(store: Store, monkeypatch):
    monkeypatch.setenv("FLIGHTREC_FAKE", "bloat")
    research_agent.research_agent("Q?")
    assert "context_bloat" in detectors(store, 1)


def test_file_agent_retry_scenario_flags_retry_storm(store: Store, monkeypatch):
    monkeypatch.setenv("FLIGHTREC_FAKE", "retry")
    file_agent("Summarise")
    assert "retry_storm" in detectors(store, 1)
    errors = [s for s in store.get_steps(1) if s.error]
    assert errors and "report.csv" in errors[0].error


def test_file_agent_ok_scenario_has_no_flags(store: Store, monkeypatch):
    monkeypatch.setenv("FLIGHTREC_FAKE", "ok")
    file_agent("Summarise")
    assert store.get_flags() == []


def test_skip_scenario_flags_no_tool_use(store: Store, monkeypatch):
    monkeypatch.setenv("FLIGHTREC_FAKE", "skip")
    research_agent.research_agent("Q?")
    assert detectors(store, 1) == {"no_tool_use"}


def test_text_call_scenario_flags_text_tool_call(store: Store, monkeypatch):
    monkeypatch.setenv("FLIGHTREC_FAKE", "text_call")
    file_agent("Summarise notes.txt")
    assert detectors(store, 1) == {"text_tool_call"}
