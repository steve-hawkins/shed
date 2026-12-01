"""Hook lifecycle handlers for SessionStart, PreInvocation, PostToolUse, PostInvocation, and Stop."""

from __future__ import annotations

import copy
import os
import time
from pathlib import Path
from typing import Any

from .otlp import (
    DEFAULT_OTLP_ENDPOINT,
    SEVERITY_ERROR,
    SEVERITY_INFO,
    attr_double,
    attr_int,
    attr_str,
    build_active_agents_metric,
    build_common_metric_attrs,
    build_log_record,
    build_resource_attrs,
    post_otlp,
    wrap_logs,
    wrap_metrics,
    wrap_traces,
)
from .pricing import load_pricing, resolve_finops_context
from .state import ensure_turn, load_state, save_state, state_file_for, state_lock
from .transcript import process_new_steps, read_new_transcript_steps


def infer_hook_event(event: dict[str, Any]) -> str:
    hook_name = str(event.get("hookEventName") or "").strip()
    if hook_name:
        return hook_name
    if "terminationReason" in event or "executionNum" in event:
        return "Stop"
    if "toolCall" in event:
        return "PostToolUse"
    if "invocationNum" in event:
        return "PreInvocation"
    return "Stop"


def _touch_turn_state(
    state_path: Path,
    cwd: str,
    conversation_id: str,
    now_ns: int,
) -> tuple[dict[str, str], str, str, int]:
    with state_lock(state_path):
        state = load_state(state_path)
        ctx = resolve_finops_context(cwd, state)
        turn = ensure_turn(state, conversation_id, now_ns)
        trace_id = turn["trace_id"]
        parent_span_id = turn["parent_span_id"]
        prev_ns = int(state.get("last_event_ns") or 0)
        state["last_event_ns"] = max(prev_ns, now_ns)
        save_state(state_path, state)
    return ctx, trace_id, parent_span_id, prev_ns


def _emit_lifecycle_heartbeat(
    *,
    endpoint: str,
    ctx: dict[str, str],
    conversation_id: str,
    now_ns: int,
    log_record: dict[str, Any],
) -> None:
    resource_attrs = build_resource_attrs(ctx)
    common_metric_attrs = build_common_metric_attrs(ctx)
    metrics_list = [build_active_agents_metric(common_metric_attrs, conversation_id, now_ns, 1)]
    post_otlp(endpoint, "/v1/metrics", wrap_metrics(resource_attrs, metrics_list))
    post_otlp(endpoint, "/v1/logs", wrap_logs(resource_attrs, [log_record]))


def handle_session_start(
    *,
    state_path: Path,
    endpoint: str,
    cwd: str,
    conversation_id: str,
    fallback_model: str,
    now_ns: int,
) -> None:
    ctx, trace_id, parent_span_id, _ = _touch_turn_state(state_path, cwd, conversation_id, now_ns)
    log_record = build_log_record(
        now_ns=now_ns,
        ctx=ctx,
        conversation_id=conversation_id,
        event_name="session.started",
        trace_id=trace_id,
        span_id=parent_span_id,
        body=(
            f"[{ctx['stage']} #{ctx['issue']}] session.started "
            f"(branch={ctx['branch']}, model={fallback_model})"
        ),
        extra_attrs=[attr_str("gen_ai.request.model", fallback_model)],
    )
    _emit_lifecycle_heartbeat(
        endpoint=endpoint,
        ctx=ctx,
        conversation_id=conversation_id,
        now_ns=now_ns,
        log_record=log_record,
    )


def handle_pre_invocation(
    *,
    event: dict[str, Any],
    state_path: Path,
    endpoint: str,
    cwd: str,
    conversation_id: str,
    fallback_model: str,
    now_ns: int,
) -> None:
    ctx, trace_id, parent_span_id, _ = _touch_turn_state(state_path, cwd, conversation_id, now_ns)
    inv_num = int(event.get("invocationNum") or 0)
    init_steps = int(event.get("initialNumSteps") or 0)
    log_record = build_log_record(
        now_ns=now_ns,
        ctx=ctx,
        conversation_id=conversation_id,
        event_name="llm.invoking",
        trace_id=trace_id,
        span_id=parent_span_id,
        body=(
            f"[{ctx['stage']} #{ctx['issue']}] llm.invoking "
            f"(invocation={inv_num}, steps={init_steps}, model={fallback_model})"
        ),
        extra_attrs=[
            attr_int("shed.invocation_num", inv_num),
            attr_int("shed.steps.count", init_steps),
            attr_str("gen_ai.request.model", fallback_model),
        ],
    )
    _emit_lifecycle_heartbeat(
        endpoint=endpoint,
        ctx=ctx,
        conversation_id=conversation_id,
        now_ns=now_ns,
        log_record=log_record,
    )


def handle_post_tool_use(
    *,
    event: dict[str, Any],
    state_path: Path,
    endpoint: str,
    cwd: str,
    conversation_id: str,
    now_ns: int,
) -> None:
    ctx, trace_id, parent_span_id, prev_ns = _touch_turn_state(state_path, cwd, conversation_id, now_ns)
    tool_call = event.get("toolCall") if isinstance(event.get("toolCall"), dict) else {}
    # Privacy invariant: never read toolCall.args or raw error text.
    tool_name = str(tool_call.get("name") or "unknown")
    raw_step_idx = event.get("stepIdx")
    step_idx = int(raw_step_idx) if raw_step_idx is not None else -1
    has_error = bool(event.get("error"))
    status_str = "error" if has_error else "ok"
    elapsed_ms = max(0, int((now_ns - prev_ns) / 1_000_000)) if prev_ns > 0 else 0

    log_record = build_log_record(
        now_ns=now_ns,
        ctx=ctx,
        conversation_id=conversation_id,
        event_name="tool.completed",
        severity_number=SEVERITY_ERROR if has_error else SEVERITY_INFO,
        trace_id=trace_id,
        span_id=parent_span_id,
        body=(
            f"[{ctx['stage']} #{ctx['issue']}] tool.completed {tool_name} "
            f"({status_str}, step={step_idx}, ~{elapsed_ms}ms)"
        ),
        extra_attrs=[
            attr_str("shed.tool.name", tool_name),
            attr_str("shed.tool.status", status_str),
            attr_int("shed.step_index", step_idx),
            attr_int("shed.elapsed_ms", elapsed_ms),
        ],
    )
    _emit_lifecycle_heartbeat(
        endpoint=endpoint,
        ctx=ctx,
        conversation_id=conversation_id,
        now_ns=now_ns,
        log_record=log_record,
    )


def handle_post_invocation(
    *,
    state_path: Path,
    endpoint: str,
    cwd: str,
    conversation_id: str,
    transcript_path_str: str,
    fallback_model: str,
    now_ns: int,
) -> None:
    with state_lock(state_path):
        working_state = copy.deepcopy(load_state(state_path))
        ctx = resolve_finops_context(cwd, working_state)
        resource_attrs = build_resource_attrs(ctx)
        common_metric_attrs = build_common_metric_attrs(ctx)
        turn = ensure_turn(working_state, conversation_id, now_ns)
        last_step_index = int(working_state.get("last_step_index", -1))
        new_steps, max_step_index = read_new_transcript_steps(transcript_path_str, last_step_index)

        pricing_doc = load_pricing()
        child_spans, step_metrics, step_logs = process_new_steps(
            new_steps=new_steps,
            turn=turn,
            ctx=ctx,
            conversation_id=conversation_id,
            fallback_model=fallback_model,
            pricing_doc=pricing_doc,
            common_metric_attrs=common_metric_attrs,
            now_ns=now_ns,
        )

        has_step_traces = bool(child_spans)
        has_step_metrics = bool(step_metrics)
        has_step_telemetry = has_step_traces or has_step_metrics

        metrics_to_send = [
            *step_metrics,
            build_active_agents_metric(common_metric_attrs, conversation_id, now_ns, 1),
        ]

        traces_ok = post_otlp(endpoint, "/v1/traces", wrap_traces(resource_attrs, child_spans)) if has_step_traces else True
        metrics_ok = post_otlp(endpoint, "/v1/metrics", wrap_metrics(resource_attrs, metrics_to_send))
        if step_logs:
            post_otlp(endpoint, "/v1/logs", wrap_logs(resource_attrs, step_logs))

        traces_ready = (not has_step_traces) or traces_ok
        metrics_ready = (not has_step_metrics) or metrics_ok
        if (not has_step_telemetry) or (traces_ready and metrics_ready):
            working_state["last_step_index"] = max_step_index
            working_state["last_event_ns"] = max(int(working_state.get("last_event_ns") or 0), now_ns)
            save_state(state_path, working_state)


def _build_turn_completion_payload(
    *,
    turn: dict[str, Any],
    child_spans: list[dict[str, Any]],
    ctx: dict[str, str],
    conversation_id: str,
    fallback_model: str,
    termination_reason: str,
    pricing_doc: dict[str, Any],
    common_metric_attrs: list[dict[str, Any]],
    now_ns: int,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    if not turn.get("has_activity"):
        idle_log = build_log_record(
            now_ns=now_ns,
            ctx=ctx,
            conversation_id=conversation_id,
            event_name="turn.completed",
            severity_number=SEVERITY_ERROR if termination_reason == "ERROR" else SEVERITY_INFO,
            trace_id=turn["trace_id"],
            span_id=turn["parent_span_id"],
            body=f"[{ctx['stage']} #{ctx['issue']}] turn.completed ({termination_reason}, no_llm_steps)",
            extra_attrs=[attr_str("shed.termination_reason", termination_reason)],
        )
        return [], [], idle_log

    turn_start_ns = int(turn.get("start_ns") or now_ns)
    turn_end_ns = max(now_ns, turn_start_ns + 1_000_000)
    turn_duration_s = (turn_end_ns - turn_start_ns) / 1_000_000_000.0
    primary_model = str(turn.get("primary_model") or fallback_model)

    parent_span = {
        "traceId": turn["trace_id"],
        "spanId": turn["parent_span_id"],
        "name": f"agy.turn ({ctx['stage']})",
        "kind": 1,  # SPAN_KIND_INTERNAL
        "startTimeUnixNano": str(turn_start_ns),
        "endTimeUnixNano": str(turn_end_ns),
        "attributes": [
            attr_str("gen_ai.request.model", primary_model),
            attr_int("gen_ai.usage.input_tokens", int(turn["input_tokens"])),
            attr_int("gen_ai.usage.output_tokens", int(turn["output_tokens"])),
            attr_int("gen_ai.usage.cache_read_input_tokens", int(turn["cache_read_tokens"])),
            attr_str("shed.repo", ctx["repo"]),
            attr_str("shed.branch", ctx["branch"]),
            attr_str("shed.issue", ctx["issue"]),
            attr_str("shed.stage", ctx["stage"]),
            attr_str("shed.lane", ctx["lane"]),
            attr_str("shed.attempt", ctx["attempt"]),
            attr_str("shed.billing_mode", ctx["billing_mode"]),
            attr_str("shed.conversation_id", conversation_id),
            attr_str("shed.termination_reason", termination_reason),
            attr_int("shed.llm_calls.count", int(turn["llm_calls"])),
            attr_int("shed.tool_calls.count", int(turn["tool_calls"])),
            attr_int("shed.tool_results.ok", int(turn["tool_ok"])),
            attr_int("shed.tool_results.error", int(turn["tool_err"])),
            attr_double("shed.cost.estimated_gbp", round(float(turn["cost_gbp"]), 8)),
            attr_double("shed.cost.cache_savings_gbp", round(float(turn["cache_savings_gbp"]), 8)),
            attr_double("shed.plan.monthly_gbp", float(pricing_doc.get("plan_monthly_gbp", 18.99))),
        ],
        "status": {"code": 2 if termination_reason == "ERROR" else 1},
    }

    turn_metrics = [
        {
            "name": "shed.ai.turns",
            "unit": "{turn}",
            "sum": {
                "dataPoints": [
                    {
                        "attributes": [
                            *common_metric_attrs,
                            attr_str("model", primary_model),
                            attr_str("termination_reason", termination_reason),
                        ],
                        "startTimeUnixNano": str(turn_start_ns),
                        "timeUnixNano": str(turn_end_ns),
                        "asInt": "1",
                    }
                ],
                "aggregationTemporality": 1,
                "isMonotonic": True,
            },
        },
        {
            "name": "shed.ai.turn_duration_seconds",
            "unit": "s",
            "gauge": {
                "dataPoints": [
                    {
                        "attributes": [*common_metric_attrs, attr_str("model", primary_model)],
                        "timeUnixNano": str(turn_end_ns),
                        "asDouble": round(turn_duration_s, 4),
                    }
                ]
            },
        },
    ]

    turn_log = build_log_record(
        now_ns=turn_end_ns,
        ctx=ctx,
        conversation_id=conversation_id,
        event_name="turn.completed",
        severity_number=SEVERITY_ERROR if termination_reason == "ERROR" else SEVERITY_INFO,
        trace_id=turn["trace_id"],
        span_id=turn["parent_span_id"],
        body=(
            f"[{ctx['stage']} #{ctx['issue']}] turn.completed "
            f"({termination_reason}, llm_calls={turn['llm_calls']}, tools={turn['tool_calls']}, "
            f"err={turn['tool_err']}, cost=£{float(turn['cost_gbp']):.4f}, duration={turn_duration_s:.1f}s)"
        ),
        extra_attrs=[
            attr_str("shed.termination_reason", termination_reason),
            attr_str("gen_ai.request.model", primary_model),
            attr_int("shed.llm_calls.count", int(turn["llm_calls"])),
            attr_int("shed.tool_calls.count", int(turn["tool_calls"])),
            attr_int("shed.tool_results.error", int(turn["tool_err"])),
            attr_double("shed.cost.estimated_gbp", round(float(turn["cost_gbp"]), 8)),
            attr_double("shed.turn_duration_seconds", round(turn_duration_s, 4)),
        ],
    )
    return [parent_span, *child_spans], turn_metrics, turn_log


def handle_stop(
    *,
    event: dict[str, Any],
    state_path: Path,
    endpoint: str,
    cwd: str,
    conversation_id: str,
    transcript_path_str: str,
    fallback_model: str,
    now_ns: int,
) -> None:
    termination_reason = str(event.get("terminationReason") or "UNKNOWN")
    with state_lock(state_path):
        working_state = copy.deepcopy(load_state(state_path))
        ctx = resolve_finops_context(cwd, working_state)
        resource_attrs = build_resource_attrs(ctx)
        common_metric_attrs = build_common_metric_attrs(ctx)
        turn = ensure_turn(working_state, conversation_id, now_ns)
        last_step_index = int(working_state.get("last_step_index", -1))
        new_steps, max_step_index = read_new_transcript_steps(transcript_path_str, last_step_index)

        pricing_doc = load_pricing()
        child_spans, metrics_list, logs_list = process_new_steps(
            new_steps=new_steps,
            turn=turn,
            ctx=ctx,
            conversation_id=conversation_id,
            fallback_model=fallback_model,
            pricing_doc=pricing_doc,
            common_metric_attrs=common_metric_attrs,
            now_ns=now_ns,
        )

        spans_to_send, turn_metrics, turn_log = _build_turn_completion_payload(
            turn=turn,
            child_spans=child_spans,
            ctx=ctx,
            conversation_id=conversation_id,
            fallback_model=fallback_model,
            termination_reason=termination_reason,
            pricing_doc=pricing_doc,
            common_metric_attrs=common_metric_attrs,
            now_ns=now_ns,
        )
        metrics_list.extend(turn_metrics)
        logs_list.append(turn_log)

        has_turn_traces = bool(spans_to_send)
        has_turn_metrics = bool(metrics_list)
        has_turn_telemetry = has_turn_traces or has_turn_metrics

        metrics_to_send = [
            *metrics_list,
            build_active_agents_metric(common_metric_attrs, conversation_id, now_ns, 0),
        ]

        traces_ok = post_otlp(endpoint, "/v1/traces", wrap_traces(resource_attrs, spans_to_send)) if has_turn_traces else True
        metrics_ok = post_otlp(endpoint, "/v1/metrics", wrap_metrics(resource_attrs, metrics_to_send))
        if logs_list:
            post_otlp(endpoint, "/v1/logs", wrap_logs(resource_attrs, logs_list))

        traces_ready = (not has_turn_traces) or traces_ok
        metrics_ready = (not has_turn_metrics) or metrics_ok
        if (not has_turn_telemetry) or (traces_ready and metrics_ready):
            working_state["last_step_index"] = max_step_index
            working_state["last_event_ns"] = max(int(working_state.get("last_event_ns") or 0), now_ns)
            working_state.pop("turn", None)
            save_state(state_path, working_state)


def dispatch_hook_event(event: dict[str, Any]) -> None:
    hook_event = infer_hook_event(event)
    conversation_id = str(event.get("conversationId") or "unknown")
    transcript_path_str = str(event.get("transcriptPath") or "")
    fallback_model = str(event.get("modelName") or "unknown")
    cwd = str(event.get("cwd") or os.getcwd())

    now_ns = time.time_ns()
    state_path = state_file_for(conversation_id)
    endpoint = os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT", DEFAULT_OTLP_ENDPOINT).strip() or DEFAULT_OTLP_ENDPOINT

    if hook_event == "SessionStart":
        handle_session_start(
            state_path=state_path,
            endpoint=endpoint,
            cwd=cwd,
            conversation_id=conversation_id,
            fallback_model=fallback_model,
            now_ns=now_ns,
        )
    elif hook_event == "PreInvocation":
        handle_pre_invocation(
            event=event,
            state_path=state_path,
            endpoint=endpoint,
            cwd=cwd,
            conversation_id=conversation_id,
            fallback_model=fallback_model,
            now_ns=now_ns,
        )
    elif hook_event == "PostToolUse":
        handle_post_tool_use(
            event=event,
            state_path=state_path,
            endpoint=endpoint,
            cwd=cwd,
            conversation_id=conversation_id,
            now_ns=now_ns,
        )
    elif hook_event == "PostInvocation":
        handle_post_invocation(
            state_path=state_path,
            endpoint=endpoint,
            cwd=cwd,
            conversation_id=conversation_id,
            transcript_path_str=transcript_path_str,
            fallback_model=fallback_model,
            now_ns=now_ns,
        )
    else:
        handle_stop(
            event=event,
            state_path=state_path,
            endpoint=endpoint,
            cwd=cwd,
            conversation_id=conversation_id,
            transcript_path_str=transcript_path_str,
            fallback_model=fallback_model,
            now_ns=now_ns,
        )
