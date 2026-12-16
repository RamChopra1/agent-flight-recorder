from factories import llm_step, make_run, tool_step
from flightrec.flow import fenced, run_flow, transition_flow
from flightrec.models import Flag


def test_run_flow_marks_flagged_steps_and_end_state():
    steps = [llm_step(0), tool_step(1, args={"q": 'say "hi"'}), llm_step(2, answer=True)]
    flags = [Flag(run_id=1, detector="loop", severity="high", message="m", step_ids=[101])]
    diagram = run_flow(make_run(status="step_limit"), steps, flags)
    assert diagram.startswith("flowchart TD")
    assert "class s1 flagged" in diagram
    assert "stopped: step limit" in diagram
    assert 'say "hi"' not in diagram and "#quot;hi#quot;" in diagram  # quotes escaped
    assert "flags: loop" in diagram


def test_transition_flow_counts_edges_across_runs():
    run = make_run()
    steps = [llm_step(0), tool_step(1), llm_step(2, answer=True)]
    diagram = transition_flow([(run, steps), (run, steps)], "agent")
    assert '-->|2| tool_search["tool: search"]' in diagram
    assert "class end_done good" in diagram
    assert fenced(diagram).startswith("```mermaid\nflowchart LR")
