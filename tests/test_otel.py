import pytest
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.trace import StatusCode

import flightrec
from flightrec.fake_llm import FakeClient, Reply, scripted
from flightrec.otel import export_run


def test_export_run_emits_root_and_gen_ai_child_spans(store, config):
    client = flightrec.instrument(FakeClient(scripted(Reply(content="hi"))))

    @flightrec.tool
    def boom(x: int) -> None:
        raise ValueError("bad")

    with flightrec.run("task", agent="agent-x", config=config):
        client.chat.completions.create(
            model="fake-model", messages=[{"role": "user", "content": "q"}]
        )
        with pytest.raises(ValueError):
            boom(1)

    run = store.list_runs()[0]
    exporter = InMemorySpanExporter()
    export_run(run, store.get_steps(run.id), exporter)

    spans = {s.name: s for s in exporter.get_finished_spans()}
    root = spans["invoke_agent agent-x"]
    chat = spans["chat fake-model"]
    tool = spans["execute_tool boom"]
    assert chat.parent.span_id == tool.parent.span_id == root.context.span_id
    assert chat.attributes["gen_ai.operation.name"] == "chat"
    assert chat.attributes["gen_ai.usage.input_tokens"] > 0
    assert tool.attributes["gen_ai.tool.name"] == "boom"
    assert tool.status.status_code == StatusCode.ERROR


def test_otlp_export_sends_one_request_with_every_span(store, config, monkeypatch):
    """Send a run to a stub OTLP/HTTP collector and decode what arrives."""
    import http.server
    import threading

    trace_pb2 = pytest.importorskip(
        "opentelemetry.proto.collector.trace.v1.trace_service_pb2",
        reason="needs the otlp extra",
    )
    from flightrec.otel import otlp_exporter

    received: list[list[str]] = []

    class Collector(http.server.BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            request = trace_pb2.ExportTraceServiceRequest()
            request.ParseFromString(self.rfile.read(int(self.headers["Content-Length"])))
            received.append(
                [
                    span.name
                    for resource in request.resource_spans
                    for scope in resource.scope_spans
                    for span in scope.spans
                ]
            )
            self.send_response(200)
            self.end_headers()

        def log_message(self, *args: object) -> None:
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Collector)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_ENDPOINT", f"http://127.0.0.1:{server.server_port}")
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")

    @flightrec.tool
    def lookup(q: str) -> str:
        return q

    with flightrec.run("task", agent="agent-x", config=config):
        lookup("a")
        lookup("b")

    run = store.list_runs()[0]
    try:
        export_run(run, store.get_steps(run.id), otlp_exporter())
    finally:
        server.shutdown()

    assert len(received) == 1
    assert sorted(received[0]) == [
        "execute_tool lookup",
        "execute_tool lookup",
        "invoke_agent agent-x",
    ]
