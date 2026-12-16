"""The study pipeline end to end, offline: run_study with scripted models, then analyze."""

import sys
from pathlib import Path

import pytest

STUDY = Path(__file__).parents[1] / "study"
sys.path[:0] = [str(STUDY)]

import analyze  # noqa: E402
import run_study  # noqa: E402

from flightrec.fake_llm import FakeClient, Reply, scripted  # noqa: E402

TEXT_CALL = {
    "file-agent": Reply(content='{"name": "read_file", "parameters": {"path": "notes.txt"}}'),
    "research-agent": Reply(content='{"name": "search", "parameters": {"query": "glasswing"}}'),
}
FROM_MEMORY = Reply(content="I believe the answer is 1999.")


@pytest.fixture
def three_models(monkeypatch):
    """good solves every task; texty writes tool calls as text; lazy answers from memory."""

    def make_client(task, fake, model="fake-model"):
        policy = {
            "good": task.fake,
            "texty": scripted(TEXT_CALL[task.agent]),
            "lazy": scripted(FROM_MEMORY),
        }[model]
        return FakeClient(policy, model)

    monkeypatch.setattr(run_study, "make_client", make_client)


def test_study_runs_resumes_and_reports(tmp_path, three_models, capsys):
    args = ["--fake", "--models", "good", "texty", "lazy", "--tasks", "r01", "f01"]
    run_study.main([*args, "--pilot", "--out", str(tmp_path)])
    assert "6 runs to do" in capsys.readouterr().out
    run_study.main([*args, "--repeats", "2", "--out", str(tmp_path)])
    assert "6 runs to do (6 already" in capsys.readouterr().out

    rows = analyze.load_rows(tmp_path / "runs.csv")
    assert len(rows) == 12
    by_model = {m: [r for r in rows if r["model"] == m] for m in ("good", "texty", "lazy")}
    assert all(r["passed"] == "1" and not r["flags"] for r in by_model["good"])
    assert all(r["passed"] == "0" for r in by_model["texty"] + by_model["lazy"])
    assert all("text_tool_call" in r["flags"] for r in by_model["texty"])
    assert all(r["flags"] == "no_tool_use" for r in by_model["lazy"])

    analyze.main(["--out", str(tmp_path)])
    summary = (tmp_path / "summary.md").read_text()
    assert "Recall: 8/8 (100%)" in summary
    assert "Precision: 8/8 (100%)" in summary
    assert summary.count("```mermaid") == 6  # 2 agents x 3 models, no misses to draw
    assert (tmp_path / "pass_rate.png").exists()


def test_failures_without_flags_are_listed_with_a_flow(tmp_path, monkeypatch, capsys):
    wrong = Reply(content="I am not sure about that one.")  # wrong, but nothing made up

    def make_client(task, fake, model="fake-model"):
        # read the right page, then answer wrong: fails the check, and no detector fires
        replies = [*[task.fake([{"role": "assistant"}] * i) for i in range(2)], wrong]
        return FakeClient(scripted(*replies), model)

    monkeypatch.setattr(run_study, "make_client", make_client)
    run_study.main(["--fake", "--tasks", "r01", "--pilot", "--out", str(tmp_path)])
    analyze.main(["--out", str(tmp_path)])
    summary = (tmp_path / "summary.md").read_text()
    assert "## Failures no detector caught (1)" in summary
    assert "Example, run 1" in summary
