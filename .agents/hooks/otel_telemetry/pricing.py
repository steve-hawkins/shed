"""Model pricing lookup, GBP cost math, timestamp parsing, and FinOps git context."""

from __future__ import annotations

import datetime as dt
import json
import os
import re
import subprocess
import time
from pathlib import Path
from typing import Any

HOOKS_DIR = Path(__file__).resolve().parent.parent
PRICING_PATH = HOOKS_DIR / "model-pricing.json"
GIT_CACHE_TTL_SECONDS = 30.0

DEFAULT_MODEL_RATES: dict[str, Any] = {
    "system": "google_gemini",
    "input_per_1m": 1.19,
    "cache_read_per_1m": 0.119,
    "output_per_1m": 5.93,
}


def parse_rfc3339_ns(value: str | None, fallback_ns: int) -> int:
    if not isinstance(value, str) or not value:
        return fallback_ns
    try:
        iso = value[:-1] + "+00:00" if value.endswith("Z") else value
        parsed = dt.datetime.fromisoformat(iso)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=dt.timezone.utc)
        return int(parsed.timestamp() * 1_000_000_000)
    except (ValueError, TypeError):
        return fallback_ns


def load_pricing(pricing_path: Path = PRICING_PATH) -> dict[str, Any]:
    try:
        with pricing_path.open("r", encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return {
            "plan_name": "Google AI Pro",
            "plan_monthly_gbp": 18.99,
            "currency": "GBP",
            "models": {"default": dict(DEFAULT_MODEL_RATES)},
        }


def resolve_model_pricing(model: str, pricing_doc: dict[str, Any]) -> dict[str, Any]:
    models = pricing_doc.get("models", {})
    lower = (model or "").lower()
    # Match longest prefix first so more specific entries win.
    for prefix in sorted(models.keys(), key=len, reverse=True):
        if prefix != "default" and lower.startswith(prefix.lower()):
            return models[prefix]
    return models.get("default", dict(DEFAULT_MODEL_RATES))


def calc_cost_gbp(
    input_tokens: int,
    cache_read_tokens: int,
    output_tokens: int,
    rates: dict[str, Any],
) -> tuple[float, float]:
    input_rate = float(rates.get("input_per_1m", 1.19)) / 1_000_000.0
    cache_rate = float(rates.get("cache_read_per_1m", 0.119)) / 1_000_000.0
    output_rate = float(rates.get("output_per_1m", 5.93)) / 1_000_000.0

    est_cost = (
        max(0, input_tokens) * input_rate
        + max(0, cache_read_tokens) * cache_rate
        + max(0, output_tokens) * output_rate
    )
    cache_savings = max(0, cache_read_tokens) * max(0.0, input_rate - cache_rate)
    return round(est_cost, 8), round(cache_savings, 8)


def run_git(cwd: str, *args: str) -> str:
    try:
        out = subprocess.check_output(
            ["git", *args],
            cwd=cwd,
            stderr=subprocess.DEVNULL,
            timeout=0.5,
            text=True,
        )
        return out.strip()
    except Exception:
        return ""


def resolve_finops_context(cwd: str, state: dict[str, Any]) -> dict[str, str]:
    now_s = time.time()
    git_cache = state.get("git_cache")
    if (
        isinstance(git_cache, dict)
        and git_cache.get("cwd") == cwd
        and (now_s - float(git_cache.get("cached_at", 0.0))) < GIT_CACHE_TTL_SECONDS
    ):
        branch = str(git_cache.get("branch") or "unknown")
        git_repo = str(git_cache.get("repo") or "steve-hawkins/shed")
    else:
        branch = run_git(cwd, "rev-parse", "--abbrev-ref", "HEAD") or "unknown"
        remote = run_git(cwd, "config", "--get", "remote.origin.url")
        m_repo = re.search(r"[:/]([^/]+/[^/]+?)(?:\.git)?$", remote)
        git_repo = m_repo.group(1) if m_repo else "steve-hawkins/shed"
        state["git_cache"] = {
            "cwd": cwd,
            "branch": branch,
            "repo": git_repo,
            "cached_at": now_s,
        }

    repo = os.environ.get("SHED_REPO", "").strip() or git_repo

    issue = os.environ.get("SHED_ISSUE", "").strip()
    if not issue:
        m = re.search(r"(?:^|[/_-])(?:issue[/_-]?|#)?(\d+)(?:[/_-]|$)", branch)
        issue = m.group(1) if m else "unassigned"

    lane = os.environ.get("SHED_LANE", "").strip()
    if not lane:
        b = branch.lower()
        if b.startswith(("feat/", "feature/")):
            lane = "feature"
        elif b.startswith(("fix/", "bugfix/", "hotfix/")):
            lane = "bugfix"
        elif b.startswith(("chore/", "ci/", "docs/", "refactor/")):
            lane = "chore"
        else:
            lane = "dev"

    stage = os.environ.get("SHED_STAGE", "").strip() or "interactive"
    attempt = os.environ.get("SHED_ATTEMPT", "").strip() or "1"
    billing_mode = os.environ.get("SHED_BILLING_MODE", "").strip() or "google_ai_pro"

    return {
        "repo": repo,
        "branch": branch,
        "issue": issue,
        "lane": lane,
        "stage": stage,
        "attempt": attempt,
        "billing_mode": billing_mode,
    }
