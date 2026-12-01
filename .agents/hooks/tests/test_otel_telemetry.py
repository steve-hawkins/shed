"""Unit tests for modular Antigravity CLI (`agy`) OpenTelemetry hook package."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

HOOKS_DIR = Path(__file__).resolve().parent.parent
if str(HOOKS_DIR) not in sys.path:
    sys.path.insert(0, str(HOOKS_DIR))

from otel_telemetry import (  # noqa: E402
    calc_cost_gbp,
    dispatch_hook_event,
    infer_hook_event,
    load_pricing,
    load_state,
    read_new_transcript_steps,
    resolve_model_pricing,
    state_file_for,
)

ENTRYPOINT = HOOKS_DIR / "otel-telemetry.py"


class TestPricingAndCostMath(unittest.TestCase):
    def test_longest_prefix_matching_and_default_fallback(self) -> None:
        pricing = load_pricing()
        neon_rates = resolve_model_pricing("gemini-4-neon-high", pricing)
        self.assertEqual(neon_rates["input_per_1m"], 1.58)
        self.assertEqual(neon_rates["output_per_1m"], 7.90)

        fallback_rates = resolve_model_pricing("unknown-experimental-model", pricing)
        self.assertEqual(fallback_rates["input_per_1m"], 1.19)

    def test_cost_and_cache_savings_gbp_calculation(self) -> None:
        rates = {"input_per_1m": 2.0, "cache_read_per_1m": 0.2, "output_per_1m": 10.0}
        est_cost, savings = calc_cost_gbp(1_000_000, 500_000, 100_000, rates)
        # 1M * 2.0 + 0.5M * 0.2 + 0.1M * 10.0 = 2.0 + 0.1 + 1.0 = 3.1
        self.assertAlmostEqual(est_cost, 3.1, places=6)
        # 0.5M * (2.0 - 0.2) = 0.9
        self.assertAlmostEqual(savings, 0.9, places=6)

        # Negative token counts are clamped to zero
        zero_cost, zero_savings = calc_cost_gbp(-50, -10, -5, rates)
        self.assertEqual(zero_cost, 0.0)
        self.assertEqual(zero_savings, 0.0)


class TestHookInferenceAndPrivacy(unittest.TestCase):
    def test_infer_hook_event_explicit_and_fallback(self) -> None:
        self.assertEqual(infer_hook_event({"hookEventName": "SessionStart"}), "SessionStart")
        self.assertEqual(infer_hook_event({"toolCall": {"name": "read_file"}}), "PostToolUse")
        self.assertEqual(infer_hook_event({"invocationNum": 1}), "PreInvocation")
        self.assertEqual(infer_hook_event({"terminationReason": "NO_TOOL_CALL"}), "Stop")

    def test_transcript_reader_drops_sensitive_fields(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            transcript = Path(tmp) / "transcript.jsonl"
            transcript.write_text(
                "\n".join(
                    [
                        json.dumps(
                            {
                                "step_index": 0,
                                "type": "USER_INPUT",
                                "status": "DONE",
                                "content": "SECRET_PROMPT_CONTENT",
                                "thinking": "SECRET_THINKING",
                            }
                        ),
                        json.dumps(
                            {
                                "step_index": 1,
                                "type": "PLANNER_RESPONSE",
                                "status": "DONE",
                                "model": "gemini-4-neon-high",
                                "input_tokens": 1200,
                                "cache_read_tokens": 4000,
                                "output_tokens": 300,
                                "tool_calls": [{"name": "read_file", "args": {"Path": "/secret/key.pem"}}],
                                "error": "SECRET_ERROR_BODY",
                            }
                        ),
                    ]
                )
                + "\n",
                encoding="utf-8",
            )
            steps, max_idx = read_new_transcript_steps(str(transcript), -1)
            self.assertEqual(max_idx, 1)
            self.assertEqual(len(steps), 2)
            serialized = json.dumps(steps)
            for forbidden in ("SECRET_PROMPT_CONTENT", "SECRET_THINKING", "/secret/key.pem", "SECRET_ERROR_BODY"):
                self.assertNotIn(forbidden, serialized)
            self.assertEqual(steps[1]["tool_names"], ["read_file"])


class TestLifecycleDispatchAndWatermarking(unittest.TestCase):
    def test_full_lifecycle_emits_otlp_preserves_privacy_and_advances_watermark(self) -> None:
        sent: list[tuple[str, str, dict[str, Any]]] = []

        def fake_post(endpoint: str, path: str, payload: dict[str, Any]) -> bool:
            sent.append((endpoint, path, payload))
            return True

        with tempfile.TemporaryDirectory() as tmp:
            state_dir = Path(tmp) / "state"
            transcript = Path(tmp) / "transcript.jsonl"
            transcript.write_text(
                "\n".join(
                    [
                        json.dumps(
                            {
                                "step_index": 0,
                                "type": "USER_INPUT",
                                "status": "DONE",
                                "created_at": "2026-12-01T15:00:00Z",
                                "content": "TOP_SECRET_PROMPT_123",
                            }
                        ),
                        json.dumps(
                            {
                                "step_index": 1,
                                "type": "PLANNER_RESPONSE",
                                "status": "DONE",
                                "created_at": "2026-12-01T15:00:01Z",
                                "model": "gemini-4-neon-high",
                                "input_tokens": 2000,
                                "cache_read_tokens": 6000,
                                "output_tokens": 400,
                                "tool_calls": [{"name": "edit_file", "args": {"Secret": "TOP_SECRET_ARG_456"}}],
                            }
                        ),
                        json.dumps(
                            {
                                "step_index": 2,
                                "type": "GENERIC",
                                "status": "DONE",
                                "created_at": "2026-12-01T15:00:02Z",
                            }
                        ),
                    ]
                )
                + "\n",
                encoding="utf-8",
            )

            env_patch = {
                "SHED_OTEL_STATE_DIR": str(state_dir),
                "OTEL_EXPORTER_OTLP_ENDPOINT": "http://127.0.0.1:4318",
                "SHED_STAGE": "unit-test",
                "SHED_ISSUE": "42",
                "SHED_LANE": "chore",
            }
            conv_id = "unit-conv-1"
            with mock.patch.dict(os.environ, env_patch, clear=False), mock.patch(
                "otel_telemetry.handlers.post_otlp", side_effect=fake_post
            ):
                dispatch_hook_event(
                    {"hookEventName": "SessionStart", "conversationId": conv_id, "modelName": "gemini-4-neon-high", "cwd": tmp}
                )
                dispatch_hook_event(
                    {
                        "hookEventName": "PreInvocation",
                        "conversationId": conv_id,
                        "modelName": "gemini-4-neon-high",
                        "invocationNum": 1,
                        "initialNumSteps": 1,
                        "cwd": tmp,
                    }
                )
                dispatch_hook_event(
                    {
                        "hookEventName": "PostToolUse",
                        "conversationId": conv_id,
                        "stepIdx": 2,
                        "toolCall": {"name": "edit_file", "args": {"Token": "TOP_SECRET_TOOL_ARG_789"}},
                        "error": "TOP_SECRET_RAW_ERROR_000",
                        "cwd": tmp,
                    }
                )
                dispatch_hook_event(
                    {
                        "hookEventName": "PostInvocation",
                        "conversationId": conv_id,
                        "transcriptPath": str(transcript),
                        "modelName": "gemini-4-neon-high",
                        "cwd": tmp,
                    }
                )

                state_after_inv = load_state(state_file_for(conv_id))
                self.assertEqual(state_after_inv["last_step_index"], 2)
                self.assertIn("turn", state_after_inv)

                dispatch_hook_event(
                    {
                        "hookEventName": "Stop",
                        "conversationId": conv_id,
                        "transcriptPath": str(transcript),
                        "modelName": "gemini-4-neon-high",
                        "terminationReason": "NO_TOOL_CALL",
                        "cwd": tmp,
                    }
                )

                state_after_stop = load_state(state_file_for(conv_id))
                self.assertEqual(state_after_stop["last_step_index"], 2)
                self.assertNotIn("turn", state_after_stop)

            all_payloads = json.dumps([p for _, _, p in sent])
            for forbidden in (
                "TOP_SECRET_PROMPT_123",
                "TOP_SECRET_ARG_456",
                "TOP_SECRET_TOOL_ARG_789",
                "TOP_SECRET_RAW_ERROR_000",
            ):
                self.assertNotIn(forbidden, all_payloads)

            paths = {path for _, path, _ in sent}
            self.assertEqual(paths, {"/v1/traces", "/v1/metrics", "/v1/logs"})
            self.assertIn("software-factory", all_payloads)
            self.assertIn("shed.ai.tokens", all_payloads)
            self.assertIn("shed.ai.turns", all_payloads)

    def test_offline_collector_does_not_advance_watermark(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            state_dir = Path(tmp) / "state"
            transcript = Path(tmp) / "transcript.jsonl"
            transcript.write_text(
                json.dumps(
                    {
                        "step_index": 0,
                        "type": "GENERIC",
                        "status": "ERROR",
                        "created_at": "2026-12-01T15:00:00Z",
                    }
                )
                + "\n",
                encoding="utf-8",
            )
            conv_id = "offline-conv"
            env_patch = {"SHED_OTEL_STATE_DIR": str(state_dir)}
            with mock.patch.dict(os.environ, env_patch, clear=False), mock.patch(
                "otel_telemetry.handlers.post_otlp", return_value=False
            ):
                dispatch_hook_event(
                    {
                        "hookEventName": "PostInvocation",
                        "conversationId": conv_id,
                        "transcriptPath": str(transcript),
                        "cwd": tmp,
                    }
                )
                state = load_state(state_file_for(conv_id))
                self.assertEqual(state["last_step_index"], -1)

    def test_cli_entrypoint_fails_open_on_malformed_json(self) -> None:
        proc = subprocess.run(
            [sys.executable, str(ENTRYPOINT)],
            input="{not valid json",
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0)
        self.assertEqual(proc.stdout.strip(), "{}")


if __name__ == "__main__":
    unittest.main()
