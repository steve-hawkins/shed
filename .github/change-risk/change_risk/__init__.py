"""Shed Deterministic Change Risk & Well-Architected Framework Scorer package."""

from __future__ import annotations

from .git_diff import _parse_unified_diff, collect_git_diff, resolve_repo_root
from .models import (
    DEFAULT_POLICY_PATH,
    EMPTY_TREE_SHA,
    PILLAR_ORDER,
    STICKY_MARKER,
    TIER_ICONS,
    ChangeRiskError,
    DiffCollection,
    FileDiff,
    PillarEvidence,
    PillarResult,
    ProjectNode,
    load_policy,
    matches_any_glob,
    matches_glob,
    normalize_posix,
    tier_for_score,
)
from .pillars import evaluate_pillars
from .project_graph import build_project_graph, compute_blast_radius, compute_impact_areas
from .renderers import render_json, render_markdown, render_summary
from .scoring import compute_size_metrics, compute_verification_gap, score_change

__all__ = [
    "ChangeRiskError",
    "DEFAULT_POLICY_PATH",
    "DiffCollection",
    "EMPTY_TREE_SHA",
    "FileDiff",
    "PILLAR_ORDER",
    "PillarEvidence",
    "PillarResult",
    "ProjectNode",
    "STICKY_MARKER",
    "TIER_ICONS",
    "_parse_unified_diff",
    "build_project_graph",
    "collect_git_diff",
    "compute_blast_radius",
    "compute_impact_areas",
    "compute_size_metrics",
    "compute_verification_gap",
    "evaluate_pillars",
    "load_policy",
    "matches_any_glob",
    "matches_glob",
    "normalize_posix",
    "render_json",
    "render_markdown",
    "render_summary",
    "resolve_repo_root",
    "score_change",
    "tier_for_score",
]
