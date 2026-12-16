import pytest
from fastapi.testclient import TestClient

import flightrec
from flightrec.server import create_app


@pytest.fixture
def api(store, config):
    @flightrec.tool
    def ping() -> str:
        return "pong"

    for _ in range(3):
        with flightrec.run("looping", agent="a", config=config):
            ping()
            ping()
            ping()
    with flightrec.run("fine", agent="b", config=config):
        ping()
    return TestClient(create_app(store))


def test_runs_list_with_filters(api):
    runs = api.get("/api/runs").json()
    assert [r["name"] for r in runs] == ["fine", "looping", "looping", "looping"]
    assert "loop" in runs[1]["flags"]
    assert [r["agent"] for r in api.get("/api/runs", params={"agent": "b"}).json()] == ["b"]
    assert len(api.get("/api/runs", params={"flagged": True}).json()) == 4


def test_run_detail_flags_and_compare(api):
    detail = api.get("/api/runs/1").json()
    assert len(detail["steps"]) == 3
    assert {f["detector"] for f in detail["flags"]} == {"loop", "no_exit"}
    assert {f["detector"] for f in api.get("/api/flags").json()} == {"loop", "no_exit"}

    compared = api.get("/api/compare", params={"a": 1, "b": 4}).json()
    assert compared["a"]["run"]["id"] == 1 and compared["b"]["run"]["id"] == 4
    assert compared["diff"]["flags_fixed"] == ["loop"]


def test_unknown_run_is_404(api):
    assert api.get("/api/runs/99").status_code == 404
    assert api.get("/api/compare", params={"a": 1, "b": 99}).status_code == 404
