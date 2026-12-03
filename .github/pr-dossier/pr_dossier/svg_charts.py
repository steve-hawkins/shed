"""Native inline SVG visual generators for Shed PR Dossiers (zero external dependencies)."""

from __future__ import annotations

import math
from typing import Any

from .models import PILLAR_ORDER, RISK_TIER_COLORS, escape_attr, escape_html


def _tier_color(tier: str) -> str:
    return RISK_TIER_COLORS.get(tier, "#64748b")


def render_risk_gauge_svg(
    overall_score: int,
    risk_tier: str,
    raw_score: int | None = None,
    applied_floor: int | None = None,
) -> str:
    """Render a semi-circular SVG risk score gauge."""
    score = max(0, min(100, int(overall_score)))
    color = _tier_color(risk_tier)
    cx, cy, r = 130.0, 120.0, 92.0
    circumference = math.pi * r
    dash_filled = (score / 100.0) * circumference
    dash_rest = max(0.0, circumference - dash_filled)

    # Arc from left (180 deg) to right (0 deg) across top
    start_x = cx - r
    end_x = cx + r
    arc_d = f"M {start_x:.1f} {cy:.1f} A {r:.1f} {r:.1f} 0 0 1 {end_x:.1f} {cy:.1f}"

    subtext = f"Risk Tier: {risk_tier}"
    if applied_floor and raw_score is not None and applied_floor > raw_score:
        subtext = f"Raw {raw_score} → Floor {applied_floor}"

    label = f"Overall Change Risk score {score} out of 100, tier {risk_tier}"
    return (
        f'<svg viewBox="0 0 260 160" width="260" height="160" class="shed-svg gauge-svg" '
        f'role="img" aria-label="{escape_attr(label)}">'
        f"<title>{escape_html(label)}</title>"
        # Tick marks at 0, 25, 50, 75, 100
        f'<path d="{arc_d}" fill="none" stroke="var(--border-default)" stroke-width="16" stroke-linecap="round"/>'
        f'<path d="{arc_d}" fill="none" stroke="{escape_attr(color)}" stroke-width="16" stroke-linecap="round" '
        f'stroke-dasharray="{dash_filled:.2f} {dash_rest + 10:.2f}"/>'
        f'<text x="{cx:.0f}" y="96" text-anchor="middle" font-size="36" font-weight="700" '
        f'fill="var(--text-primary)" class="mono">{score}</text>'
        f'<text x="{cx:.0f}" y="116" text-anchor="middle" font-size="12" fill="var(--text-secondary)">out of 100</text>'
        f'<rect x="78" y="126" width="104" height="24" rx="12" fill="{escape_attr(color)}" fill-opacity="0.16"/>'
        f'<text x="{cx:.0f}" y="142" text-anchor="middle" font-size="12" font-weight="700" '
        f'fill="{escape_attr(color)}">{escape_html(risk_tier.upper())}</text>'
        f'<text x="34" y="138" text-anchor="middle" font-size="10" fill="var(--text-muted)">0</text>'
        f'<text x="226" y="138" text-anchor="middle" font-size="10" fill="var(--text-muted)">100</text>'
        f'<text x="{cx:.0f}" y="158" text-anchor="middle" font-size="10" fill="var(--text-muted)">{escape_html(subtext)}</text>'
        "</svg>"
    )


def render_waf_radar_svg(pillars: dict[str, Any]) -> str:
    """Render a 6-pillar Well-Architected Framework hexagonal radar chart."""
    cx, cy = 230.0, 155.0
    max_r = 98.0
    n = len(PILLAR_ORDER)

    short_labels = {
        "reliability": "Reliability",
        "security": "Security",
        "performance_efficiency": "Performance",
        "operational_excellence": "Ops Excellence",
        "cost_optimisation": "Cost Opt.",
        "sustainability": "Sustainability",
    }

    def point_at(idx: int, ratio: float) -> tuple[float, float]:
        angle = -math.pi / 2.0 + (2.0 * math.pi * idx / n)
        return (cx + math.cos(angle) * max_r * ratio, cy + math.sin(angle) * max_r * ratio)

    parts: list[str] = []
    # Grid rings (25, 50, 75, 100)
    for pct in (25, 50, 75, 100):
        pts = " ".join(f"{x:.1f},{y:.1f}" for x, y in (point_at(i, pct / 100.0) for i in range(n)))
        stroke = "var(--accent-primary)" if pct == 25 else "var(--border-default)"
        dash = ' stroke-dasharray="3 3"' if pct == 25 else ""
        opacity = "0.55" if pct == 25 else "0.85"
        parts.append(
            f'<polygon points="{pts}" fill="none" stroke="{stroke}" stroke-width="1" opacity="{opacity}"{dash}/>'
        )

    # Spokes
    for i in range(n):
        x2, y2 = point_at(i, 1.0)
        parts.append(
            f'<line x1="{cx:.1f}" y1="{cy:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" '
            'stroke="var(--border-default)" stroke-width="1" opacity="0.75"/>'
        )

    # Data polygon
    data_pts: list[tuple[float, float, int, str, str]] = []
    max_score = 0
    for i, key in enumerate(PILLAR_ORDER):
        p = pillars.get(key, {})
        score = max(0, min(100, int(p.get("score", 0))))
        tier = str(p.get("tier", "Low"))
        max_score = max(max_score, score)
        x, y = point_at(i, max(0.05, score / 100.0))
        data_pts.append((x, y, score, tier, short_labels.get(key, key)))

    poly_color = "#10b981" if max_score < 25 else ("#f59e0b" if max_score < 50 else ("#f97316" if max_score < 75 else "#ef4444"))
    poly_points = " ".join(f"{x:.1f},{y:.1f}" for x, y, _, _, _ in data_pts)
    parts.append(
        f'<polygon points="{poly_points}" fill="{poly_color}" fill-opacity="0.20" '
        f'stroke="{poly_color}" stroke-width="2.2"/>'
    )

    # Vertices & axis labels
    for i, (x, y, score, tier, lbl) in enumerate(data_pts):
        vcol = _tier_color(tier)
        parts.append(
            f'<circle cx="{x:.1f}" cy="{y:.1f}" r="4.5" fill="{vcol}" stroke="var(--bg-surface)" stroke-width="1.5"/>'
        )
        lx, ly = point_at(i, 1.24)
        anchor = "middle"
        if lx < cx - 20:
            anchor = "end"
        elif lx > cx + 20:
            anchor = "start"
        if i == 0:
            ly -= 2
        elif i == 3:
            ly += 10
        parts.append(
            f'<text x="{lx:.1f}" y="{ly:.1f}" text-anchor="{anchor}" font-size="11.5" font-weight="600" '
            f'fill="var(--text-primary)">{escape_html(lbl)}</text>'
        )
        parts.append(
            f'<text x="{lx:.1f}" y="{ly + 13:.1f}" text-anchor="{anchor}" font-size="10.5" '
            f'fill="{vcol}" class="mono">{score}/100</text>'
        )

    parts.append(
        f'<text x="{cx:.1f}" y="295" text-anchor="middle" font-size="10" fill="var(--text-muted)">'
        "Dashed inner ring = 25/100 elevated Critic review threshold</text>"
    )

    aria = "Well-Architected Framework 6-pillar risk radar: " + ", ".join(
        f"{lbl} {score}" for _, _, score, _, lbl in data_pts
    )
    return (
        f'<svg viewBox="0 0 460 308" class="shed-svg radar-svg" role="img" aria-label="{escape_attr(aria)}">'
        f"<title>{escape_html(aria)}</title>"
        + "".join(parts)
        + "</svg>"
    )


def render_architecture_map_svg(
    impact_areas: list[dict[str, Any]],
    blast_radius: dict[str, Any],
) -> str:
    """Render Shed's Clean Architecture & Factory Layer Impact Map as inline SVG."""
    counts_by_layer: dict[str, int] = {}
    for area in impact_areas:
        layer = str(area.get("layer", "other"))
        counts_by_layer[layer] = counts_by_layer.get(layer, 0) + int(area.get("file_count", 0))

    def box(x: int, y: int, w: int, h: int, title: str, subtitle: str, layer_key: str) -> str:
        cnt = counts_by_layer.get(layer_key, 0)
        active = cnt > 0
        if active and layer_key == "control-plane":
            stroke = "#f97316"
            fill = "#f97316"
            fill_op = "0.14"
            badge_bg = "#f97316"
        elif active:
            stroke = "var(--accent-primary)"
            fill = "var(--accent-primary)"
            fill_op = "0.14"
            badge_bg = "var(--accent-primary)"
        else:
            stroke = "var(--border-default)"
            fill = "var(--bg-subtle)"
            fill_op = "0.9"
            badge_bg = "var(--border-strong)"

        badge_text = f"{cnt} file{'s' if cnt != 1 else ''}" if active else "0"
        badge_fg = "#ffffff" if active else "var(--text-muted)"
        stroke_w = "2" if active else "1"

        return (
            f'<g class="arch-node {"active" if active else "idle"}">'
            f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="8" fill="{fill}" fill-opacity="{fill_op}" '
            f'stroke="{stroke}" stroke-width="{stroke_w}"/>'
            f'<text x="{x + 12}" y="{y + 21}" font-size="12" font-weight="700" fill="var(--text-primary)">'
            f"{escape_html(title)}</text>"
            f'<text x="{x + 12}" y="{y + 37}" font-size="10" fill="var(--text-secondary)" class="mono">'
            f"{escape_html(subtitle)}</text>"
            f'<rect x="{x + w - 62}" y="{y + 11}" width="52" height="20" rx="10" fill="{badge_bg}" '
            f'fill-opacity="{"0.95" if active else "0.35"}"/>'
            f'<text x="{x + w - 36}" y="{y + 24.5}" text-anchor="middle" font-size="10" font-weight="700" '
            f'fill="{badge_fg}" class="mono">{escape_html(badge_text)}</text>'
            "</g>"
        )

    parts: list[str] = [
        "<defs>"
        '<marker id="shed-arrow" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">'
        '<path d="M 0 1 L 10 5 L 0 9 z" fill="var(--border-strong)"/>'
        "</marker>"
        "</defs>",
        # Section group backdrops
        '<rect x="10" y="10" width="415" height="296" rx="10" fill="none" stroke="var(--border-default)" stroke-dasharray="4 4"/>',
        '<text x="24" y="29" font-size="11" font-weight="700" fill="var(--text-secondary)">CLEAN ARCHITECTURE RUNTIME LAYERS (.NET 10)</text>',
        '<rect x="438" y="10" width="252" height="296" rx="10" fill="none" stroke="var(--border-default)" stroke-dasharray="4 4"/>',
        '<text x="452" y="29" font-size="11" font-weight="700" fill="var(--text-secondary)">FACTORY, TESTS &amp; DOCS</text>',
        # Clean Architecture boxes (left)
        box(24, 42, 386, 48, "Domain Core", "src/domain/", "domain"),
        box(24, 108, 386, 48, "Application Use Cases", "src/application/", "application"),
        box(24, 174, 186, 48, "Infrastructure", "src/infrastructure/", "infrastructure"),
        box(224, 174, 186, 48, "API & Web Edge", "src/api/, src/web/", "edge"),
        box(24, 240, 186, 48, "Background Workers", "src/worker/", "worker"),
        box(224, 240, 186, 48, "Platform & Aspire", "src/app-host/, service-defaults/", "platform"),
        # Dependency direction arrows (outer -> inner)
        '<line x1="217" y1="108" x2="217" y2="91" stroke="var(--border-strong)" stroke-width="1.5" marker-end="url(#shed-arrow)"/>',
        '<line x1="117" y1="174" x2="117" y2="157" stroke="var(--border-strong)" stroke-width="1.5" marker-end="url(#shed-arrow)"/>',
        '<line x1="317" y1="174" x2="317" y2="157" stroke="var(--border-strong)" stroke-width="1.5" marker-end="url(#shed-arrow)"/>',
        '<line x1="117" y1="240" x2="117" y2="223" stroke="var(--border-strong)" stroke-width="1.5" marker-end="url(#shed-arrow)"/>',
        '<line x1="317" y1="240" x2="317" y2="223" stroke="var(--border-strong)" stroke-width="1.5" marker-end="url(#shed-arrow)"/>',
        # Factory / Tests / Docs column (right)
        box(452, 42, 224, 46, "Tests & Verification", "tests/, .github/**/tests/", "tests"),
        box(452, 96, 224, 46, "Control Plane", ".github/, .agents/, AGENTS.md", "control-plane"),
        box(452, 150, 224, 46, "Factory Observability", "infra/factory-observability/", "observability"),
        box(452, 204, 224, 46, "Solution & Supply Chain", "Directory.*.props, shed.slnx", "supply-chain"),
        box(452, 258, 224, 46, "Documentation", "docs/, README.md", "docs"),
    ]

    touched_summary = ", ".join(
        f"{a['name']} ({a['file_count']})" for a in impact_areas
    ) or "No impacted areas"
    scope_label = str(blast_radius.get("scope_label", "Isolated"))
    aria = f"Clean Architecture layer impact map. Blast scope: {scope_label}. Impacted: {touched_summary}"
    return (
        f'<svg viewBox="0 0 700 318" class="shed-svg arch-map-svg" role="img" aria-label="{escape_attr(aria)}">'
        f"<title>{escape_html(aria)}</title>"
        + "".join(parts)
        + "</svg>"
    )


def render_blast_radius_graph_svg(
    blast_radius: dict[str, Any],
    impact_areas: list[dict[str, Any]],
) -> str:
    """Render a layered .csproj dependency blast-radius graph (or impact-area fallback)."""
    direct = list(blast_radius.get("direct_prod_projects", []))
    transitive = list(blast_radius.get("transitive_prod_dependents", []))
    tests = list(blast_radius.get("verification_scope_test_projects", []))
    edges = list(blast_radius.get("project_edges", []))

    has_projects = bool(direct or transitive or tests)

    if not has_projects:
        # Graceful fallback for non-.NET / factory / docs-only diffs
        left_nodes = [
            (str(a.get("name", "Change")), f"{a.get('file_count', 0)} file(s)")
            for a in impact_areas[:6]
        ] or [("No changed files", "0 files")]

        right_nodes: list[tuple[str, str, str]] = []
        if blast_radius.get("control_plane_touched"):
            right_nodes.append(("Owner Review Gate", "AGENTS.md §2 + path-guard", "#f97316"))
        if blast_radius.get("solution_wide_touched"):
            right_nodes.append(("Solution-Wide Build", "All .NET projects", "#ef4444"))
        right_nodes.append(("Static & Config Gates", "gitleaks · semgrep · config-validation", "#10b981"))

        rows = max(len(left_nodes), len(right_nodes))
        height = max(165, 58 + rows * 52)
        parts = [
            "<defs>"
            '<marker id="br-arrow" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">'
            '<path d="M 0 1 L 10 5 L 0 9 z" fill="var(--border-strong)"/>'
            "</marker>"
            "</defs>",
            '<text x="20" y="26" font-size="11" font-weight="700" fill="var(--text-secondary)">IMPACTED AREAS (NON-.NET / FACTORY SCOPE)</text>',
            '<text x="395" y="26" font-size="11" font-weight="700" fill="var(--text-secondary)">VERIFICATION &amp; GOVERNANCE GATES</text>',
        ]

        left_coords: list[tuple[float, float]] = []
        for idx, (name, sub) in enumerate(left_nodes):
            y = 42 + idx * 50
            parts.append(
                f'<rect x="20" y="{y}" width="260" height="40" rx="8" fill="var(--bg-subtle)" '
                'stroke="var(--accent-primary)" stroke-width="1.5"/>'
                f'<text x="32" y="{y + 18}" font-size="12" font-weight="600" fill="var(--text-primary)">{escape_html(name)}</text>'
                f'<text x="32" y="{y + 32}" font-size="10" fill="var(--text-secondary)" class="mono">{escape_html(sub)}</text>'
            )
            left_coords.append((280.0, y + 20.0))

        right_coords: list[tuple[float, float]] = []
        for idx, (name, sub, col) in enumerate(right_nodes):
            y = 42 + idx * 54
            parts.append(
                f'<rect x="395" y="{y}" width="275" height="42" rx="8" fill="{col}" fill-opacity="0.12" '
                f'stroke="{col}" stroke-width="1.6"/>'
                f'<text x="407" y="{y + 18}" font-size="12" font-weight="700" fill="var(--text-primary)">{escape_html(name)}</text>'
                f'<text x="407" y="{y + 33}" font-size="10" fill="var(--text-secondary)" class="mono">{escape_html(sub)}</text>'
            )
            right_coords.append((395.0, y + 21.0))

        for lx, ly in left_coords:
            for rx, ry in right_coords:
                mid_x = (lx + rx) / 2.0
                parts.append(
                    f'<path d="M {lx:.1f} {ly:.1f} C {mid_x:.1f} {ly:.1f}, {mid_x:.1f} {ry:.1f}, {rx - 3:.1f} {ry:.1f}" '
                    'fill="none" stroke="var(--border-strong)" stroke-width="1.2" opacity="0.65" marker-end="url(#br-arrow)"/>'
                )

        aria = f"Blast radius impact graph ({blast_radius.get('scope_label', 'Isolated')}): non-.NET repository scope"
        return (
            f'<svg viewBox="0 0 690 {height}" class="shed-svg blast-svg" role="img" aria-label="{escape_attr(aria)}">'
            f"<title>{escape_html(aria)}</title>"
            + "".join(parts)
            + "</svg>"
        )

    # Full 3-column .csproj dependency graph
    col_specs = [
        ("DIRECTLY CHANGED (src/)", direct, 20, "#f59e0b"),
        ("TRANSITIVE DEPENDENTS (src/)", transitive, 245, "#f97316"),
        ("VERIFICATION SCOPE (tests/)", tests, 470, "#10b981"),
    ]
    max_rows = max(1, max(len(items) for _, items, _, _ in col_specs))
    height = max(165, 62 + max_rows * 50)

    parts = [
        "<defs>"
        '<marker id="proj-arrow" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">'
        '<path d="M 0 1 L 10 5 L 0 9 z" fill="var(--border-strong)"/>'
        "</marker>"
        "</defs>"
    ]

    node_pos: dict[str, tuple[float, float, float]] = {}  # name -> (x_left, x_right, y_mid)
    box_w = 195
    box_h = 38

    for header, items, x, col in col_specs:
        parts.append(
            f'<text x="{x}" y="26" font-size="10.5" font-weight="700" fill="var(--text-secondary)">{escape_html(header)}</text>'
        )
        if not items:
            parts.append(
                f'<rect x="{x}" y="42" width="{box_w}" height="{box_h}" rx="8" fill="none" '
                'stroke="var(--border-default)" stroke-dasharray="4 3"/>'
                f'<text x="{x + box_w / 2:.1f}" y="65" text-anchor="middle" font-size="11" fill="var(--text-muted)">None</text>'
            )
            continue
        for idx, name in enumerate(items):
            y = 42 + idx * 48
            parts.append(
                f'<rect x="{x}" y="{y}" width="{box_w}" height="{box_h}" rx="8" fill="{col}" fill-opacity="0.12" '
                f'stroke="{col}" stroke-width="1.6"/>'
                f'<text x="{x + 12}" y="{y + 23}" font-size="11.5" font-weight="600" fill="var(--text-primary)" class="mono">'
                f"{escape_html(name)}</text>"
            )
            node_pos[name] = (float(x), float(x + box_w), float(y + box_h / 2.0))

    # Draw dependency propagation edges: target -> dependent (impact flows left-to-right)
    drawn_edges: set[tuple[str, str]] = set()
    for edge in edges:
        dep = str(edge.get("from", ""))
        target = str(edge.get("to", ""))
        if target in node_pos and dep in node_pos and (target, dep) not in drawn_edges:
            drawn_edges.add((target, dep))
            tx_l, tx_r, ty = node_pos[target]
            dx_l, dx_r, dy = node_pos[dep]
            if tx_r <= dx_l:
                sx, ex = tx_r, dx_l - 3
                mx = (sx + ex) / 2.0
                d_attr = f"M {sx:.1f} {ty:.1f} C {mx:.1f} {ty:.1f}, {mx:.1f} {dy:.1f}, {ex:.1f} {dy:.1f}"
            elif dx_r <= tx_l:
                sx, ex = tx_l, dx_r + 3
                mx = (sx + ex) / 2.0
                d_attr = f"M {sx:.1f} {ty:.1f} C {mx:.1f} {ty:.1f}, {mx:.1f} {dy:.1f}, {ex:.1f} {dy:.1f}"
            else:
                # Same-column dependency: arc neatly outside the right edge of the column
                cx_out = tx_r + 22.0
                d_attr = f"M {tx_r:.1f} {ty:.1f} C {cx_out:.1f} {ty:.1f}, {cx_out:.1f} {dy:.1f}, {dx_r + 3:.1f} {dy:.1f}"
            parts.append(
                f'<path d="{d_attr}" '
                'fill="none" stroke="var(--border-strong)" stroke-width="1.4" opacity="0.8" marker-end="url(#proj-arrow)"/>'
            )

    aria = (
        f".NET project blast-radius graph: {len(direct)} directly changed, "
        f"{len(transitive)} transitive dependents, {len(tests)} verification test projects"
    )
    return (
        f'<svg viewBox="0 0 690 {height}" class="shed-svg blast-svg" role="img" aria-label="{escape_attr(aria)}">'
        f"<title>{escape_html(aria)}</title>"
        + "".join(parts)
        + "</svg>"
    )
