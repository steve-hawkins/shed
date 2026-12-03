"""Change size, verification gap penalty, and composite risk scoring."""

from __future__ import annotations

import datetime as dt
import math
import posixpath
import re
from typing import Any

from .models import PILLAR_ORDER, DiffCollection, FileDiff, ProjectNode, matches_any_glob, tier_for_score
from .pillars import evaluate_pillars
from .project_graph import compute_blast_radius, compute_impact_areas


def _saturate(value: float, saturation: float) -> float:
    if value <= 0 or saturation <= 0:
        return 0.0
    return min(1.0, 1.0 - math.exp(-2.2 * value / saturation))


def compute_size_metrics(files: tuple[FileDiff, ...], policy: dict[str, Any]) -> dict[str, Any]:
    ignored_globs = policy.get("ignored_churn_globs", [])
    cal = policy["size_calibration"]

    total_additions = 0
    total_deletions = 0
    effective_additions = 0
    effective_deletions = 0
    ignored_files = 0
    binary_files = 0
    added_files = 0
    modified_files = 0
    deleted_files = 0
    effective_deleted_files = 0
    renamed_files = 0
    dirs: set[str] = set()

    for f in files:
        total_additions += f.additions
        total_deletions += f.deletions
        if f.status == "A":
            added_files += 1
        elif f.status == "D":
            deleted_files += 1
        elif f.status in ("R", "C"):
            renamed_files += 1
        else:
            modified_files += 1

        if f.is_binary:
            binary_files += 1
            ignored_files += 1
            continue

        if matches_any_glob(f.path, ignored_globs):
            ignored_files += 1
            continue

        if f.status == "D":
            effective_deleted_files += 1
        effective_additions += f.additions
        effective_deletions += f.deletions
        parent = posixpath.dirname(f.path) or "."
        dirs.add(parent)

    effective_churn = effective_additions + effective_deletions
    effective_file_count = len(files) - ignored_files

    churn_norm = _saturate(effective_churn, float(cal.get("churn_saturation_lines", 600)))
    files_norm = _saturate(effective_file_count, float(cal.get("files_saturation_count", 20)))
    dirs_norm = _saturate(len(dirs), float(cal.get("dirs_saturation_count", 10)))
    del_norm = _saturate(effective_deleted_files, float(cal.get("deletions_saturation_count", 8)))

    raw = (
        float(cal.get("churn_weight", 0.45)) * churn_norm
        + float(cal.get("files_weight", 0.25)) * files_norm
        + float(cal.get("dirs_weight", 0.20)) * dirs_norm
        + float(cal.get("deletions_weight", 0.10)) * del_norm
    ) * 100.0

    score = int(max(0, min(100, round(raw)))) if files else 0

    return {
        "score": score,
        "files_changed": len(files),
        "effective_files_changed": effective_file_count,
        "ignored_or_binary_files": ignored_files,
        "binary_files": binary_files,
        "files_added": added_files,
        "files_modified": modified_files,
        "files_deleted": deleted_files,
        "files_renamed": renamed_files,
        "total_additions": total_additions,
        "total_deletions": total_deletions,
        "effective_additions": effective_additions,
        "effective_deletions": effective_deletions,
        "effective_churn": effective_churn,
        "distinct_directories": len(dirs),
    }


def compute_verification_gap(files: tuple[FileDiff, ...], policy: dict[str, Any]) -> dict[str, Any]:
    cfg = policy["verification_gap"]
    min_lines = int(cfg.get("min_non_blank_lines", 25))
    max_penalty = int(cfg.get("max_penalty", 15))

    penalty = 0
    reasons: list[str] = []
    gaps: list[dict[str, Any]] = []

    # 1. .NET production code vs tests/**
    dotnet_prod_files = [f for f in files if matches_any_glob(f.path, cfg["dotnet_prod_globs"])]
    dotnet_test_files = [f for f in files if matches_any_glob(f.path, cfg["dotnet_test_globs"])]
    dotnet_prod_nb = sum(f.non_blank_churn for f in dotnet_prod_files)

    if dotnet_prod_nb >= min_lines and not dotnet_test_files:
        pts = int(cfg.get("dotnet_missing_tests_penalty", 10))
        penalty += pts
        msg = f"Substantive production change ({dotnet_prod_nb} non-blank lines under src/) with no updates under tests/."
        reasons.append(msg)
        gaps.append(
            {"id": "dotnet-missing-tests", "points": pts, "reason": msg, "files": [f.path for f in dotnet_prod_files]}
        )

    # Detect deleted test files or net assertion removal without replacement test additions
    deleted_test_files = [f for f in dotnet_test_files if f.status == "D"]
    added_test_files = [f for f in dotnet_test_files if f.status == "A"]
    assert_added = sum(
        1 for f in dotnet_test_files for line in f.added_lines if re.search(r"\bAssert\.", line)
    )
    assert_removed = sum(
        1 for f in dotnet_test_files for line in f.removed_lines if re.search(r"\bAssert\.", line)
    )

    if (deleted_test_files and not added_test_files) or (assert_removed >= 2 and assert_added == 0):
        pts = int(cfg.get("dotnet_test_deletion_penalty", 8))
        penalty += pts
        msg = "Test files or assertions were removed under tests/ without replacement coverage."
        reasons.append(msg)
        gaps.append(
            {
                "id": "dotnet-test-deletion",
                "points": pts,
                "reason": msg,
                "files": [f.path for f in (deleted_test_files or dotnet_test_files)],
            }
        )

    # 2. Factory automation scripts vs matching test / smoke-test suites
    factory_pts = int(cfg.get("factory_missing_tests_penalty", 8))
    for group in cfg.get("factory_script_groups", []):
        script_globs = group.get("script_globs", [])
        exclude_globs = group.get("exclude_globs", [])
        test_globs = group.get("test_globs", [])

        touched_scripts = [
            f
            for f in files
            if matches_any_glob(f.path, script_globs)
            and not (exclude_globs and matches_any_glob(f.path, exclude_globs))
        ]
        if not touched_scripts:
            continue
        script_nb = sum(f.non_blank_churn for f in touched_scripts)
        if script_nb < min_lines:
            continue
        touched_tests = [f for f in files if f.status != "D" and matches_any_glob(f.path, test_globs)]
        if not touched_tests:
            penalty += factory_pts
            msg = (
                f"Substantive factory script change in {group['label']} "
                f"({script_nb} non-blank lines) without matching test/smoke-test updates."
            )
            reasons.append(msg)
            gaps.append(
                {
                    "id": f"factory-missing-tests-{group['id']}",
                    "points": factory_pts,
                    "reason": msg,
                    "files": [f.path for f in touched_scripts],
                }
            )

    clamped = min(max_penalty, penalty)
    return {
        "penalty": clamped,
        "dotnet_prod_non_blank_lines": dotnet_prod_nb,
        "dotnet_test_files_changed": len(dotnet_test_files),
        "reasons": reasons,
        "gaps": gaps,
    }


def score_change(
    diff: DiffCollection,
    projects: dict[str, ProjectNode],
    policy: dict[str, Any],
) -> dict[str, Any]:
    files = diff.files
    impact_areas = compute_impact_areas(files, policy)
    size = compute_size_metrics(files, policy)
    blast_radius = compute_blast_radius(files, projects, impact_areas, policy)
    verification_gap = compute_verification_gap(files, policy)
    pillars = evaluate_pillars(files, blast_radius, verification_gap, policy)

    pillar_scores = sorted((p.score for p in pillars.values()), reverse=True)
    max_p = pillar_scores[0] if pillar_scores else 0
    top2_avg = (pillar_scores[0] + pillar_scores[1]) / 2.0 if len(pillar_scores) >= 2 else float(max_p)
    mean_p = sum(pillar_scores) / float(len(pillar_scores)) if pillar_scores else 0.0

    agg = policy["pillar_aggregation"]
    pillar_composite = int(
        round(
            float(agg["max_weight"]) * max_p
            + float(agg["top2_weight"]) * top2_avg
            + float(agg["mean_weight"]) * mean_p
        )
    )

    weights = policy["weights"]
    raw_score = (
        int(
            round(
                float(weights["size"]) * size["score"]
                + float(weights["blast_radius"]) * blast_radius["score"]
                + float(weights["pillar_composite"]) * pillar_composite
                + verification_gap["penalty"]
            )
        )
        if files
        else 0
    )

    # Escalation floors
    floors_cfg = policy["escalation_floors"]
    applied_floor = 0
    escalations: list[dict[str, Any]] = []

    if blast_radius["control_plane_touched"]:
        cp_floor = int(floors_cfg["control_plane_floor"])
        applied_floor = max(applied_floor, cp_floor)
        escalations.append(
            {
                "id": "control-plane-floor",
                "floor": cp_floor,
                "reason": "Protected control-plane files were modified (owner review required).",
            }
        )

    sp_thresh = int(floors_cfg["single_pillar_threshold"])
    sp_floor = int(floors_cfg["single_pillar_floor"])
    hot_pillars = [p.display_name for p in pillars.values() if p.score >= sp_thresh]
    if hot_pillars:
        applied_floor = max(applied_floor, sp_floor)
        escalations.append(
            {
                "id": "single-pillar-spike",
                "floor": sp_floor,
                "reason": f"WAF pillar(s) >= {sp_thresh}: {', '.join(hot_pillars)}.",
            }
        )

    sec_thresh = int(floors_cfg["security_critical_threshold"])
    br_thresh = int(floors_cfg["blast_radius_critical_threshold"])
    sec_br_floor = int(floors_cfg["security_blast_floor"])
    if pillars["security"].score >= sec_thresh and blast_radius["score"] >= br_thresh:
        applied_floor = max(applied_floor, sec_br_floor)
        escalations.append(
            {
                "id": "security-blast-critical",
                "floor": sec_br_floor,
                "reason": (
                    f"Security ({pillars['security'].score}/100) >= {sec_thresh} "
                    f"combined with Blast Radius ({blast_radius['score']}/100) >= {br_thresh}."
                ),
            }
        )

    overall_score = int(max(applied_floor, min(100, max(0, raw_score)))) if files else 0
    risk_tier = tier_for_score(overall_score, policy)

    # Recommended actions
    actions: list[str] = []
    if blast_radius["control_plane_touched"]:
        actions.append("Confirm explicit human repository owner authorization for control-plane changes (`AGENTS.md` §2).")
    if verification_gap["penalty"] > 0:
        actions.append("Add or update automated tests/smoke-tests covering the modified behavior before merge.")
    if risk_tier in ("High", "Critical"):
        actions.append("Run an independent read-only `critic` audit focusing on all elevated WAF pillars below.")
    elif risk_tier == "Medium":
        actions.append("Review elevated WAF pillar signals and confirm edge-case test coverage.")
    else:
        actions.append("Standard pre-PR verification (`semgrep`, `gitleaks`, `dotnet test`) is sufficient.")

    # Critic qualitative review handoff (metadata-only)
    elevated_threshold = int(policy.get("critic_handoff", {}).get("elevated_pillar_threshold", 25))
    elevated_pillars: list[dict[str, Any]] = []
    for key in PILLAR_ORDER:
        p = pillars[key]
        if p.score >= elevated_threshold:
            elevated_pillars.append(
                {
                    "pillar": p.key,
                    "display_name": p.display_name,
                    "score": p.score,
                    "tier": p.tier,
                    "scopes": list(p.scopes_triggered),
                    "top_rules": [e.rule_id for e in p.evidence[:4]],
                    "review_prompts": list(p.review_prompts),
                }
            )

    # Flat metrics block for future OTel / Grafana ingestion
    flat_metrics: dict[str, Any] = {
        "overall_score": overall_score,
        "raw_score": raw_score,
        "applied_floor": applied_floor,
        "risk_tier": risk_tier,
        "size_score": size["score"],
        "blast_radius_score": blast_radius["score"],
        "blast_radius_scope": blast_radius["scope_label"],
        "pillar_composite_score": pillar_composite,
        "verification_gap_penalty": verification_gap["penalty"],
        "files_changed": size["files_changed"],
        "effective_churn": size["effective_churn"],
        "impacted_prod_projects": len(blast_radius["impacted_prod_projects"]),
        "verification_scope_test_projects": len(blast_radius["verification_scope_test_projects"]),
        "control_plane_touched": blast_radius["control_plane_touched"],
        "solution_wide_touched": blast_radius["solution_wide_touched"],
    }
    for key in PILLAR_ORDER:
        flat_metrics[f"pillar_{key}_score"] = pillars[key].score

    serialized_pillars: dict[str, Any] = {}
    for key in PILLAR_ORDER:
        p = pillars[key]
        serialized_pillars[key] = {
            "display_name": p.display_name,
            "score": p.score,
            "tier": p.tier,
            "scopes_triggered": list(p.scopes_triggered),
            "evidence": [
                {
                    "rule_id": e.rule_id,
                    "points": e.points,
                    "scope": e.scope,
                    "reason": e.reason,
                    "files": list(e.files),
                }
                for e in p.evidence
            ],
            "review_prompts": list(p.review_prompts),
        }

    return {
        "schema_version": str(policy.get("schema_version", "1.0")),
        "generated_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "diff_scope": {
            "mode": diff.mode,
            "base_ref": diff.base_ref,
            "head_ref": diff.head_ref,
        },
        "overall_score": overall_score,
        "raw_score": raw_score,
        "applied_floor": applied_floor,
        "risk_tier": risk_tier,
        "escalations": escalations,
        "metrics": flat_metrics,
        "components": {
            "size": size,
            "blast_radius": blast_radius,
            "pillar_composite_score": pillar_composite,
            "verification_gap": verification_gap,
        },
        "impact_areas": impact_areas,
        "pillars": serialized_pillars,
        "recommended_actions": actions,
        "critic_handoff": {
            "policy": "read-only-deterministic-input",
            "elevated_pillar_threshold": elevated_threshold,
            "elevated_pillars": elevated_pillars,
            "impacted_prod_projects": blast_radius["impacted_prod_projects"],
            "verification_scope_test_projects": blast_radius["verification_scope_test_projects"],
            "runtime_layers_crossed": blast_radius["runtime_layers_crossed"],
            "control_plane_touched": blast_radius["control_plane_touched"],
        },
    }
