"""Convert a recorded run into OpenTelemetry spans using gen_ai.* attributes."""

from __future__ import annotations

import sys

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, ConsoleSpanExporter, SpanExporter
from opentelemetry.trace import Status, StatusCode

from flightrec.models import LLM, Run, Step, canonical_json

_NS = 1_000_000_000


def otlp_exporter() -> SpanExporter:
    """OTLP/HTTP exporter, configured by the standard OTEL_EXPORTER_OTLP_* variables."""
    try:
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    except ImportError as exc:
        raise RuntimeError("OTLP export needs: pip install 'flightrec[otlp]'") from exc
    return OTLPSpanExporter()


def console_exporter() -> SpanExporter:
    return ConsoleSpanExporter(out=sys.stdout)


def export_run(run: Run, steps: list[Step], exporter: SpanExporter) -> None:
    """Send one root span for the run and one child span per step to the exporter."""
    provider = TracerProvider(resource=Resource.create({"service.name": "flightrec"}))
    # one batch, flushed by shutdown(): a single OTLP request per run instead of one per span
    provider.add_span_processor(BatchSpanProcessor(exporter))
    tracer = provider.get_tracer("flightrec")
    root_start = int(run.started_at * _NS)
    root = tracer.start_span(
        f"invoke_agent {run.agent}",
        start_time=root_start,
        attributes={
            "gen_ai.operation.name": "invoke_agent",
            "gen_ai.agent.name": run.agent,
            "flightrec.run_id": run.id or 0,
            "flightrec.status": run.status,
            "flightrec.cost_usd": run.total_cost,
        },
    )
    context = trace.set_span_in_context(root)
    for step in steps:
        start = int(step.started_at * _NS)
        span = tracer.start_span(
            _span_name(step), context=context, start_time=start, attributes=_attributes(step)
        )
        if step.error:
            span.set_status(Status(StatusCode.ERROR, step.error))
        span.end(end_time=start + int(step.duration_ms * 1_000_000))
    if run.status == "error":
        root.set_status(Status(StatusCode.ERROR, str(run.metadata.get("error", ""))))
    root.end(end_time=int((run.ended_at or run.started_at) * _NS))
    provider.shutdown()


def _span_name(step: Step) -> str:
    return f"chat {step.model}" if step.type == LLM else f"execute_tool {step.name}"


def _attributes(step: Step) -> dict[str, str | int | float]:
    attrs: dict[str, str | int | float] = {
        "flightrec.step_index": step.idx,
        "flightrec.cost_usd": step.cost,
    }
    if step.type == LLM:
        attrs |= {
            "gen_ai.operation.name": "chat",
            "gen_ai.request.model": step.model or "",
            "gen_ai.usage.input_tokens": step.tokens_in,
            "gen_ai.usage.output_tokens": step.tokens_out,
        }
    else:
        attrs |= {
            "gen_ai.operation.name": "execute_tool",
            "gen_ai.tool.name": step.name,
            "gen_ai.tool.call.arguments": canonical_json(step.input),
            "gen_ai.tool.call.result": canonical_json(step.output),
        }
    if step.error:
        attrs["error.type"] = step.error.split(":")[0]
    return attrs
