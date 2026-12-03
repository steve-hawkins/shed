#!/usr/bin/env python3
"""Antigravity CLI (agy) lifecycle hooks -> OpenTelemetry Collector (OTLP/HTTP JSON).

Thin fail-open CLI dispatcher delegating to the `otel_telemetry` stdlib package.

Privacy invariant:
  Never reads or transmits `content`, `thinking`, `lastUserInput`,
  `tool_calls[].args`, `toolCall.args`, or raw `error` strings. Only structured
  telemetry metadata is exported.

Reliability invariant:
  Always fails open: writes `{}` to stdout and exits 0 so an unreachable
  collector never disrupts an `agy` session.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from otel_telemetry import dispatch_hook_event  # noqa: E402


def emit_empty_and_exit() -> None:
    sys.stdout.write("{}\n")
    sys.stdout.flush()
    sys.exit(0)


def main() -> None:
    raw = sys.stdin.read().strip()
    if not raw:
        emit_empty_and_exit()

    try:
        event = json.loads(raw)
    except json.JSONDecodeError:
        emit_empty_and_exit()

    if isinstance(event, dict):
        dispatch_hook_event(event)

    emit_empty_and_exit()


if __name__ == "__main__":
    try:
        main()
    except Exception:
        emit_empty_and_exit()
