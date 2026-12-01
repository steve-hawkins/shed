"""Locked atomic state persistence and turn lifecycle tracking."""

from __future__ import annotations

import contextlib
import fcntl
import hashlib
import json
import os
import tempfile
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

DEFAULT_STATE_DIR = "/tmp/shed-agy-otel-state"


def make_id(seed: str, length: int) -> str:
    return hashlib.sha256(seed.encode("utf-8")).hexdigest()[:length]


def state_file_for(conversation_id: str) -> Path:
    state_dir = Path(os.environ.get("SHED_OTEL_STATE_DIR", DEFAULT_STATE_DIR))
    state_dir.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256(conversation_id.encode("utf-8")).hexdigest()[:32]
    return state_dir / f"{digest}.json"


@contextlib.contextmanager
def state_lock(state_path: Path) -> Iterator[None]:
    """Acquire an exclusive advisory lock around state file read-modify-write."""
    lock_path = state_path.with_suffix(".lock")
    lock_fh = None
    try:
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        lock_fh = lock_path.open("a+", encoding="utf-8")
        fcntl.flock(lock_fh.fileno(), fcntl.LOCK_EX)
    except OSError:
        if lock_fh is not None:
            try:
                lock_fh.close()
            except OSError:
                pass
            lock_fh = None
    try:
        yield
    finally:
        if lock_fh is not None:
            try:
                fcntl.flock(lock_fh.fileno(), fcntl.LOCK_UN)
            except OSError:
                pass
            try:
                lock_fh.close()
            except OSError:
                pass


def load_state(state_path: Path) -> dict[str, Any]:
    try:
        with state_path.open("r", encoding="utf-8") as fh:
            data = json.load(fh)
            if isinstance(data, dict):
                data.setdefault("last_step_index", -1)
                data.setdefault("turn_seq", 0)
                data.setdefault("last_event_ns", 0)
                return data
    except Exception:
        pass
    return {"last_step_index": -1, "turn_seq": 0, "last_event_ns": 0}


def save_state(state_path: Path, state: dict[str, Any]) -> None:
    tmp_name: str | None = None
    try:
        state["updated_at"] = int(time.time())
        state_path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=state_path.parent,
            prefix=f".{state_path.stem}.",
            suffix=".tmp",
            delete=False,
        ) as tmp_fh:
            tmp_name = tmp_fh.name
            json.dump(state, tmp_fh)
            tmp_fh.flush()
        os.replace(tmp_name, state_path)
        tmp_name = None
    except Exception:
        if tmp_name:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass


def ensure_turn(state: dict[str, Any], conversation_id: str, now_ns: int) -> dict[str, Any]:
    turn = state.get("turn")
    if isinstance(turn, dict) and turn.get("trace_id") and turn.get("parent_span_id"):
        return turn
    seq = int(state.get("turn_seq", 0)) + 1
    state["turn_seq"] = seq
    trace_id = make_id(f"{conversation_id}:turn:{seq}:{now_ns}", 32)
    parent_span_id = make_id(f"{trace_id}:root", 16)
    turn = {
        "seq": seq,
        "trace_id": trace_id,
        "parent_span_id": parent_span_id,
        "start_ns": now_ns,
        "has_activity": False,
        "primary_model": "",
        "input_tokens": 0,
        "cache_read_tokens": 0,
        "output_tokens": 0,
        "cost_gbp": 0.0,
        "cache_savings_gbp": 0.0,
        "llm_calls": 0,
        "tool_calls": 0,
        "tool_ok": 0,
        "tool_err": 0,
    }
    state["turn"] = turn
    return turn
