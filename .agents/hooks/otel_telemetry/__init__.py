"""Modular OpenTelemetry exporter package for Antigravity CLI (`agy`) hooks."""

from __future__ import annotations

from .handlers import dispatch_hook_event, infer_hook_event
from .otlp import DEFAULT_OTLP_ENDPOINT
from .pricing import calc_cost_gbp, load_pricing, parse_rfc3339_ns, resolve_finops_context, resolve_model_pricing
from .state import ensure_turn, load_state, save_state, state_file_for, state_lock
from .transcript import process_new_steps, read_new_transcript_steps

__all__ = [
    "DEFAULT_OTLP_ENDPOINT",
    "calc_cost_gbp",
    "dispatch_hook_event",
    "ensure_turn",
    "infer_hook_event",
    "load_pricing",
    "load_state",
    "parse_rfc3339_ns",
    "process_new_steps",
    "read_new_transcript_steps",
    "resolve_finops_context",
    "resolve_model_pricing",
    "save_state",
    "state_file_for",
    "state_lock",
]
