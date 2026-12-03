"""Core models, glob matching, and risk policy loading."""

from __future__ import annotations

import functools
import json
import posixpath
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

PACKAGE_DIR = Path(__file__).resolve().parent
CHANGE_RISK_DIR = PACKAGE_DIR.parent
DEFAULT_POLICY_PATH = CHANGE_RISK_DIR / "risk-policy.json"
STICKY_MARKER = "<!-- shed-change-risk-report -->"
EMPTY_TREE_SHA = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"

PILLAR_ORDER = (
    "reliability",
    "security",
    "performance_efficiency",
    "operational_excellence",
    "cost_optimisation",
    "sustainability",
)

TIER_ICONS = {
    "Low": "🟢",
    "Medium": "🟡",
    "High": "🟠",
    "Critical": "🔴",
}


@dataclass(frozen=True)
class FileDiff:
    path: str
    status: str  # A, M, D, R, C, T
    additions: int
    deletions: int
    is_binary: bool = False
    is_untracked: bool = False
    old_path: str | None = None
    added_lines: tuple[str, ...] = ()
    removed_lines: tuple[str, ...] = ()

    @property
    def total_churn(self) -> int:
        return self.additions + self.deletions

    @property
    def non_blank_churn(self) -> int:
        if self.added_lines or self.removed_lines:
            added_nb = sum(1 for line in self.added_lines if line.strip())
            removed_nb = sum(1 for line in self.removed_lines if line.strip())
            return added_nb + removed_nb
        return self.total_churn


@dataclass(frozen=True)
class DiffCollection:
    mode: str
    base_ref: str
    head_ref: str
    files: tuple[FileDiff, ...]


@dataclass(frozen=True)
class ProjectNode:
    name: str
    csproj_path: str  # POSIX relative path, e.g. src/web/Shed.Web.csproj
    directory: str  # POSIX relative dir, e.g. src/web
    is_test: bool
    references: tuple[str, ...]  # POSIX csproj_paths this project depends on


@dataclass(frozen=True)
class PillarEvidence:
    rule_id: str
    points: int
    scope: str
    reason: str
    files: tuple[str, ...]


@dataclass(frozen=True)
class PillarResult:
    key: str
    display_name: str
    score: int
    tier: str
    scopes_triggered: tuple[str, ...]
    evidence: tuple[PillarEvidence, ...]
    review_prompts: tuple[str, ...]


@dataclass
class ChangeRiskError(Exception):
    message: str


def normalize_posix(path: str) -> str:
    cleaned = path.replace("\\", "/").strip()
    while cleaned.startswith("./"):
        cleaned = cleaned[2:]
    return posixpath.normpath(cleaned) if cleaned else ""


@functools.lru_cache(maxsize=2048)
def _compile_glob(pattern: str) -> re.Pattern[str]:
    pat = normalize_posix(pattern)
    i = 0
    n = len(pat)
    parts: list[str] = ["^"]
    while i < n:
        ch = pat[i]
        if ch == "*":
            if i + 1 < n and pat[i + 1] == "*":
                if i + 2 < n and pat[i + 2] == "/":
                    parts.append("(?:.*/)?")
                    i += 3
                else:
                    parts.append(".*")
                    i += 2
            else:
                parts.append("[^/]*")
                i += 1
        elif ch == "?":
            parts.append("[^/]")
            i += 1
        else:
            parts.append(re.escape(ch))
            i += 1
    parts.append("$")
    return re.compile("".join(parts))


def matches_glob(path: str, pattern: str) -> bool:
    return bool(_compile_glob(pattern).match(normalize_posix(path)))


def matches_any_glob(path: str, patterns: list[str] | tuple[str, ...]) -> bool:
    norm = normalize_posix(path)
    return any(_compile_glob(p).match(norm) for p in patterns)


def tier_for_score(score: int, policy: dict[str, Any]) -> str:
    for tier in policy["tiers"]:
        if int(tier["min"]) <= score <= int(tier["max"]):
            return str(tier["name"])
    return "Critical" if score > 100 else "Low"


def _load_json_object(path: Path, label: str) -> dict[str, Any]:
    if not path.is_file():
        raise ChangeRiskError(f"{label} file not found: {path}")
    try:
        with path.open("r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, json.JSONDecodeError) as exc:
        raise ChangeRiskError(f"Failed to load {label} {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise ChangeRiskError(f"Invalid {label} schema in {path}")
    return data


def load_policy(policy_path: Path = DEFAULT_POLICY_PATH) -> dict[str, Any]:
    """Load risk policy JSON, composing modular `pillar_files` when configured."""
    resolved_policy = policy_path.resolve()
    policy = _load_json_object(resolved_policy, "risk policy")

    if "pillars" not in policy:
        pillar_files = policy.get("pillar_files")
        if not isinstance(pillar_files, dict) or not pillar_files:
            raise ChangeRiskError(f"Invalid risk policy schema in {resolved_policy}: missing 'pillars' or 'pillar_files'")

        base_dir = resolved_policy.parent
        pillars: dict[str, Any] = {}
        for pillar_key, rel_file in pillar_files.items():
            if not isinstance(rel_file, str) or not rel_file.strip():
                raise ChangeRiskError(f"Invalid pillar file path for '{pillar_key}' in {resolved_policy}")
            try:
                pillar_path = (base_dir / rel_file).resolve()
                pillar_path.relative_to(base_dir)
            except (OSError, ValueError) as exc:
                raise ChangeRiskError(
                    f"Pillar file '{rel_file}' is invalid or escapes policy directory {base_dir}"
                ) from exc
            pillars[str(pillar_key)] = _load_json_object(pillar_path, f"pillar '{pillar_key}'")
        policy["pillars"] = pillars

    if not isinstance(policy.get("pillars"), dict) or not policy["pillars"]:
        raise ChangeRiskError(f"Invalid risk policy schema in {resolved_policy}")
    return policy
