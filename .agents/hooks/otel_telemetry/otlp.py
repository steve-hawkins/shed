"""OTLP/HTTP JSON payload builders and fail-open transport."""

from __future__ import annotations

import http.client
import json
import urllib.error
import urllib.request
from typing import Any

DEFAULT_OTLP_ENDPOINT = "http://127.0.0.1:4318"
HTTP_TIMEOUT_SECONDS = 0.5
SCOPE_NAME = "shed.agy.telemetry"
SCOPE_VERSION = "1.1.0"

SEVERITY_INFO = 9
SEVERITY_ERROR = 17


def attr_str(key: str, value: str) -> dict[str, Any]:
    return {"key": key, "value": {"stringValue": str(value)}}


def attr_int(key: str, value: int) -> dict[str, Any]:
    return {"key": key, "value": {"intValue": str(int(value))}}


def attr_double(key: str, value: float) -> dict[str, Any]:
    return {"key": key, "value": {"doubleValue": float(value)}}


def post_otlp(endpoint: str, path: str, payload: dict[str, Any]) -> bool:
    try:
        url = endpoint.rstrip("/") + path
        body = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            url=url,
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT_SECONDS) as resp:
            return 200 <= resp.status < 300
    except (urllib.error.URLError, http.client.HTTPException, TimeoutError, OSError, ValueError):
        return False


def build_resource_attrs(ctx: dict[str, str]) -> list[dict[str, Any]]:
    return [
        attr_str("service.name", "agy-cli"),
        attr_str("service.namespace", "software-factory"),
        attr_str("shed.repo", ctx["repo"]),
        attr_str("shed.billing_mode", ctx["billing_mode"]),
    ]


def build_common_metric_attrs(ctx: dict[str, str]) -> list[dict[str, Any]]:
    return [
        attr_str("repo", ctx["repo"]),
        attr_str("stage", ctx["stage"]),
        attr_str("lane", ctx["lane"]),
        attr_str("issue", ctx["issue"]),
        attr_str("billing_mode", ctx["billing_mode"]),
    ]


def build_active_agents_metric(
    common_metric_attrs: list[dict[str, Any]],
    conversation_id: str,
    now_ns: int,
    active_value: int,
) -> dict[str, Any]:
    return {
        "name": "shed.ai.active_agents",
        "unit": "{agent}",
        "gauge": {
            "dataPoints": [
                {
                    "attributes": [
                        *common_metric_attrs,
                        attr_str("conversation_id", conversation_id),
                    ],
                    "timeUnixNano": str(now_ns),
                    "asInt": str(int(active_value)),
                }
            ]
        },
    }


def build_log_record(
    *,
    now_ns: int,
    ctx: dict[str, str],
    conversation_id: str,
    event_name: str,
    body: str,
    severity_number: int = SEVERITY_INFO,
    trace_id: str = "",
    span_id: str = "",
    extra_attrs: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    severity_text = "ERROR" if severity_number >= SEVERITY_ERROR else "INFO"
    attrs = [
        attr_str("shed.event", event_name),
        attr_str("shed.repo", ctx["repo"]),
        attr_str("shed.branch", ctx["branch"]),
        attr_str("shed.stage", ctx["stage"]),
        attr_str("shed.lane", ctx["lane"]),
        attr_str("shed.issue", ctx["issue"]),
        attr_str("shed.attempt", ctx["attempt"]),
        attr_str("shed.conversation_id", conversation_id),
    ]
    if extra_attrs:
        attrs.extend(extra_attrs)

    record: dict[str, Any] = {
        "timeUnixNano": str(now_ns),
        "observedTimeUnixNano": str(now_ns),
        "severityNumber": severity_number,
        "severityText": severity_text,
        "body": {"stringValue": body},
        "attributes": attrs,
    }
    if trace_id:
        record["traceId"] = trace_id
    if span_id:
        record["spanId"] = span_id
    return record


def wrap_traces(resource_attrs: list[dict[str, Any]], spans: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "resourceSpans": [
            {
                "resource": {"attributes": resource_attrs},
                "scopeSpans": [
                    {
                        "scope": {"name": SCOPE_NAME, "version": SCOPE_VERSION},
                        "spans": spans,
                    }
                ],
            }
        ]
    }


def wrap_metrics(resource_attrs: list[dict[str, Any]], metrics_list: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "resourceMetrics": [
            {
                "resource": {"attributes": resource_attrs},
                "scopeMetrics": [
                    {
                        "scope": {"name": SCOPE_NAME, "version": SCOPE_VERSION},
                        "metrics": metrics_list,
                    }
                ],
            }
        ]
    }


def wrap_logs(resource_attrs: list[dict[str, Any]], log_records: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "resourceLogs": [
            {
                "resource": {"attributes": resource_attrs},
                "scopeLogs": [
                    {
                        "scope": {"name": SCOPE_NAME, "version": SCOPE_VERSION},
                        "logRecords": log_records,
                    }
                ],
            }
        ]
    }
