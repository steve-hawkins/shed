"""Report renderers (Markdown, JSON, one-line summary)."""

from __future__ import annotations

import json
from typing import Any

from .models import PILLAR_ORDER, STICKY_MARKER, TIER_ICONS


def _score_bar(score: int, width: int = 10) -> str:
    filled = max(0, min(width, round(score * width / 100.0)))
    return "█" * filled + "░" * (width - filled)


def _format_top_drivers(pillar: dict[str, Any]) -> str:
    evidence = pillar.get("evidence", [])
    if not evidence:
        return "_No signals triggered_"
    parts: list[str] = []
    for item in evidence[:2]:
        scope = item.get("scope", "")
        tag = f"[{scope}] " if scope in ("Domain Logic", "Operational Footprint") else ""
        parts.append(f"{tag}`{item['rule_id']}` (+{item['points']})")
    if len(evidence) > 2:
        parts.append(f"+{len(evidence) - 2} more")
    return ", ".join(parts)


def render_markdown(report: dict[str, Any], *, force_expanded: bool = False) -> str:
    tier = report["risk_tier"]
    icon = TIER_ICONS.get(tier, "⚪")
    overall = report["overall_score"]
    size = report["components"]["size"]
    br = report["components"]["blast_radius"]
    vgap = report["components"]["verification_gap"]
    pillar_comp = report["components"]["pillar_composite_score"]
    compact = tier == "Low" and not force_expanded

    lines: list[str] = [
        STICKY_MARKER,
        f"## {icon} Shed Change Risk Report — **{overall}/100 ({tier})**",
        "",
        (
            f"**Blast Radius:** `{br['scope_label']}` ({br['score']}/100) · "
            f"**Size:** `+{size['effective_additions']} / -{size['effective_deletions']}` across `{size['files_changed']}` file(s) ({size['score']}/100) · "
            f"**WAF Composite:** {pillar_comp}/100"
            + (f" · **Verification Gap:** +{vgap['penalty']}" if vgap["penalty"] > 0 else "")
        ),
        "",
    ]

    if report["escalations"]:
        for esc in report["escalations"]:
            lines.append(f"> **Escalation Floor (`>= {esc['floor']}`):** {esc['reason']}")
        lines.append("")

    body_lines: list[str] = [
        "### Well-Architected Framework Pillars",
        "",
        "| Pillar | Score | Tier | Profile | Top Drivers |",
        "|---|---:|---|---|---|",
    ]
    for key in PILLAR_ORDER:
        p = report["pillars"][key]
        p_icon = TIER_ICONS.get(p["tier"], "⚪")
        body_lines.append(
            f"| **{p['display_name']}** | `{p['score']}/100` | {p_icon} {p['tier']} | `{_score_bar(p['score'])}` | {_format_top_drivers(p)} |"
        )
    body_lines.append("")

    body_lines.append("### Blast Radius & Impact Areas")
    body_lines.append("")
    direct_str = ", ".join(f"`{p}`" for p in br["direct_prod_projects"]) or "_None_"
    trans_str = ", ".join(f"`{p}`" for p in br["transitive_prod_dependents"]) or "_None_"
    test_scope_str = ", ".join(f"`{p}`" for p in br["verification_scope_test_projects"]) or "_None_"
    layers_str = ", ".join(f"`{layer}`" for layer in br["runtime_layers_crossed"]) or "_None_"
    areas_str = ", ".join(f"{a['name']} ({a['file_count']})" for a in report["impact_areas"]) or "_None_"

    body_lines.extend(
        [
            f"- **Directly Changed Production Projects (`src/`):** {direct_str}",
            f"- **Transitive Production Dependents (`src/`):** {trans_str}",
            f"- **Verification Scope (`tests/`):** {test_scope_str}",
            f"- **Runtime Layers Crossed:** {layers_str}",
            f"- **Impact Areas:** {areas_str}",
        ]
    )
    if vgap["reasons"]:
        body_lines.append(f"- **Verification Gap (+{vgap['penalty']}):** {' '.join(vgap['reasons'])}")
    body_lines.append("")

    body_lines.append("### Recommended Actions")
    body_lines.append("")
    for act in report["recommended_actions"]:
        body_lines.append(f"- {act}")
    body_lines.append("")

    if compact:
        lines.append("<details>")
        lines.append("<summary>View Well-Architected Breakdown, Blast Radius & Impact Areas</summary>")
        lines.append("")
        lines.extend(body_lines)
        lines.append("</details>")
        lines.append("")
    else:
        lines.extend(body_lines)

    any_evidence = any(report["pillars"][k]["evidence"] for k in PILLAR_ORDER)
    if any_evidence:
        lines.append("<details>")
        lines.append("<summary>Detailed Evidence by Well-Architected Pillar</summary>")
        lines.append("")
        for key in PILLAR_ORDER:
            p = report["pillars"][key]
            if not p["evidence"]:
                continue
            lines.append(f"#### {p['display_name']} (`{p['score']}/100` — {p['tier']})")
            for ev in p["evidence"]:
                files_preview = ", ".join(f"`{fp}`" for fp in ev["files"][:6])
                if len(ev["files"]) > 6:
                    files_preview += f" *(+{len(ev['files']) - 6} more)*"
                lines.append(
                    f"- **`{ev['rule_id']}`** (`+{ev['points']}`, *{ev['scope']}*): {ev['reason']} — {files_preview}"
                )
            lines.append("")
        lines.append("</details>")
        lines.append("")

    elevated = report["critic_handoff"]["elevated_pillars"]
    if elevated:
        lines.append("<details>")
        lines.append(f"<summary>Critic Qualitative Review Focus ({len(elevated)} elevated pillar(s))</summary>")
        lines.append("")
        lines.append(
            "_Deterministic signals are read-only input for `critic`. Code `PASS/FAIL` remains tied strictly to concrete defects; Critic may note a qualitative risk delta where heuristics over- or under-state risk._"
        )
        lines.append("")
        for item in elevated:
            scope_note = f" [{', '.join(item['scopes'])}]" if item["scopes"] else ""
            lines.append(f"#### {item['display_name']} (`{item['score']}/100` — {item['tier']}){scope_note}")
            for prompt in item["review_prompts"]:
                lines.append(f"- {prompt}")
            lines.append("")
        lines.append("</details>")
        lines.append("")

    lines.append(
        f"<sub>Diff scope: `{report['diff_scope']['mode']}` (`{report['diff_scope']['base_ref'][:12]}` → `{report['diff_scope']['head_ref'][:12]}`) · Policy schema `v{report['schema_version']}` · Advisory mode</sub>"
    )
    return "\n".join(lines) + "\n"


def render_json(report: dict[str, Any]) -> str:
    return json.dumps(report, indent=2) + "\n"


def render_summary(report: dict[str, Any]) -> str:
    size = report["components"]["size"]
    br = report["components"]["blast_radius"]
    vgap = report["components"]["verification_gap"]
    top_pillars = sorted(
        ((report["pillars"][k]["display_name"], report["pillars"][k]["score"]) for k in PILLAR_ORDER),
        key=lambda x: (-x[1], x[0]),
    )[:3]
    top_str = ", ".join(f"{name}={score}" for name, score in top_pillars)
    return (
        f"Change Risk: {report['overall_score']}/100 ({report['risk_tier']}) | "
        f"Blast: {br['scope_label']} ({br['score']}) | "
        f"Size: +{size['effective_additions']}/-{size['effective_deletions']} across {size['files_changed']} files ({size['score']}) | "
        f"VerificationGap: +{vgap['penalty']} | "
        f"Top Pillars: {top_str}\n"
    )
