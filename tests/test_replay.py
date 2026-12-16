import pytest

import flightrec
from factories import llm_step, make_run, tool_step
from flightrec import replay
from flightrec.config import Config
from flightrec.models import Flag
from flightrec.replay import CassetteMiss, RecordedToolError, ToolCassette, diff_runs
from flightrec.store import Store

CALLS: list[str] = []


@flightrec.tool
def lookup(key: str) -> str:
    CALLS.append(key)
    return f"live-{key}"


def recorded(*calls: tuple[str, str | None]):
    """Tool steps for lookup(key) -> result, or an error when result is None."""
    return [
        tool_step(i, "lookup", {"key": key}, output=result, error=None if result else "KeyError: x")
        for i, (key, result) in enumerate(calls)
    ]


def never(*_):
    raise AssertionError("should not run live")


def test_cassette_matches_by_name_args_and_occurrence():
    cassette = ToolCassette(recorded(("a", "first"), ("a", "second"), ("b", "other")))
    assert cassette.answer("lookup", {"key": "a"}, never) == "first"
    assert cassette.answer("lookup", {"key": "b"}, never) == "other"
    assert cassette.answer("lookup", {"key": "a"}, never) == "second"


def test_cassette_miss_fails_clearly_or_runs_live():
    with pytest.raises(CassetteMiss, match=r"call #2 of lookup"):
        cassette = ToolCassette(recorded(("a", "x")))
        cassette.answer("lookup", {"key": "a"}, never)
        cassette.answer("lookup", {"key": "a"}, never)
    assert (
        ToolCassette([], live_tools=True).answer("lookup", {"key": "z"}, lambda: "live") == "live"
    )


def test_cassette_replays_recorded_errors():
    with pytest.raises(RecordedToolError, match="KeyError: x"):
        ToolCassette(recorded(("a", None))).answer("lookup", {"key": "a"}, never)


def test_diff_marks_same_changed_added_removed_and_flag_changes():
    a_steps = [tool_step(0, "s", {"q": 1}), tool_step(1, "s", {"q": 1}), llm_step(2)]
    b_steps = [
        tool_step(0, "s", {"q": 1}),
        tool_step(1, "t", {"q": 2}),
        llm_step(2),
        llm_step(3, answer=True),
    ]
    a = make_run(run_id=1, cost=1.0, status="step_limit", tokens_in=100)
    b = make_run(run_id=2, cost=0.4, tokens_in=60)
    a_flags = [Flag(1, "loop", "high", "m"), Flag(1, "no_exit", "high", "m")]
    b_flags = [Flag(2, "no_exit", "high", "m"), Flag(2, "slow_step", "low", "m")]

    diff = diff_runs(a, a_steps, a_flags, b, b_steps, b_flags)

    assert [c.kind for c in diff.steps] == ["same", "changed", "same", "added"]
    assert diff.flags_fixed == ["loop"]
    assert diff.flags_new == ["slow_step"]
    assert diff.flags_kept == ["no_exit"]
    assert diff.cost_delta == pytest.approx(-0.6)
    assert diff.tokens_in_delta == -40
    assert diff.status == ("step_limit", "ok")


@pytest.fixture
def agent():
    """An agent that looks things up with a system prompt deciding how many."""

    @flightrec.entrypoint("lookup-agent")
    def lookup_agent(task, *, model=None, system_prompt=None):
        keys = ["a"] if system_prompt == "short" else ["a", "a", "a"]
        with flightrec.run(task, agent="lookup-agent"):
            return [lookup(k) for k in keys]

    yield lookup_agent
    replay.ENTRYPOINTS.pop("lookup-agent")


def test_replay_run_answers_tools_from_recording_and_links_runs(
    agent, store: Store, config: Config, monkeypatch
):
    monkeypatch.setenv("FLIGHTREC_DB", str(config.db_path))
    CALLS.clear()
    agent("find things")
    CALLS.clear()

    result = replay.replay_run(store, 1, system_prompt="short")

    assert CALLS == []  # tools were answered from the cassette
    assert result.error is None
    new = store.get_run(result.new_run_id)
    assert new.replay_of == 1
    assert [s.output for s in store.get_steps(new.id)] == ["live-a"]
    assert result.diff.flags_fixed == ["loop"]
    assert result.diff.counts == {"same": 1, "removed": 2}


def test_replay_without_entrypoint_is_a_clear_error(store: Store, config: Config):
    with flightrec.run("t", agent="ghost", config=config):
        pass
    with pytest.raises(LookupError, match="no @entrypoint registered for agent 'ghost'"):
        replay.replay_run(store, 1)


def test_replay_reports_cassette_miss(agent, store: Store, config: Config, monkeypatch):
    monkeypatch.setenv("FLIGHTREC_DB", str(config.db_path))
    with flightrec.run("t", agent="lookup-agent", config=config):
        lookup("only")  # recorded once, replay will ask for "a"

    result = replay.replay_run(store, 1)

    assert "no recorded result" in result.error
    assert result.new_run_id is not None
