import pytest

import flightrec
from flightrec.config import Config
from flightrec.fake_llm import FakeClient, Reply, scripted
from flightrec.store import Store


@flightrec.tool
def add(a: int, b: int = 1) -> int:
    return a + b


@flightrec.tool
def explode(reason: str) -> None:
    raise ValueError(reason)


def make_client() -> FakeClient:
    return FakeClient(scripted(Reply(content="hi")))


def test_run_records_llm_and_tool_steps_in_order(store: Store, config: Config):
    client = flightrec.instrument(make_client())
    with flightrec.run("task", agent="a", metadata={"k": 1}, config=config) as run:
        client.chat.completions.create(
            model="fake-model", messages=[{"role": "user", "content": "yo"}]
        )
        assert add(2) == 3
    (saved,) = store.list_runs()
    assert saved.id == run.id and saved.status == "ok" and saved.metadata == {"k": 1}
    llm, tool = store.get_steps(saved.id)
    assert (llm.type, llm.model, llm.idx) == ("llm", "fake-model", 0)
    assert llm.output["message"]["content"] == "hi"
    assert llm.tokens_in > 0 and llm.cost > 0
    assert (tool.type, tool.name, tool.input, tool.output) == ("tool", "add", {"a": 2, "b": 1}, 3)
    assert saved.total_cost == pytest.approx(llm.cost) and saved.tokens_in == llm.tokens_in


def test_tool_error_is_recorded_and_still_raised(store: Store, config: Config):
    with flightrec.run("t", config=config), pytest.raises(ValueError):
        explode("nope")
    (step,) = store.get_steps(store.list_runs()[0].id)
    assert step.error == "ValueError: nope"


def test_exception_in_run_sets_error_status_and_raises(store: Store, config: Config):
    with pytest.raises(RuntimeError), flightrec.run("t", config=config):
        raise RuntimeError("crash")
    run = store.list_runs()[0]
    assert run.status == "error" and run.metadata["error"] == "RuntimeError: crash"
    assert [f.detector for f in store.get_flags(run.id)] == ["no_exit"]


def test_set_status_and_detectors_run_on_exit(store: Store, config: Config):
    with flightrec.run("t", config=config) as run:
        for _ in range(3):
            add(1)
        run.set_status("step_limit")
    detectors = {f.detector for f in store.get_flags()}
    assert detectors == {"loop", "no_exit"}


def test_secrets_are_never_stored(store: Store, config: Config):
    with flightrec.run("t", metadata={"api_key": "sk-abcdefghijklmnopqrstuvwx"}, config=config):
        flightrec.record_tool("fetch", {"Authorization": "Bearer abcdefghijklmnopqrstuvwxyz"}, "ok")
    raw = b"".join(f.read_bytes() for f in config.db_path.parent.glob("flightrec.db*"))
    assert b"abcdefghijklmnopqrstuvw" not in raw


def test_manual_recording_calls(store: Store, config: Config):
    with flightrec.run("t", config=config):
        flightrec.record_llm(
            "gpt-4o-mini",
            [{"role": "user", "content": "x"}],
            "answer",
            tokens_in=1000,
            tokens_out=500,
            duration_ms=12,
        )
        flightrec.record_tool("lookup", {"id": 1}, {"found": True}, duration_ms=3)
    llm, tool = store.get_steps(store.list_runs()[0].id)
    assert llm.cost == pytest.approx(0.00045) and llm.duration_ms == 12
    assert tool.output == {"found": True}


def test_nothing_is_recorded_outside_a_run(store: Store):
    assert add(1, 1) == 2
    flightrec.record_tool("x", {})
    assert store.list_runs() == []


def test_instrument_records_client_errors_and_is_idempotent(store: Store, config: Config):
    class Broken:
        class chat:  # noqa: N801
            class completions:  # noqa: N801
                @staticmethod
                def create(**_):
                    raise ConnectionError("down")

    client = flightrec.instrument(flightrec.instrument(Broken))
    with flightrec.run("t", config=config), pytest.raises(ConnectionError):
        client.chat.completions.create(model="m", messages=[])
    (step,) = store.get_steps(store.list_runs()[0].id)
    assert step.error == "ConnectionError: down"


def test_recorder_failure_never_crashes_the_agent(tmp_path, caplog):
    bad = Config(db_path=tmp_path / "missing-dir" / "x.db")
    with flightrec.run("t", config=bad):
        assert add(1) == 2
    assert "could not start a run" in caplog.text


def test_recorder_failure_mid_run_is_swallowed(store: Store, config: Config, monkeypatch, caplog):
    with flightrec.run("t", config=config):
        monkeypatch.setattr(Store, "add_step", lambda *_: 1 / 0)
        assert add(1) == 2
    assert "could not record a step" in caplog.text
