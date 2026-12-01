"""Incremental privacy-safe transcript step reader and OTLP signal builder."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .otlp import (
    SEVERITY_ERROR,
    SEVERITY_INFO,
    attr_double,
    attr_int,
    attr_str,
    build_log_record,
)
from .pricing import calc_cost_gbp, parse_rfc3339_ns, resolve_model_pricing
from .state import make_id


def read_new_transcript_steps(transcript_path_str: str, last_step_index: int) -> tuple[list[dict[str, Any]], int]:
    if not transcript_path_str:
        return [], last_step_index
    transcript_path = Path(transcript_path_str)
    if not transcript_path.is_file():
        return [], last_step_index

    new_steps: list[dict[str, Any]] = []
    max_step_index = last_step_index
    try:
        with transcript_path.open("r", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    entry = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if not isinstance(entry, dict):
                    continue
                step_idx = entry.get("step_index")
                if isinstance(step_idx, bool) or not isinstance(step_idx, int) or step_idx <= last_step_index:
                    continue
                if step_idx > max_step_index:
                    max_step_index = step_idx
                # Privacy invariant: retain only structured metadata, never prompts/content/args/errors.
                tool_names = []
                for tc in entry.get("tool_calls") or []:
                    if isinstance(tc, dict) and tc.get("name"):
                        tool_names.append(str(tc["name"]))
                new_steps.append(
                    {
                        "step_index": step_idx,
                        "type": str(entry.get("type") or ""),
                        "status": str(entry.get("status") or ""),
                        "created_at": entry.get("created_at"),
                        "model": str(entry.get("model") or ""),
                        "input_tokens": int(entry.get("input_tokens") or 0),
                        "cache_read_tokens": int(entry.get("cache_read_tokens") or 0),
                        "output_tokens": int(entry.get("output_tokens") or 0),
                        "tool_names": tool_names,
                    }
                )
    except OSError:
        return [], last_step_index

    return new_steps, max_step_index


def _build_delta_sum_metric(name: str, unit: str, data_points: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "name": name,
        "unit": unit,
        "sum": {
            "dataPoints": data_points,
            "aggregationTemporality": 1,  # DELTA -> converted by deltatocumulative
            "isMonotonic": True,
        },
    }


def process_new_steps(
    *,
    new_steps: list[dict[str, Any]],
    turn: dict[str, Any],
    ctx: dict[str, str],
    conversation_id: str,
    fallback_model: str,
    pricing_doc: dict[str, Any],
    common_metric_attrs: list[dict[str, Any]],
    now_ns: int,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    """Build incremental child spans, delta metrics, and structured logs for new steps."""
    planner_steps = [s for s in new_steps if s["type"] == "PLANNER_RESPONSE"]
    tool_result_ok = sum(1 for s in new_steps if s["type"] == "GENERIC" and s["status"] == "DONE")
    tool_result_err = sum(1 for s in new_steps if s["type"] == "GENERIC" and s["status"] == "ERROR")

    if not planner_steps and tool_result_ok == 0 and tool_result_err == 0:
        return [], [], []

    step_times = [parse_rfc3339_ns(s["created_at"], now_ns) for s in new_steps]
    batch_start_ns = min(step_times) if step_times else now_ns
    batch_end_ns = max(max(step_times), now_ns)
    if batch_end_ns <= batch_start_ns:
        batch_end_ns = batch_start_ns + 1_000_000

    # Anchor the turn's start_ns to the earliest step timestamp observed in this turn.
    if not turn["has_activity"] or batch_start_ns < int(turn.get("start_ns", now_ns)):
        turn["start_ns"] = batch_start_ns

    trace_id = turn["trace_id"]
    parent_span_id = turn["parent_span_id"]

    per_model: dict[str, dict[str, Any]] = {}
    tool_counts_by_name: dict[str, int] = {}
    child_spans: list[dict[str, Any]] = []
    log_records: list[dict[str, Any]] = []

    for idx, step in enumerate(planner_steps):
        model = step["model"] or fallback_model
        rates = resolve_model_pricing(model, pricing_doc)
        inp = step["input_tokens"]
        cache_r = step["cache_read_tokens"]
        outp = step["output_tokens"]
        cost_gbp, savings_gbp = calc_cost_gbp(inp, cache_r, outp, rates)

        turn["has_activity"] = True
        turn["primary_model"] = model
        turn["input_tokens"] += inp
        turn["cache_read_tokens"] += cache_r
        turn["output_tokens"] += outp
        turn["cost_gbp"] = round(float(turn["cost_gbp"]) + cost_gbp, 8)
        turn["cache_savings_gbp"] = round(float(turn["cache_savings_gbp"]) + savings_gbp, 8)
        turn["llm_calls"] += 1
        turn["tool_calls"] += len(step["tool_names"])

        bucket = per_model.setdefault(
            model,
            {
                "input": 0,
                "cache_read": 0,
                "output": 0,
                "cost_gbp": 0.0,
                "cache_savings_gbp": 0.0,
            },
        )
        bucket["input"] += inp
        bucket["cache_read"] += cache_r
        bucket["output"] += outp
        bucket["cost_gbp"] += cost_gbp
        bucket["cache_savings_gbp"] += savings_gbp

        for tname in step["tool_names"]:
            tool_counts_by_name[tname] = tool_counts_by_name.get(tname, 0) + 1

        step_start_ns = parse_rfc3339_ns(step["created_at"], batch_start_ns)
        if idx + 1 < len(planner_steps):
            next_ns = parse_rfc3339_ns(planner_steps[idx + 1]["created_at"], batch_end_ns)
            step_end_ns = max(step_start_ns + 1_000_000, min(next_ns, batch_end_ns))
        else:
            step_end_ns = max(step_start_ns + 1_000_000, batch_end_ns)

        child_span_id = make_id(f"{trace_id}:step:{step['step_index']}", 16)
        child_spans.append(
            {
                "traceId": trace_id,
                "spanId": child_span_id,
                "parentSpanId": parent_span_id,
                "name": f"gen_ai.chat {model}",
                "kind": 3,  # SPAN_KIND_CLIENT
                "startTimeUnixNano": str(step_start_ns),
                "endTimeUnixNano": str(step_end_ns),
                "attributes": [
                    attr_str("gen_ai.system", str(rates.get("system", "google_gemini"))),
                    attr_str("gen_ai.operation.name", "chat"),
                    attr_str("gen_ai.request.model", model),
                    attr_int("gen_ai.usage.input_tokens", inp),
                    attr_int("gen_ai.usage.output_tokens", outp),
                    attr_int("gen_ai.usage.cache_read_input_tokens", cache_r),
                    attr_double("shed.cost.estimated_gbp", cost_gbp),
                    attr_double("shed.cost.cache_savings_gbp", savings_gbp),
                    attr_int("shed.step_index", step["step_index"]),
                    attr_int("shed.tool_calls.count", len(step["tool_names"])),
                ],
                "status": {"code": 1 if step["status"] != "ERROR" else 2},
            }
        )

        tools_label = ",".join(step["tool_names"]) if step["tool_names"] else "none"
        log_records.append(
            build_log_record(
                now_ns=step_end_ns,
                ctx=ctx,
                conversation_id=conversation_id,
                event_name="llm.completed",
                severity_number=SEVERITY_ERROR if step["status"] == "ERROR" else SEVERITY_INFO,
                trace_id=trace_id,
                span_id=child_span_id,
                body=(
                    f"[{ctx['stage']} #{ctx['issue']}] llm.completed {model} "
                    f"(step={step['step_index']}, in={inp}, cache={cache_r}, out={outp}, "
                    f"tools={tools_label}, cost=£{cost_gbp:.4f})"
                ),
                extra_attrs=[
                    attr_str("gen_ai.request.model", model),
                    attr_int("shed.step_index", step["step_index"]),
                    attr_int("gen_ai.usage.input_tokens", inp),
                    attr_int("gen_ai.usage.cache_read_input_tokens", cache_r),
                    attr_int("gen_ai.usage.output_tokens", outp),
                    attr_int("shed.tool_calls.count", len(step["tool_names"])),
                    attr_str("shed.tool_calls.names", tools_label),
                    attr_double("shed.cost.estimated_gbp", cost_gbp),
                ],
            )
        )

    if tool_result_ok > 0 or tool_result_err > 0:
        turn["has_activity"] = True
    turn["tool_ok"] += tool_result_ok
    turn["tool_err"] += tool_result_err

    token_points: list[dict[str, Any]] = []
    cost_points: list[dict[str, Any]] = []
    savings_points: list[dict[str, Any]] = []

    for model, stats in per_model.items():
        model_attrs = [*common_metric_attrs, attr_str("model", model)]
        for token_type, count in (
            ("input", stats["input"]),
            ("cache_read", stats["cache_read"]),
            ("output", stats["output"]),
        ):
            if count > 0:
                token_points.append(
                    {
                        "attributes": [*model_attrs, attr_str("token_type", token_type)],
                        "startTimeUnixNano": str(batch_start_ns),
                        "timeUnixNano": str(batch_end_ns),
                        "asInt": str(int(count)),
                    }
                )
        if stats["cost_gbp"] > 0:
            cost_points.append(
                {
                    "attributes": model_attrs,
                    "startTimeUnixNano": str(batch_start_ns),
                    "timeUnixNano": str(batch_end_ns),
                    "asDouble": round(float(stats["cost_gbp"]), 8),
                }
            )
        if stats["cache_savings_gbp"] > 0:
            savings_points.append(
                {
                    "attributes": model_attrs,
                    "startTimeUnixNano": str(batch_start_ns),
                    "timeUnixNano": str(batch_end_ns),
                    "asDouble": round(float(stats["cache_savings_gbp"]), 8),
                }
            )

    tool_points: list[dict[str, Any]] = [
        {
            "attributes": [*common_metric_attrs, attr_str("tool_name", tname), attr_str("status", "invoked")],
            "startTimeUnixNano": str(batch_start_ns),
            "timeUnixNano": str(batch_end_ns),
            "asInt": str(int(count)),
        }
        for tname, count in tool_counts_by_name.items()
    ]
    if tool_result_err > 0:
        tool_points.append(
            {
                "attributes": [*common_metric_attrs, attr_str("tool_name", "any"), attr_str("status", "error")],
                "startTimeUnixNano": str(batch_start_ns),
                "timeUnixNano": str(batch_end_ns),
                "asInt": str(int(tool_result_err)),
            }
        )

    metrics_list: list[dict[str, Any]] = []
    if token_points:
        metrics_list.append(_build_delta_sum_metric("shed.ai.tokens", "{token}", token_points))
    if cost_points:
        metrics_list.append(_build_delta_sum_metric("shed.ai.estimated_cost_gbp", "GBP", cost_points))
    if savings_points:
        metrics_list.append(_build_delta_sum_metric("shed.ai.cache_savings_gbp", "GBP", savings_points))
    if tool_points:
        metrics_list.append(_build_delta_sum_metric("shed.ai.tool_calls", "{call}", tool_points))

    return child_spans, metrics_list, log_records
