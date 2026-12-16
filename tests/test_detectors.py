from factories import context, history, llm_step, make_run, tool_step
from flightrec.detectors.bloat import context_bloat
from flightrec.detectors.cost import cost_spike
from flightrec.detectors.exit import no_exit
from flightrec.detectors.grounding import ignored_error, placeholder_arg, ungrounded_answer
from flightrec.detectors.loop import loop
from flightrec.detectors.retry import retry_storm
from flightrec.detectors.slow import slow_step
from flightrec.detectors.tools import no_tool_use, text_tool_call
from flightrec.models import Step


def test_loop_flags_same_call_three_times():
    steps = [tool_step(i) for i in range(3)]
    (flag,) = loop(context(steps))
    assert flag.detector == "loop"
    assert flag.step_ids == [100, 101, 102]


def test_loop_ignores_different_arguments_and_two_repeats():
    steps = [
        tool_step(0, args={"q": "a"}),
        tool_step(1, args={"q": "b"}),
        tool_step(2, args={"q": "a"}),
    ]
    assert loop(context(steps)) == []


def test_loop_flags_abab_cycle():
    steps = [tool_step(i, name="read" if i % 2 else "write", args={"i": i % 2}) for i in range(4)]
    (flag,) = loop(context(steps))
    assert "alternating" in flag.message
    assert len(flag.step_ids) == 4


def test_loop_ignores_abc_sequence():
    steps = [tool_step(i, name=n) for i, n in enumerate("abcabc")]
    assert loop(context(steps)) == []


def test_cost_spike_against_median_of_history():
    ctx = context([], run=make_run(cost=1.0), history=history(costs=[0.1, 0.1, 0.2, 0.1, 0.1]))
    (flag,) = cost_spike(ctx)
    assert "median" in flag.message


def test_cost_spike_needs_five_past_runs():
    assert cost_spike(context([], run=make_run(cost=9.0), history=history(costs=[0.1] * 4))) == []


def test_cost_spike_normal_run_is_fine():
    ctx = context([], run=make_run(cost=0.25), history=history(costs=[0.1] * 5))
    assert cost_spike(ctx) == []


def test_cost_cap_flags_without_history():
    (flag,) = cost_spike(context([], run=make_run(cost=2.0), cost_cap=1.0))
    assert "cap" in flag.message


def test_retry_storm_on_consecutive_errors():
    steps = [tool_step(i, args={"i": i}, error="boom") for i in range(3)]
    (flag,) = retry_storm(context(steps))
    assert "3 tool errors in a row" in flag.message


def test_retry_storm_on_same_failing_call_not_consecutive():
    steps = [
        tool_step(0, error="boom"),
        tool_step(1, name="other", args={"x": 1}),
        tool_step(2, error="boom"),
        tool_step(3, name="other", args={"x": 2}),
        tool_step(4, error="boom"),
    ]
    (flag,) = retry_storm(context(steps))
    assert "failed 3 times" in flag.message


def test_retry_storm_ignores_isolated_errors():
    steps = [
        tool_step(0, error="x"),
        tool_step(1, args={"i": 1}),
        tool_step(2, args={"i": 2}, error="y"),
    ]
    assert retry_storm(context(steps)) == []


def test_no_exit_on_step_limit_and_error():
    steps = [llm_step(0)]
    (limit,) = no_exit(context(steps, run=make_run(status="step_limit")))
    assert "step limit" in limit.message
    (failed,) = no_exit(context(steps, run=make_run(status="error", metadata={"error": "Boom: x"})))
    assert "Boom: x" in failed.message


def test_no_exit_when_last_step_is_not_an_answer():
    (flag,) = no_exit(context([llm_step(0, answer=True), tool_step(1)]))
    assert "without a final answer" in flag.message


def test_no_exit_quiet_when_run_ends_with_answer():
    assert no_exit(context([llm_step(0), tool_step(1), llm_step(2, answer=True)])) == []


def test_slow_step_flags_outlier():
    ctx = context([tool_step(0, duration_ms=1000)], history=history(costs=[0] * 5, durations=[100]))
    (flag,) = slow_step(ctx)
    assert flag.step_ids == [100]


def test_slow_step_needs_history_and_real_slowness():
    slow = [tool_step(0, duration_ms=1000)]
    assert slow_step(context(slow, history=history(costs=[0] * 4, durations=[100]))) == []
    fine = [tool_step(0, duration_ms=300)]
    assert slow_step(context(fine, history=history(costs=[0] * 5, durations=[100]))) == []


def test_context_bloat_when_prompt_keeps_growing():
    steps = [llm_step(i, tokens_in=t) for i, t in enumerate([100, 200, 400, 1500])]
    (flag,) = context_bloat(context(steps))
    assert "100 to 1500" in flag.message


def test_context_bloat_requires_growth_every_call_and_4x():
    not_monotonic = [llm_step(i, tokens_in=t) for i, t in enumerate([100, 600, 500, 800])]
    assert context_bloat(context(not_monotonic)) == []
    modest = [llm_step(i, tokens_in=t) for i, t in enumerate([1000, 1500, 2000, 3000])]
    assert context_bloat(context(modest)) == []
    small = [llm_step(i, tokens_in=t) for i, t in enumerate([10, 20, 30, 90])]
    assert context_bloat(context(small)) == []


def test_failing_call_repeated_is_a_retry_storm_not_a_loop():
    steps = [tool_step(i, error="FileNotFoundError") for i in range(4)]
    assert loop(context(steps)) == []
    (flag,) = retry_storm(context(steps))
    assert "4 tool errors in a row" in flag.message


def test_loop_still_flags_repeats_that_sometimes_succeed():
    steps = [tool_step(0, error="timeout"), tool_step(1), tool_step(2)]
    (flag,) = loop(context(steps))
    assert flag.detector == "loop"


TOOLS = [{"type": "function", "function": {"name": n}} for n in ("read_file", "write_file")]


def answer_step(idx: int, content: str) -> Step:
    step = llm_step(idx, answer=True, input={"messages": [], "tools": TOOLS})
    step.output = {"message": {"content": content}}
    return step


def test_text_tool_call_flags_json_call_written_as_text():
    # the real llama3.1 reply: a write_file call whose content mentions read_file(...)
    content = (
        'The correct way to use it is: {"name": "write_file", "parameters":'
        ' {"content": "read_file(path=\'notes.txt\')", "path": "summary.md"}}'
    )
    (flag,) = text_tool_call(context([answer_step(0, content)]))
    assert "write_file call as text" in flag.message


def test_text_tool_call_flags_python_style_call():
    (flag,) = text_tool_call(context([answer_step(0, "read_file(path='notes.txt')")]))
    assert "read_file" in flag.message


def test_text_tool_call_ignores_plain_mentions_and_unknown_tools():
    steps = [
        answer_step(0, "I used read_file to look at the notes, then wrote the summary."),
        answer_step(1, '{"name": "delete_everything"}'),
    ]
    assert text_tool_call(context(steps)) == []


def test_no_tool_use_flags_answer_without_any_tool_call():
    (flag,) = no_tool_use(context([answer_step(0, "Observability means watching agents.")]))
    assert "without calling any of its 2 tools" in flag.message


def test_no_tool_use_quiet_when_tools_ran_or_none_offered_or_text_call_explains_it():
    used = [llm_step(0, input={"tools": TOOLS}), tool_step(1), answer_step(2, "done")]
    no_tools = [llm_step(0, answer=True)]
    text = [answer_step(0, '{"name": "read_file", "arguments": {}}')]
    for steps in (used, no_tools, text):
        assert no_tool_use(context(steps)) == []


# --- detectors added after the study pilot -------------------------------------------------


def final(idx: int, content: str, evidence: list[dict]) -> Step:
    step = llm_step(idx, answer=True, input={"messages": evidence, "tools": TOOLS})
    step.output = {"message": {"content": content}}
    return step


def test_no_exit_flags_an_empty_answer():
    (flag,) = no_exit(context([answer_step(0, "  ")]))
    assert "empty answer" in flag.message


def test_text_tool_call_flags_invented_tool_json():
    (flag,) = text_tool_call(context([answer_step(0, '{"name": "wc", "parameters": {"x": 1}}')]))
    assert "wc, a tool it does not have" in flag.message


def test_ignored_error_when_agent_writes_after_a_failed_read():
    steps = [
        tool_step(0, name="read_file", args={"path": "report.txt"}, error="KeyError: 'report.txt'"),
        tool_step(1, name="write_file", args={"path": "s.md", "content": "summary"}),
    ]
    (flag,) = ignored_error(context(steps))
    assert "read_file failed" in flag.message and "write_file" in flag.message


def test_ignored_error_quiet_when_agent_stops_or_recovers():
    failed = tool_step(0, name="read_file", args={"path": "x"}, error="KeyError")
    stopped = [failed, answer_step(1, "report.txt does not exist")]
    recovered = [failed, tool_step(1, name="read_file", args={"path": "y"}), tool_step(2)]
    assert ignored_error(context(stopped)) == []
    assert ignored_error(context(recovered)) == []


def test_placeholder_arg_flags_placeholders_and_unevaluated_calls():
    for content in ("[item name]\n", "(contents of draft.txt)", 'read_file(path="a.txt")'):
        steps = [
            llm_step(0, input={"tools": TOOLS}),
            tool_step(1, name="write_file", args={"path": "out.txt", "content": content}),
        ]
        (flag,) = placeholder_arg(context(steps))
        assert "write_file was given" in flag.message


def test_placeholder_arg_ignores_real_content():
    steps = [
        llm_step(0, input={"tools": TOOLS}),
        tool_step(1, name="write_file", args={"path": "a.md", "content": "Send the [draft] today"}),
    ]
    assert placeholder_arg(context(steps)) == []


EVIDENCE = [
    {"role": "user", "content": "Who created the Glasswing language?"},
    {"role": "tool", "content": "Glasswing was created by Ada Brandvold in 2031 at Varn."},
]


def test_ungrounded_answer_flags_names_and_numbers_not_in_tool_results():
    steps = [tool_step(0), final(1, "It was created by David Ascher in 1998.", EVIDENCE)]
    (flag,) = ungrounded_answer(context(steps))
    assert "1998" in flag.message and "David" in flag.message


def test_ungrounded_answer_quiet_for_grounded_and_computed_answers():
    grounded = "The language was created by Ada Brandvold in 2031, so 12 years after."
    assert ungrounded_answer(context([tool_step(0), final(1, grounded, EVIDENCE)])) == []
