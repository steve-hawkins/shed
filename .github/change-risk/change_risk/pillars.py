"""Well-Architected Framework six-pillar evaluation."""

from __future__ import annotations

import re
from typing import Any

from .models import PILLAR_ORDER, FileDiff, PillarEvidence, PillarResult, matches_any_glob, tier_for_score


def _scale_rule_points(weight: int, max_points: int, distinct_file_count: int) -> int:
    if distinct_file_count <= 0:
        return 0
    extra = (distinct_file_count - 1) * max(2, round(weight * 0.25))
    return min(max_points, weight + extra)


def evaluate_pillars(
    files: tuple[FileDiff, ...],
    blast_radius: dict[str, Any],
    verification_gap: dict[str, Any],
    policy: dict[str, Any],
) -> dict[str, PillarResult]:
    results: dict[str, PillarResult] = {}

    src_effective_churn = sum(
        f.total_churn
        for f in files
        if f.path.startswith("src/") and not f.is_binary and not matches_any_glob(f.path, policy["ignored_churn_globs"])
    )

    for pillar_key in PILLAR_ORDER:
        p_cfg = policy["pillars"][pillar_key]
        evidence: list[PillarEvidence] = []
        total_points = 0

        # Path rules
        for rule in p_cfg.get("path_rules", []):
            globs = rule.get("globs", [])
            exclude = rule.get("exclude_globs", [])
            matched = sorted(
                f.path
                for f in files
                if matches_any_glob(f.path, globs)
                and not (exclude and matches_any_glob(f.path, exclude))
            )
            if not matched:
                continue
            pts = _scale_rule_points(int(rule["weight"]), int(rule["max_points"]), len(matched))
            total_points += pts
            evidence.append(
                PillarEvidence(
                    rule_id=str(rule["id"]),
                    points=pts,
                    scope=str(rule.get("scope", "Architecture & Runtime")),
                    reason=str(rule["reason"]),
                    files=tuple(matched),
                )
            )

        # Diff rules
        for rule in p_cfg.get("diff_rules", []):
            regex = re.compile(str(rule["pattern"]))
            direction = str(rule.get("direction", "added"))
            path_globs = rule.get("path_globs") or []
            exclude_globs = rule.get("exclude_globs") or []

            matched_files: list[str] = []
            for f in files:
                if f.is_binary:
                    continue
                if path_globs and not matches_any_glob(f.path, path_globs):
                    continue
                if exclude_globs and matches_any_glob(f.path, exclude_globs):
                    continue

                lines_to_scan: list[str] = []
                if direction in ("added", "either"):
                    lines_to_scan.extend(f.added_lines)
                if direction in ("removed", "either"):
                    lines_to_scan.extend(f.removed_lines)

                if any(regex.search(line) for line in lines_to_scan):
                    matched_files.append(f.path)

            if not matched_files:
                continue
            matched_files = sorted(set(matched_files))
            pts = _scale_rule_points(int(rule["weight"]), int(rule["max_points"]), len(matched_files))
            total_points += pts
            evidence.append(
                PillarEvidence(
                    rule_id=str(rule["id"]),
                    points=pts,
                    scope=str(rule.get("scope", "Architecture & Runtime")),
                    reason=str(rule["reason"]),
                    files=tuple(matched_files),
                )
            )

        # Cross-cutting structural signals
        if pillar_key == "reliability" and blast_radius["score"] >= 40:
            pts = min(15, round((blast_radius["score"] - 30) * 0.25))
            if pts > 0:
                total_points += pts
                evidence.append(
                    PillarEvidence(
                        rule_id="rel-cross-blast-radius",
                        points=pts,
                        scope="Architecture & Runtime",
                        reason=(
                            f"Elevated blast radius ({blast_radius['scope_label']}, "
                            f"{blast_radius['score']}/100) increases regression exposure."
                        ),
                        files=tuple(blast_radius["impacted_prod_projects"] or blast_radius["control_plane_files"][:5]),
                    )
                )

        if pillar_key == "operational_excellence" and verification_gap["penalty"] > 0:
            pts = int(verification_gap["penalty"])
            total_points += pts
            gap_files = sorted({fp for g in verification_gap["gaps"] for fp in g.get("files", [])})
            evidence.append(
                PillarEvidence(
                    rule_id="ops-cross-verification-gap",
                    points=pts,
                    scope="Operational Footprint",
                    reason=" ".join(verification_gap["reasons"]),
                    files=tuple(gap_files),
                )
            )

        if pillar_key == "performance_efficiency" and src_effective_churn >= 250:
            pts = min(15, max(4, round((src_effective_churn - 200) / 40)))
            total_points += pts
            src_files = sorted(f.path for f in files if f.path.startswith("src/"))[:8]
            evidence.append(
                PillarEvidence(
                    rule_id="perf-cross-high-runtime-churn",
                    points=pts,
                    scope="Architecture & Runtime",
                    reason=f"High runtime code churn ({src_effective_churn} lines under src/) merits allocation and latency review.",
                    files=tuple(src_files),
                )
            )

        clamped = int(max(0, min(100, total_points)))
        evidence_sorted = tuple(sorted(evidence, key=lambda e: (-e.points, e.rule_id)))
        scopes = tuple(sorted({e.scope for e in evidence_sorted}))
        results[pillar_key] = PillarResult(
            key=pillar_key,
            display_name=str(p_cfg["display_name"]),
            score=clamped,
            tier=tier_for_score(clamped, policy),
            scopes_triggered=scopes,
            evidence=evidence_sorted,
            review_prompts=tuple(str(p) for p in p_cfg.get("review_prompts", [])),
        )

    return results
