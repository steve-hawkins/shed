"""Shared fixtures and helpers for PR Dossier unit tests."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

PR_DOSSIER_DIR = Path(__file__).resolve().parent.parent
if str(PR_DOSSIER_DIR) not in sys.path:
    sys.path.insert(0, str(PR_DOSSIER_DIR))

from pr_dossier import CheckRun, FileChange, PRMetadata  # noqa: E402

REPO_ROOT = PR_DOSSIER_DIR.parent.parent
RENDER_CLI = PR_DOSSIER_DIR / "render-pr-dossier.py"
HUB_CLI = PR_DOSSIER_DIR / "update-pages-hub.py"
SCHEMA_PATH = PR_DOSSIER_DIR / "narrative-schema.json"


def sample_narrative_dict(*, head_sha: str = "a1b2c3d4e5f60718293a4b5c6d7e8f9012345678") -> dict[str, Any]:
    return {
        "schema_version": "1.0",
        "head_sha": head_sha,
        "generated_at": "2026-12-03T18:00:00Z",
        "author_agent": "documenter",
        "model": "gemini-pro",
        "executive_summary": {
            "headline": "Add deterministic carbon intensity calculator and minimal API endpoint",
            "problem": "Idle compute audits lacked deterministic gCO2eq calculations across regional electricity grids.",
            "approach": "Added pure domain value objects in src/domain, an application query handler, and unit/web tests.",
            "breaking_changes": [],
            "follow_ups": ["Wire live grid intensity collector in follow-up issue #44."],
        },
        "issue_traceability": {
            "issue_number": 42,
            "issue_title": "Compute deterministic regional carbon intensity",
            "issue_url": "https://github.com/steve-hawkins/shed/issues/42",
            "acceptance_criteria": [
                {
                    "criterion": "Use decimal arithmetic with zero division-by-zero risks",
                    "status": "met",
                    "evidence_files": ["src/domain/CarbonIntensity.cs", "tests/domain-unit-tests/CarbonIntensityTests.cs"],
                    "notes": "Verified with zero-kWh boundary unit test.",
                }
            ],
        },
        "walkthrough_groups": [
            {
                "id": "domain-carbon-math",
                "title": "Domain Carbon Intensity Math",
                "layer": "domain",
                "risk_focus": "high",
                "summary": "Pure value object implementing gCO2eq/kWh calculations and rounding invariants.",
                "scrutinize": [
                    "Check decimal precision and MidpointRounding behavior.",
                    "Confirm negative kWh inputs throw ArgumentOutOfRangeException.",
                ],
                "files": [
                    {
                        "path": "src/domain/CarbonIntensity.cs",
                        "role": "Core domain value object and conversion helpers",
                        "anchor_hint": "CarbonIntensity.Calculate",
                    }
                ],
            },
            {
                "id": "domain-unit-tests",
                "title": "Domain Unit Tests",
                "layer": "tests",
                "risk_focus": "low",
                "summary": "Deterministic unit tests for nominal, boundary, and error paths.",
                "scrutinize": ["Verify assertions check exact gCO2eq outputs rather than tautologies."],
                "files": [
                    {
                        "path": "tests/domain-unit-tests/CarbonIntensityTests.cs",
                        "role": "Boundary and precision tests",
                    }
                ],
            },
        ],
        "diagrams": [
            {
                "title": "Carbon Audit Data Flow",
                "caption": "Shows request dispatch from Web edge through Application to Domain math.",
                "mermaid": 'flowchart LR\n  web["Shed.Web"] --> app["Shed.Application"] --> dom["Shed.Domain"]',
            }
        ],
        "reviewer_notes": ["No database migrations or new runtime secrets required."],
    }


def sample_change_risk_report(*, with_projects: bool = True) -> dict[str, Any]:
    br = (
        {
            "score": 38,
            "scope_label": "Cross-Layer",
            "total_prod_projects": 3,
            "total_test_projects": 2,
            "direct_prod_projects": ["Shed.Web"],
            "transitive_prod_dependents": ["Shed.AppHost"],
            "impacted_prod_projects": ["Shed.AppHost", "Shed.Web"],
            "verification_scope_test_projects": ["Shed.Architecture.Tests", "Shed.Web.Tests"],
            "project_edges": [
                {"from": "Shed.AppHost", "to": "Shed.Web", "from_is_test": False, "to_is_test": False},
                {"from": "Shed.Web.Tests", "to": "Shed.Web", "from_is_test": True, "to_is_test": False},
            ],
            "runtime_layers_crossed": ["domain", "edge"],
            "control_plane_touched": False,
            "control_plane_files": [],
            "solution_wide_touched": False,
            "solution_wide_files": [],
        }
        if with_projects
        else {
            "score": 55,
            "scope_label": "Control-Plane",
            "total_prod_projects": 0,
            "total_test_projects": 0,
            "direct_prod_projects": [],
            "transitive_prod_dependents": [],
            "impacted_prod_projects": [],
            "verification_scope_test_projects": [],
            "project_edges": [],
            "runtime_layers_crossed": ["control-plane"],
            "control_plane_touched": True,
            "control_plane_files": [".github/workflows/pr-dossier.yml"],
            "solution_wide_touched": False,
            "solution_wide_files": [],
        }
    )

    return {
        "schema_version": "1.0",
        "generated_at": "2026-12-03T18:00:00Z",
        "diff_scope": {"mode": "commit-range", "base_ref": "1111111", "head_ref": "a1b2c3d4e5f6"},
        "overall_score": 44 if with_projects else 55,
        "raw_score": 44 if with_projects else 40,
        "applied_floor": 0 if with_projects else 55,
        "risk_tier": "Medium" if with_projects else "High",
        "escalations": (
            []
            if with_projects
            else [{"id": "control-plane-floor", "floor": 55, "reason": "Protected control-plane files were modified."}]
        ),
        "components": {
            "size": {
                "score": 30,
                "files_changed": 2,
                "effective_additions": 120,
                "effective_deletions": 15,
                "effective_churn": 135,
            },
            "blast_radius": br,
            "pillar_composite_score": 48,
            "verification_gap": {"penalty": 0, "reasons": [], "gaps": []},
        },
        "impact_areas": (
            [
                {"name": "Domain Core", "layer": "domain", "file_count": 1, "files": ["src/domain/CarbonIntensity.cs"]},
                {
                    "name": "Tests & Verification",
                    "layer": "tests",
                    "file_count": 1,
                    "files": ["tests/domain-unit-tests/CarbonIntensityTests.cs"],
                },
            ]
            if with_projects
            else [
                {
                    "name": "Control Plane & Governance",
                    "layer": "control-plane",
                    "file_count": 1,
                    "files": [".github/workflows/pr-dossier.yml"],
                }
            ]
        ),
        "pillars": {
            "reliability": {
                "display_name": "Reliability",
                "score": 32,
                "tier": "Medium",
                "scopes_triggered": ["Domain Logic"],
                "evidence": [
                    {
                        "rule_id": "rel-decimal-math",
                        "points": 32,
                        "scope": "Domain Logic",
                        "reason": "Carbon calculation arithmetic added",
                        "files": ["src/domain/CarbonIntensity.cs"],
                    }
                ],
                "review_prompts": ["Check zero-kWh division guard."],
            },
            "security": {"display_name": "Security", "score": 10, "tier": "Low", "scopes_triggered": [], "evidence": [], "review_prompts": []},
            "performance_efficiency": {"display_name": "Performance Efficiency", "score": 5, "tier": "Low", "scopes_triggered": [], "evidence": [], "review_prompts": []},
            "operational_excellence": {"display_name": "Operational Excellence", "score": 15, "tier": "Low", "scopes_triggered": [], "evidence": [], "review_prompts": []},
            "cost_optimisation": {"display_name": "Cost Optimisation", "score": 28, "tier": "Medium", "scopes_triggered": ["Domain Logic"], "evidence": [], "review_prompts": []},
            "sustainability": {"display_name": "Sustainability", "score": 40, "tier": "Medium", "scopes_triggered": ["Domain Logic"], "evidence": [], "review_prompts": []},
        },
        "recommended_actions": ["Review elevated WAF pillar signals and confirm edge-case test coverage."],
    }


def sample_files() -> list[FileChange]:
    return [
        FileChange(path="src/domain/CarbonIntensity.cs", status="A", additions=80, deletions=0, layer="domain"),
        FileChange(path="tests/domain-unit-tests/CarbonIntensityTests.cs", status="A", additions=40, deletions=0, layer="tests"),
    ]


def sample_pr_meta(*, head_sha: str = "a1b2c3d4e5f60718293a4b5c6d7e8f9012345678") -> PRMetadata:
    return PRMetadata(
        repo="steve-hawkins/shed",
        pr_number=42,
        title="Add carbon intensity calculator",
        pr_url="https://github.com/steve-hawkins/shed/pull/42",
        author="steve-hawkins",
        base_branch="main",
        head_branch="feat/carbon-intensity",
        base_sha="1111111222222233333333444444445555555566",
        head_sha=head_sha,
        state="open",
        updated_at="2026-12-03T18:05:00Z",
        check_runs=(
            CheckRun(name="gitleaks", status="completed", conclusion="success", url="https://github.com/steve-hawkins/shed/runs/1"),
            CheckRun(name="semgrep", status="completed", conclusion="success", url="https://github.com/steve-hawkins/shed/runs/2"),
            CheckRun(name="path-guard", status="completed", conclusion="success", url="https://github.com/steve-hawkins/shed/runs/3"),
        ),
        workflow_run_url="https://github.com/steve-hawkins/shed/actions/runs/999",
        pages_base_url="https://steve-hawkins.github.io/shed/",
    )
