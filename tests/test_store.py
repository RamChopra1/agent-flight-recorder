from factories import tool_step
from flightrec.models import Flag
from flightrec.store import Store


def test_run_round_trip_with_steps_and_totals(store: Store):
    run_id = store.create_run("task", "agent", 1.0, {"k": "v"})
    store.add_step(
        tool_step(0, run_id=run_id, id=None, cost=0.5, tokens_in=3, tokens_out=4, output={"r": 1})
    )
    store.add_step(tool_step(1, run_id=run_id, id=None, cost=0.25, tokens_in=1))
    store.finish_run(run_id, "ok", 2.0, {"k": "v"})

    run = store.get_run(run_id)
    assert (run.status, run.total_cost, run.tokens_in, run.tokens_out) == ("ok", 0.75, 4, 4)
    assert run.metadata == {"k": "v"}
    steps = store.get_steps(run_id)
    assert [s.idx for s in steps] == [0, 1]
    assert steps[0].output == {"r": 1}


def test_flags_and_filters(store: Store):
    a = store.create_run("t", "alpha", 1.0, {})
    b = store.create_run("t", "beta", 2.0, {})
    store.add_flags(
        [Flag(run_id=a, detector="loop", severity="high", message="m", step_ids=[1, 2])]
    )

    assert [r.id for r in store.list_runs()] == [b, a]
    assert [r.id for r in store.list_runs(agent="alpha")] == [a]
    assert [r.id for r in store.list_runs(flagged_only=True)] == [a]
    (flag,) = store.get_flags(a)
    assert flag.step_ids == [1, 2]
    assert store.get_flags(b) == []


def test_agent_history_skips_replays_unfinished_and_later_runs(store: Store):
    finished = store.create_run("t", "a", 1.0, {})
    store.finish_run(finished, "ok", 2.0, {})
    replay = store.create_run("t", "a", 1.0, {}, replay_of=finished)
    store.finish_run(replay, "ok", 2.0, {})
    store.create_run("t", "a", 1.0, {})  # still running
    current = store.create_run("t", "a", 1.0, {})

    assert [h.run.id for h in store.agent_history("a", before_id=current)] == [finished]
