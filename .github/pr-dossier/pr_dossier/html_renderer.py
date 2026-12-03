"""Self-contained interactive HTML renderer for Shed PR Dossiers."""

from __future__ import annotations

import datetime as dt
import json
from typing import Any

from .models import (
    MERMAID_CDN_SRI,
    MERMAID_CDN_URL,
    PILLAR_ORDER,
    STICKY_COMMENT_MARKER,
    CheckRun,
    CriticReport,
    FileChange,
    NarrativeResult,
    PRMetadata,
    build_csp_meta_tag,
    compute_script_csp_hash,
    escape_attr,
    escape_html,
    github_pr_file_url,
    normalize_posix,
    redact_secrets,
    safe_url,
)
from .svg_charts import (
    render_architecture_map_svg,
    render_blast_radius_graph_svg,
    render_risk_gauge_svg,
    render_waf_radar_svg,
)

EXPECTED_GATES = (
    "path-guard",
    "gitleaks",
    "semgrep",
    "config-validation",
    "build-and-test",
    "change-risk",
)


def render_shared_css() -> str:
    """Shared Shed design-token CSS (aligned with docs/documentation-standard.md)."""
    return """
:root {
  --bg-canvas: #f8fafc;
  --bg-surface: #ffffff;
  --bg-subtle: #f1f5f9;
  --border-default: #e2e8f0;
  --border-strong: #cbd5e1;
  --text-primary: #0f172a;
  --text-secondary: #475569;
  --text-muted: #64748b;
  --accent-primary: #059669;
  --accent-primary-soft: #ecfdf5;
  --accent-link: #047857;
  --tier-low-fg: #065f46;
  --tier-low-bg: #d1fae5;
  --tier-med-fg: #92400e;
  --tier-med-bg: #fef3c7;
  --tier-high-fg: #9a3412;
  --tier-high-bg: #ffedd5;
  --tier-crit-fg: #991b1b;
  --tier-crit-bg: #fee2e2;
  --info-fg: #1e40af;
  --info-bg: #dbeafe;
  --shadow-sm: 0 1px 2px rgba(15, 23, 42, 0.06);
  --shadow-md: 0 4px 12px rgba(15, 23, 42, 0.08);
  --radius: 10px;
}

@media (prefers-color-scheme: dark) {
  :root:not([data-theme="light"]) {
    --bg-canvas: #0b1120;
    --bg-surface: #111827;
    --bg-subtle: #1e293b;
    --border-default: #334155;
    --border-strong: #475569;
    --text-primary: #f8fafc;
    --text-secondary: #94a3b8;
    --text-muted: #64748b;
    --accent-primary: #10b981;
    --accent-primary-soft: #064e3b;
    --accent-link: #34d399;
    --tier-low-fg: #6ee7b7;
    --tier-low-bg: #064e3b;
    --tier-med-fg: #fcd34d;
    --tier-med-bg: #451a03;
    --tier-high-fg: #fdba74;
    --tier-high-bg: #431407;
    --tier-crit-fg: #fca5a5;
    --tier-crit-bg: #450a0a;
    --info-fg: #93c5fd;
    --info-bg: #172554;
    --shadow-sm: 0 1px 2px rgba(0, 0, 0, 0.3);
    --shadow-md: 0 4px 14px rgba(0, 0, 0, 0.4);
  }
}

:root[data-theme="dark"] {
  --bg-canvas: #0b1120;
  --bg-surface: #111827;
  --bg-subtle: #1e293b;
  --border-default: #334155;
  --border-strong: #475569;
  --text-primary: #f8fafc;
  --text-secondary: #94a3b8;
  --text-muted: #64748b;
  --accent-primary: #10b981;
  --accent-primary-soft: #064e3b;
  --accent-link: #34d399;
  --tier-low-fg: #6ee7b7;
  --tier-low-bg: #064e3b;
  --tier-med-fg: #fcd34d;
  --tier-med-bg: #451a03;
  --tier-high-fg: #fdba74;
  --tier-high-bg: #431407;
  --tier-crit-fg: #fca5a5;
  --tier-crit-bg: #450a0a;
  --info-fg: #93c5fd;
  --info-bg: #172554;
  --shadow-sm: 0 1px 2px rgba(0, 0, 0, 0.3);
  --shadow-md: 0 4px 14px rgba(0, 0, 0, 0.4);
}

* { box-sizing: border-box; }
html { scroll-behavior: smooth; }
body {
  margin: 0;
  font-family: system-ui, -apple-system, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
  background: var(--bg-canvas);
  color: var(--text-primary);
  line-height: 1.55;
  font-size: 14.5px;
}
a { color: var(--accent-link); text-decoration: none; }
a:hover { text-decoration: underline; }
code, .mono {
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, "Liberation Mono", monospace;
  font-variant-numeric: tabular-nums;
}
code {
  background: var(--bg-subtle);
  padding: 0.12rem 0.35rem;
  border-radius: 5px;
  font-size: 0.88em;
}
.container { max-width: 1220px; margin: 0 auto; padding: 1.25rem 1.25rem 3rem; }
.topbar {
  position: sticky; top: 0; z-index: 40;
  background: var(--bg-surface);
  border-bottom: 1px solid var(--border-default);
  box-shadow: var(--shadow-sm);
}
.topbar-inner {
  max-width: 1220px; margin: 0 auto; padding: 0.65rem 1.25rem;
  display: flex; align-items: center; justify-content: space-between; gap: 1rem; flex-wrap: wrap;
}
.brand { display: flex; align-items: center; gap: 0.55rem; font-weight: 700; color: var(--text-primary); }
.brand-dot { width: 10px; height: 10px; border-radius: 50%; background: var(--accent-primary); display: inline-block; }
.progress-wrap { display: flex; align-items: center; gap: 0.75rem; flex: 1; justify-content: center; min-width: 240px; }
.progress-track { width: 170px; height: 8px; background: var(--bg-subtle); border-radius: 99px; overflow: hidden; border: 1px solid var(--border-default); }
.progress-fill { height: 100%; width: 0%; background: var(--accent-primary); transition: width 0.2s ease; }
.progress-label { font-size: 0.82rem; color: var(--text-secondary); white-space: nowrap; }
.nav-actions { display: flex; align-items: center; gap: 0.5rem; flex-wrap: wrap; }
.btn {
  display: inline-flex; align-items: center; gap: 0.35rem;
  padding: 0.38rem 0.75rem; border-radius: 7px; font-size: 0.82rem; font-weight: 600;
  border: 1px solid var(--border-strong); background: var(--bg-surface); color: var(--text-primary);
  cursor: pointer;
}
.btn:hover { background: var(--bg-subtle); text-decoration: none; }
.btn-primary { background: var(--accent-primary); border-color: var(--accent-primary); color: #ffffff; }
.btn-primary:hover { filter: brightness(0.95); }

.card {
  background: var(--bg-surface);
  border: 1px solid var(--border-default);
  border-radius: var(--radius);
  padding: 1.15rem 1.25rem;
  box-shadow: var(--shadow-sm);
  margin-bottom: 1.1rem;
}
.card-title { margin: 0 0 0.65rem; font-size: 1.05rem; font-weight: 700; display: flex; align-items: center; justify-content: space-between; gap: 0.5rem; flex-wrap: wrap; }
.section-heading { margin: 1.6rem 0 0.75rem; font-size: 1.2rem; font-weight: 750; letter-spacing: -0.01em; display: flex; align-items: center; gap: 0.6rem; }
.muted { color: var(--text-secondary); }
.small { font-size: 0.84rem; }

.badge {
  display: inline-flex; align-items: center; gap: 0.3rem;
  padding: 0.18rem 0.55rem; border-radius: 999px; font-size: 0.76rem; font-weight: 700;
  letter-spacing: 0.01em; white-space: nowrap;
}
.badge-low, .badge-pass, .badge-met, .badge-success { background: var(--tier-low-bg); color: var(--tier-low-fg); }
.badge-medium, .badge-partial, .badge-stale, .badge-warn { background: var(--tier-med-bg); color: var(--tier-med-fg); }
.badge-high { background: var(--tier-high-bg); color: var(--tier-high-fg); }
.badge-critical, .badge-fail, .badge-failure { background: var(--tier-crit-bg); color: var(--tier-crit-fg); }
.badge-info, .badge-pending, .badge-neutral, .badge-unverified { background: var(--info-bg); color: var(--info-fg); }
.badge-subtle, .badge-not-applicable { background: var(--bg-subtle); color: var(--text-secondary); }

.banner {
  border-radius: var(--radius); padding: 0.85rem 1.05rem; margin-bottom: 1rem;
  border: 1px solid; font-size: 0.9rem;
}
.banner-warn { background: var(--tier-med-bg); color: var(--tier-med-fg); border-color: #f59e0b; }
.banner-info { background: var(--info-bg); color: var(--info-fg); border-color: #3b82f6; }
.banner-error { background: var(--tier-crit-bg); color: var(--tier-crit-fg); border-color: #ef4444; }

.grid-2 { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 1rem; }
.grid-4 { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 0.75rem; }
@media (max-width: 960px) {
  .grid-2 { grid-template-columns: 1fr; }
  .grid-4 { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
@media (max-width: 600px) {
  .grid-4 { grid-template-columns: 1fr; }
}

.metric-box {
  background: var(--bg-subtle); border: 1px solid var(--border-default); border-radius: 8px; padding: 0.75rem 0.9rem;
}
.metric-label { font-size: 0.75rem; text-transform: uppercase; letter-spacing: 0.04em; color: var(--text-secondary); font-weight: 700; }
.metric-val { font-size: 1.35rem; font-weight: 750; margin-top: 0.15rem; }

.table-wrap { overflow-x: auto; }
table { width: 100%; border-collapse: collapse; font-size: 0.88rem; }
th, td { text-align: left; padding: 0.55rem 0.65rem; border-bottom: 1px solid var(--border-default); vertical-align: top; }
th { font-size: 0.76rem; text-transform: uppercase; letter-spacing: 0.04em; color: var(--text-secondary); background: var(--bg-subtle); }

.toolbar { display: flex; gap: 0.6rem; flex-wrap: wrap; align-items: center; margin-bottom: 0.9rem; }
.search-input {
  flex: 1; min-width: 210px; padding: 0.45rem 0.7rem; border-radius: 7px;
  border: 1px solid var(--border-strong); background: var(--bg-surface); color: var(--text-primary);
  font-size: 0.88rem;
}
.chip {
  padding: 0.3rem 0.65rem; border-radius: 999px; font-size: 0.78rem; font-weight: 600;
  border: 1px solid var(--border-strong); background: var(--bg-surface); color: var(--text-secondary);
  cursor: pointer;
}
.chip.active { background: var(--accent-primary-soft); color: var(--accent-link); border-color: var(--accent-primary); }

.walkthrough-card { border-left: 4px solid var(--accent-primary); }
.walkthrough-card.risk-medium { border-left-color: #f59e0b; }
.walkthrough-card.risk-high { border-left-color: #f97316; }
.walkthrough-card.risk-critical { border-left-color: #ef4444; }
.walkthrough-card.is-reviewed { opacity: 0.76; }

.scrutinize-box {
  background: var(--bg-subtle); border-left: 3px solid #f59e0b; padding: 0.65rem 0.9rem;
  border-radius: 0 7px 7px 0; margin: 0.65rem 0 0.8rem;
}
.scrutinize-box ul { margin: 0.35rem 0 0; padding-left: 1.2rem; }
.file-row {
  display: flex; align-items: flex-start; justify-content: space-between; gap: 0.75rem;
  padding: 0.55rem 0.65rem; border-top: 1px solid var(--border-default);
}
.file-row.is-reviewed { background: var(--accent-primary-soft); }
.file-left { display: flex; align-items: flex-start; gap: 0.55rem; min-width: 0; flex: 1; }
.file-path { word-break: break-all; font-weight: 600; font-size: 0.86rem; }
.file-role { color: var(--text-secondary); font-size: 0.82rem; margin-top: 0.15rem; }
.file-right { display: flex; align-items: center; gap: 0.5rem; flex-shrink: 0; }
.stat-add { color: #10b981; font-weight: 600; }
.stat-del { color: #ef4444; font-weight: 600; }

.pillar-bar-row { display: grid; grid-template-columns: 165px 1fr 74px; align-items: center; gap: 0.65rem; margin-bottom: 0.55rem; }
.pillar-bar-track { height: 10px; background: var(--bg-subtle); border-radius: 99px; overflow: hidden; }
.pillar-bar-fill { height: 100%; border-radius: 99px; }

details { border: 1px solid var(--border-default); border-radius: 8px; padding: 0.55rem 0.8rem; margin-bottom: 0.55rem; background: var(--bg-surface); }
summary { cursor: pointer; font-weight: 650; list-style-position: outside; }
.shed-svg { width: 100%; height: auto; display: block; }
.gauge-svg { max-width: 260px; margin: 0 auto; }
.radar-svg { max-width: 440px; margin: 0 auto; }

.mermaid-card pre {
  margin: 0; padding: 0.85rem; background: var(--bg-subtle); border-radius: 7px;
  overflow-x: auto; font-size: 0.82rem; line-height: 1.45; border: 1px solid var(--border-default);
}
.mermaid-rendered svg { max-width: 100%; height: auto; display: block; margin: 0 auto; }

.finding-card {
  border-radius: 8px; padding: 0.7rem 0.9rem; margin-bottom: 0.55rem;
  border: 1px solid var(--border-default); background: var(--bg-subtle);
}
.finding-blocking { border-left: 4px solid #ef4444; background: var(--tier-crit-bg); }
.finding-note { border-left: 4px solid #3b82f6; }

.hidden { display: none !important; }
footer { margin-top: 2rem; padding-top: 1rem; border-top: 1px solid var(--border-default); font-size: 0.8rem; color: var(--text-muted); display: flex; justify-content: space-between; flex-wrap: wrap; gap: 0.5rem; }

@media print {
  :root {
    --bg-canvas: #ffffff !important; --bg-surface: #ffffff !important; --bg-subtle: #f8fafc !important;
    --text-primary: #0f172a !important; --text-secondary: #334155 !important;
  }
  .topbar, .toolbar, .no-print { display: none !important; }
  .card { break-inside: avoid; box-shadow: none; }
}
""".strip()


def _tier_badge(tier: str) -> str:
    cls = {
        "Low": "badge-low",
        "Medium": "badge-medium",
        "High": "badge-high",
        "Critical": "badge-critical",
    }.get(tier, "badge-subtle")
    return f'<span class="badge {cls}">{escape_html(tier)}</span>'


def _verdict_badge(verdict: str) -> str:
    v = (verdict or "PENDING").upper()
    cls = "badge-pass" if v == "PASS" else ("badge-fail" if v == "FAIL" else "badge-pending")
    return f'<span class="badge {cls}">Critic: {escape_html(v)}</span>'


def _status_badge(status: str) -> str:
    s = (status or "M").upper()
    label = {"A": "ADDED", "M": "MOD", "D": "DEL", "R": "REN", "C": "COPY"}.get(s, s)
    cls = "badge-low" if s == "A" else ("badge-critical" if s == "D" else "badge-info")
    return f'<span class="badge {cls} mono">{escape_html(label)}</span>'


def _pillar_bar_color(tier: str) -> str:
    return {
        "Low": "#10b981",
        "Medium": "#f59e0b",
        "High": "#f97316",
        "Critical": "#ef4444",
    }.get(tier, "#64748b")


def _file_link_html(pr_url: str, path: str, label: str = "View diff →") -> str:
    url = github_pr_file_url(pr_url, path)
    if not url:
        return ""
    return (
        f'<a class="btn small no-print" href="{escape_attr(url)}" target="_blank" rel="noopener noreferrer">'
        f"{escape_html(label)}</a>"
    )


def _synthesize_deterministic_groups(
    files: list[FileChange],
    impact_areas: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Build deterministic walkthrough groups by architectural area when no narrative is present."""
    by_path = {normalize_posix(f.path): f for f in files}
    assigned: set[str] = set()
    groups: list[dict[str, Any]] = []

    for idx, area in enumerate(impact_areas, start=1):
        area_files: list[dict[str, Any]] = []
        for raw_p in area.get("files", []):
            norm = normalize_posix(str(raw_p))
            if norm in assigned:
                continue
            assigned.add(norm)
            fc = by_path.get(norm)
            role = f"Changed file ({fc.status if fc else 'M'}) in {area.get('name', 'area')}"
            area_files.append({"path": norm, "role": role})
        if not area_files:
            continue
        layer = str(area.get("layer", "other"))
        risk_focus = "high" if layer == "control-plane" else ("medium" if layer in ("domain", "infrastructure", "edge") else "low")
        groups.append(
            {
                "id": f"auto-{idx}-{layer}",
                "title": str(area.get("name", f"Group {idx}")),
                "layer": layer,
                "risk_focus": risk_focus,
                "summary": f"Deterministic grouping of {len(area_files)} changed file(s) in {area.get('name', layer)}.",
                "scrutinize": [
                    "Run `/pr-dossier` or the `documenter` agent to attach an architectural walkthrough and targeted scrutiny points."
                ],
                "files": area_files,
            }
        )

    remaining = [f for f in files if normalize_posix(f.path) not in assigned]
    if remaining:
        groups.append(
            {
                "id": "auto-other-files",
                "title": "Other Changed Files",
                "layer": "other",
                "risk_focus": "low",
                "summary": f"{len(remaining)} additional changed file(s) outside named impact areas.",
                "scrutinize": ["Verify scope minimalism and adherence to repository naming conventions."],
                "files": [{"path": normalize_posix(f.path), "role": f"Changed file ({f.status})"} for f in remaining],
            }
        )
    return groups


def _render_check_runs(check_runs: tuple[CheckRun, ...]) -> str:
    by_name: dict[str, CheckRun] = {}
    for cr in check_runs:
        by_name[cr.name.lower()] = cr

    rows: list[str] = []
    seen: set[str] = set()

    for gate in EXPECTED_GATES:
        cr = by_name.get(gate)
        seen.add(gate)
        if cr is None:
            rows.append(
                "<tr>"
                f'<td class="mono">{escape_html(gate)}</td>'
                '<td><span class="badge badge-subtle">Not reported</span></td>'
                '<td class="muted small">—</td>'
                "</tr>"
            )
        else:
            rows.append(_render_check_run_row(cr))

    for cr in check_runs:
        if cr.name.lower() in seen:
            continue
        rows.append(_render_check_run_row(cr))

    return (
        '<div class="table-wrap"><table>'
        "<thead><tr><th>Check / Gate</th><th>Status</th><th>Details</th></tr></thead>"
        f"<tbody>{''.join(rows)}</tbody>"
        "</table></div>"
    )


def _render_check_run_row(cr: CheckRun) -> str:
    conc = (cr.conclusion or cr.status or "pending").lower()
    if conc == "success":
        badge = '<span class="badge badge-success">PASS</span>'
    elif conc in ("failure", "timed_out", "action_required"):
        badge = f'<span class="badge badge-failure">{escape_html(conc.upper())}</span>'
    elif conc in ("skipped", "neutral", "cancelled"):
        badge = f'<span class="badge badge-subtle">{escape_html(conc.upper())}</span>'
    else:
        badge = f'<span class="badge badge-pending">{escape_html(conc.upper())}</span>'

    url = safe_url(cr.url)
    link_html = (
        f'<a href="{escape_attr(url)}" target="_blank" rel="noopener noreferrer">Open run →</a>'
        if url
        else '<span class="muted small">—</span>'
    )
    return f'<tr><td class="mono">{escape_html(cr.name)}</td><td>{badge}</td><td>{link_html}</td></tr>'


def _render_critic_panel(critic: CriticReport) -> str:
    if not critic.present:
        return (
            '<div class="banner banner-info" style="margin-bottom:0">'
            "<strong>Critic Audit Pending:</strong> No standalone Critic report (`<!-- shed-critic-report -->`) "
            "has been posted for this PR yet. Run <code>/critic-review</code> or invoke the independent "
            "<code>critic</code> agent before merge."
            "</div>"
        )

    meta_parts: list[str] = []
    if critic.scope_assessed:
        meta_parts.append(f"<li><strong>Scope Assessed:</strong> {escape_html(critic.scope_assessed)}</li>")
    meta_parts.append(
        f"<li><strong>Blocking Issues:</strong> <span class=\"mono\">{critic.blocking_count}</span> · "
        f"<strong>Non-Blocking Suggestions:</strong> <span class=\"mono\">{critic.non_blocking_count}</span></li>"
    )
    if critic.qualitative_delta:
        meta_parts.append(f"<li><strong>Critic Qualitative Delta:</strong> {escape_html(critic.qualitative_delta)}</li>")
    if critic.author:
        src_url = safe_url(critic.comment_url)
        author_html = f"<code>{escape_html(critic.author)}</code>"
        if src_url:
            author_html += f' · <a href="{escape_attr(src_url)}" target="_blank" rel="noopener noreferrer">View source comment →</a>'
        meta_parts.append(f"<li><strong>Audit Source:</strong> {author_html}</li>")

    blocking_html = ""
    if critic.blocking_findings:
        items = "".join(
            '<div class="finding-card finding-blocking">'
            f'<div><strong>[{escape_html(f.category)}'
            + (f" — <code>{escape_html(f.location)}</code>" if f.location else "")
            + "]</strong></div>"
            f'<div class="small" style="margin-top:0.25rem">{escape_html(f.description)}</div>'
            "</div>"
            for f in critic.blocking_findings
        )
        blocking_html = f'<h4 style="margin:0.85rem 0 0.45rem">Blocking Findings (Must Fix Before Merge)</h4>{items}'
    elif critic.verdict == "PASS":
        blocking_html = '<p class="small muted" style="margin:0.75rem 0 0">No blocking findings reported.</p>'

    notes_html = ""
    if critic.non_blocking_observations:
        items = "".join(
            '<div class="finding-card finding-note">'
            f'<div><strong>[{escape_html(f.category)}'
            + (f" — <code>{escape_html(f.location)}</code>" if f.location else "")
            + "]</strong></div>"
            f'<div class="small" style="margin-top:0.25rem">{escape_html(f.description)}</div>'
            "</div>"
            for f in critic.non_blocking_observations
        )
        notes_html = f'<h4 style="margin:0.85rem 0 0.45rem">Non-Blocking Observations</h4>{items}'

    return (
        f'<div style="margin-bottom:0.65rem">{_verdict_badge(critic.verdict)} '
        '<span class="badge badge-subtle">Read-Only Independent Verdict</span></div>'
        f'<ul style="margin:0.4rem 0 0;padding-left:1.2rem">{"".join(meta_parts)}</ul>'
        f"{blocking_html}{notes_html}"
    )


def _render_workbench_script(storage_key: str, has_diagrams: bool) -> str:
    """Single inline JS block (hashed for strict CSP script-src)."""
    key_json = (
        json.dumps(storage_key)
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("&", "\\u0026")
    )
    has_diag_js = "true" if has_diagrams else "false"
    return f"""
(function() {{
  const STORAGE_KEY = {key_json};
  const THEME_KEY = "shed:theme";
  const HAS_DIAGRAMS = {has_diag_js};

  function safeGet(key) {{
    try {{ return window.localStorage.getItem(key); }} catch (_e) {{ return null; }}
  }}
  function safeSet(key, val) {{
    try {{ window.localStorage.setItem(key, val); }} catch (_e) {{}}
  }}
  function safeRemove(key) {{
    try {{ window.localStorage.removeItem(key); }} catch (_e) {{}}
  }}

  function loadState() {{
    try {{
      const parsed = JSON.parse(safeGet(STORAGE_KEY) || "{{}}");
      return {{ files: parsed.files || {{}}, steps: parsed.steps || {{}} }};
    }} catch (_e) {{
      return {{ files: {{}}, steps: {{}} }};
    }}
  }}
  let state = loadState();
  function saveState() {{ safeSet(STORAGE_KEY, JSON.stringify(state)); }}

  function currentTheme() {{
    const explicit = document.documentElement.getAttribute("data-theme");
    if (explicit === "dark" || explicit === "light") return explicit;
    return window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  }}

  function applyTheme(theme) {{
    document.documentElement.setAttribute("data-theme", theme);
    const btn = document.getElementById("theme-toggle");
    if (btn) btn.textContent = theme === "dark" ? "☀ Light Mode" : "☾ Dark Mode";
    if (HAS_DIAGRAMS) renderMermaidDiagrams(theme);
  }}

  const savedTheme = safeGet(THEME_KEY);
  if (savedTheme === "dark" || savedTheme === "light") {{
    document.documentElement.setAttribute("data-theme", savedTheme);
  }}

  function updateProgress() {{
    const fileBoxes = Array.from(document.querySelectorAll(".file-check"));
    const uniquePaths = new Set();
    const reviewedPaths = new Set();
    fileBoxes.forEach((cb) => {{
      const p = cb.getAttribute("data-file-path") || "";
      uniquePaths.add(p);
      const checked = Boolean(state.files[p]);
      cb.checked = checked;
      const row = cb.closest(".file-row");
      if (row) row.classList.toggle("is-reviewed", checked);
      if (checked) reviewedPaths.add(p);
    }});

    const stepBoxes = Array.from(document.querySelectorAll(".step-check"));
    let stepsDone = 0;
    stepBoxes.forEach((scb) => {{
      const gid = scb.getAttribute("data-group-id") || "";
      const card = scb.closest(".walkthrough-card");
      const groupFiles = card ? Array.from(card.querySelectorAll(".file-check")) : [];
      const allGroupDone = groupFiles.length > 0 && groupFiles.every((cb) => cb.checked);
      const stepDone = Boolean(state.steps[gid]) || allGroupDone;
      scb.checked = stepDone;
      if (card) card.classList.toggle("is-reviewed", stepDone);
      if (stepDone) stepsDone += 1;
    }});

    const totalFiles = uniquePaths.size;
    const doneFiles = reviewedPaths.size;
    const pct = totalFiles > 0 ? Math.round((doneFiles / totalFiles) * 100) : 0;
    const fill = document.getElementById("progress-fill");
    const label = document.getElementById("progress-label");
    if (fill) fill.style.width = pct + "%";
    if (label) {{
      label.textContent = doneFiles + " / " + totalFiles + " files reviewed · " + stepsDone + " / " + stepBoxes.length + " steps";
    }}
  }}

  let activeFilter = "all";
  let searchQuery = "";

  function applyFilters() {{
    const q = searchQuery.trim().toLowerCase();
    const cards = Array.from(document.querySelectorAll(".walkthrough-card"));
    let visibleGroups = 0;
    cards.forEach((card) => {{
      const layer = (card.getAttribute("data-layer") || "").toLowerCase();
      const risk = (card.getAttribute("data-risk") || "low").toLowerCase();
      const groupText = (card.getAttribute("data-search-text") || "").toLowerCase();
      const rows = Array.from(card.querySelectorAll(".file-row"));

      let layerMatch = true;
      if (activeFilter.startsWith("layer:")) {{
        layerMatch = layer === activeFilter.slice(6);
      }} else if (activeFilter === "high-signal") {{
        layerMatch = risk === "high" || risk === "critical" || layer === "control-plane";
      }}

      let visibleRows = 0;
      rows.forEach((row) => {{
        const rowText = (row.getAttribute("data-search-text") || "").toLowerCase();
        const isReviewed = row.classList.contains("is-reviewed");
        const unreviewedMatch = activeFilter !== "unreviewed" || !isReviewed;
        const queryMatch = !q || rowText.includes(q) || groupText.includes(q);
        const show = layerMatch && unreviewedMatch && queryMatch;
        row.classList.toggle("hidden", !show);
        if (show) visibleRows += 1;
      }});

      const showCard = visibleRows > 0;
      card.classList.toggle("hidden", !showCard);
      if (showCard) visibleGroups += 1;
    }});
    const emptyEl = document.getElementById("walkthrough-empty");
    if (emptyEl) emptyEl.classList.toggle("hidden", visibleGroups > 0);
  }}

  function renderMermaidDiagrams(theme) {{
    if (!window.mermaid) return;
    const hosts = Array.from(document.querySelectorAll(".mermaid-host"));
    if (!hosts.length) return;
    try {{
      window.mermaid.initialize({{
        startOnLoad: false,
        securityLevel: "strict",
        theme: theme === "dark" ? "dark" : "default"
      }});
      hosts.forEach((host, idx) => {{
        const srcEl = host.querySelector(".mermaid-source");
        const target = host.querySelector(".mermaid-rendered");
        if (!srcEl || !target) return;
        const code = srcEl.textContent || "";
        window.mermaid.render("shed-mmd-" + idx + "-" + Date.now(), code).then((res) => {{
          target.innerHTML = res.svg;
          target.classList.remove("hidden");
          srcEl.classList.add("hidden");
        }}).catch(() => {{
          target.classList.add("hidden");
          srcEl.classList.remove("hidden");
        }});
      }});
    }} catch (_err) {{
      // Keep readable <pre> fallback visible
    }}
  }}

  document.addEventListener("DOMContentLoaded", () => {{
    applyTheme(currentTheme());
    updateProgress();
    applyFilters();

    const themeBtn = document.getElementById("theme-toggle");
    if (themeBtn) {{
      themeBtn.addEventListener("click", () => {{
        const next = currentTheme() === "dark" ? "light" : "dark";
        safeSet(THEME_KEY, next);
        applyTheme(next);
      }});
    }}

    document.querySelectorAll(".file-check").forEach((cb) => {{
      cb.addEventListener("change", () => {{
        const p = cb.getAttribute("data-file-path") || "";
        state.files[p] = cb.checked;
        if (!cb.checked) {{
          const card = cb.closest(".walkthrough-card");
          const scb = card ? card.querySelector(".step-check") : null;
          if (scb) state.steps[scb.getAttribute("data-group-id") || ""] = false;
        }}
        saveState();
        updateProgress();
        applyFilters();
      }});
    }});

    document.querySelectorAll(".step-check").forEach((scb) => {{
      scb.addEventListener("change", () => {{
        const gid = scb.getAttribute("data-group-id") || "";
        state.steps[gid] = scb.checked;
        const card = scb.closest(".walkthrough-card");
        if (card) {{
          card.querySelectorAll(".file-check").forEach((cb) => {{
            state.files[cb.getAttribute("data-file-path") || ""] = scb.checked;
          }});
        }}
        saveState();
        updateProgress();
        applyFilters();
      }});
    }});

    const searchEl = document.getElementById("file-search");
    if (searchEl) {{
      searchEl.addEventListener("input", () => {{
        searchQuery = searchEl.value || "";
        applyFilters();
      }});
    }}

    document.querySelectorAll(".filter-chip").forEach((chip) => {{
      chip.addEventListener("click", () => {{
        document.querySelectorAll(".filter-chip").forEach((c) => c.classList.remove("active"));
        chip.classList.add("active");
        activeFilter = chip.getAttribute("data-filter") || "all";
        applyFilters();
      }});
    }});

    const resetBtn = document.getElementById("reset-progress");
    if (resetBtn) {{
      resetBtn.addEventListener("click", () => {{
        state = {{ files: {{}}, steps: {{}} }};
        safeRemove(STORAGE_KEY);
        updateProgress();
        applyFilters();
      }});
    }}

    const toggleDetailsBtn = document.getElementById("toggle-all-evidence");
    if (toggleDetailsBtn) {{
      let expanded = false;
      toggleDetailsBtn.addEventListener("click", () => {{
        expanded = !expanded;
        document.querySelectorAll("details.pillar-detail").forEach((d) => {{ d.open = expanded; }});
        toggleDetailsBtn.textContent = expanded ? "Collapse Evidence" : "Expand All Evidence";
      }});
    }}

    if (HAS_DIAGRAMS) {{
      window.addEventListener("load", () => renderMermaidDiagrams(currentTheme()));
    }}
  }});
}})();
""".strip()


def render_pr_dossier_html(
    *,
    change_risk: dict[str, Any],
    files: list[FileChange],
    pr_meta: PRMetadata,
    narrative: NarrativeResult,
    critic: CriticReport,
    hub_relative_url: str = "",
) -> str:
    """Render a complete, self-contained interactive HTML5 PR Dossier."""
    overall_score = int(change_risk.get("overall_score", 0))
    raw_score = int(change_risk.get("raw_score", overall_score))
    applied_floor = int(change_risk.get("applied_floor", 0))
    risk_tier = str(change_risk.get("risk_tier", "Low"))
    components = change_risk.get("components", {})
    size = components.get("size", {})
    br = components.get("blast_radius", {})
    vgap = components.get("verification_gap", {})
    pillar_comp = int(components.get("pillar_composite_score", 0))
    impact_areas = list(change_risk.get("impact_areas", []))
    pillars = change_risk.get("pillars", {})
    escalations = list(change_risk.get("escalations", []))
    rec_actions = list(change_risk.get("recommended_actions", []))

    file_by_path = {normalize_posix(f.path): f for f in files}
    head_sha = pr_meta.head_sha or str(change_risk.get("diff_scope", {}).get("head_ref", "local"))
    short_sha = head_sha[:12] if head_sha else "local"
    pr_id_label = f"PR #{pr_meta.pr_number}" if pr_meta.pr_number is not None else "Local Diff"
    page_title = f"Shed PR Dossier — {pr_id_label}: {pr_meta.title}"
    storage_key = f"shed:pr-dossier:{pr_meta.repo}:{pr_meta.pr_number or 'local'}:{short_sha}"

    # Determine walkthrough groups
    has_valid_narrative = narrative.present and narrative.valid
    if has_valid_narrative:
        groups = list(narrative.data.get("walkthrough_groups", []))
        if narrative.uncovered_files:
            groups.append(
                {
                    "id": "uncovered-changed-files",
                    "title": "Other Changed Files (Not Covered in Narrative)",
                    "layer": "other",
                    "risk_focus": "medium",
                    "summary": (
                        f"{len(narrative.uncovered_files)} changed file(s) in the git diff were not listed in the "
                        "documenter walkthrough groups and are surfaced automatically for complete review coverage."
                    ),
                    "scrutinize": [
                        "Confirm these files belong in this PR scope and did not escape walkthrough review."
                    ],
                    "files": [
                        {
                            "path": p,
                            "role": f"Uncovered diff file ({file_by_path[p].status if p in file_by_path else 'M'})",
                        }
                        for p in narrative.uncovered_files
                    ],
                }
            )
    else:
        groups = _synthesize_deterministic_groups(files, impact_areas)

    diagrams = list(narrative.data.get("diagrams", [])) if has_valid_narrative else []
    has_diagrams = bool(diagrams)

    # Inline SVGs
    gauge_svg = render_risk_gauge_svg(overall_score, risk_tier, raw_score=raw_score, applied_floor=applied_floor)
    radar_svg = render_waf_radar_svg(pillars)
    arch_svg = render_architecture_map_svg(impact_areas, br)
    blast_svg = render_blast_radius_graph_svg(br, impact_areas)

    # Banners
    banners: list[str] = []
    if narrative.present and not narrative.valid:
        err_items = "".join(f"<li>{escape_html(redact_secrets(e))}</li>" for e in narrative.errors[:8])
        banners.append(
            '<div class="banner banner-error">'
            "<strong>Narrative Rejected (Falling Back to Deterministic Mode):</strong> "
            "The supplied narrative failed schema or security validation."
            f'<ul style="margin:0.4rem 0 0;padding-left:1.2rem">{err_items}</ul>'
            "</div>"
        )
    elif not has_valid_narrative:
        banners.append(
            '<div class="banner banner-info">'
            "<strong>Deterministic-Only Mode:</strong> Rendering live Change Risk, 6-pillar Well-Architected signals, "
            "architecture impact maps, CI gates, and file inventory. Run <code>/pr-dossier</code> or invoke the "
            "<code>documenter</code> agent to enrich this dossier with an executive walkthrough and issue traceability."
            "</div>"
        )
    elif narrative.is_stale:
        banners.append(
            '<div class="banner banner-warn">'
            f"<strong>Stale Walkthrough Warning:</strong> This narrative was written for commit "
            f"<code>{escape_html(narrative.narrative_sha[:12])}</code>, while the PR head is now "
            f"<code>{escape_html(short_sha)}</code>. Deterministic risk metrics, blast radius, CI checks, and file stats "
            "below reflect the latest commit; re-run <code>documenter</code> to refresh the prose walkthrough."
            "</div>"
        )

    # Section 1: Header & Executive Summary + Issue Traceability
    exec_html = ""
    trace_html = ""
    notes_html = ""
    if has_valid_narrative:
        es = narrative.data.get("executive_summary", {})
        bc_list = es.get("breaking_changes") or []
        fu_list = es.get("follow_ups") or []
        bc_html = (
            '<div class="banner banner-warn" style="margin-top:0.75rem;margin-bottom:0.5rem">'
            "<strong>Breaking Changes:</strong><ul style=\"margin:0.3rem 0 0;padding-left:1.2rem\">"
            + "".join(f"<li>{escape_html(item)}</li>" for item in bc_list)
            + "</ul></div>"
            if bc_list
            else ""
        )
        fu_html = (
            '<div style="margin-top:0.65rem"><strong>Follow-ups:</strong>'
            '<ul style="margin:0.3rem 0 0;padding-left:1.2rem">'
            + "".join(f"<li>{escape_html(item)}</li>" for item in fu_list)
            + "</ul></div>"
            if fu_list
            else ""
        )
        prov_bits = [
            f"Agent: <code>{escape_html(narrative.data.get('author_agent', 'documenter'))}</code>",
            f"SHA: <code>{escape_html(narrative.narrative_sha[:12])}</code>",
            f"Generated: <code>{escape_html(narrative.data.get('generated_at', ''))}</code>",
        ]
        if narrative.data.get("model"):
            prov_bits.append(f"Model: <code>{escape_html(narrative.data['model'])}</code>")
        exec_html = (
            '<div class="card">'
            f'<div class="card-title"><span>Executive Summary</span>'
            f'<span class="badge badge-low">Enriched Narrative</span></div>'
            f'<p style="font-size:1.04rem;font-weight:650;margin:0 0 0.7rem">{escape_html(es.get("headline", ""))}</p>'
            '<div class="grid-2">'
            f'<div><div class="metric-label">Problem / Context</div><p style="margin:0.35rem 0 0">{escape_html(es.get("problem", ""))}</p></div>'
            f'<div><div class="metric-label">Approach</div><p style="margin:0.35rem 0 0">{escape_html(es.get("approach", ""))}</p></div>'
            "</div>"
            f"{bc_html}{fu_html}"
            f'<div class="small muted" style="margin-top:0.85rem">{" · ".join(prov_bits)}</div>'
            "</div>"
        )

        it = narrative.data.get("issue_traceability") or {}
        criteria = it.get("acceptance_criteria") or []
        if it.get("issue_number") or criteria:
            issue_link = ""
            iurl = safe_url(it.get("issue_url"))
            inumber = it.get("issue_number")
            ititle = it.get("issue_title") or ""
            if inumber:
                label = f"Issue #{inumber}" + (f": {ititle}" if ititle else "")
                issue_link = (
                    f'<a href="{escape_attr(iurl)}" target="_blank" rel="noopener noreferrer">{escape_html(label)}</a>'
                    if iurl
                    else escape_html(label)
                )
            ac_rows = ""
            for ac in criteria:
                st = str(ac.get("status", "unverified"))
                ef_links = []
                for fp in ac.get("evidence_files") or []:
                    norm_fp = normalize_posix(str(fp))
                    url = github_pr_file_url(pr_meta.pr_url, norm_fp)
                    if url:
                        ef_links.append(
                            f'<a href="{escape_attr(url)}" target="_blank" rel="noopener noreferrer"><code>{escape_html(norm_fp)}</code></a>'
                        )
                    else:
                        ef_links.append(f"<code>{escape_html(norm_fp)}</code>")
                ac_rows += (
                    "<tr>"
                    f"<td>{escape_html(ac.get('criterion', ''))}</td>"
                    f'<td><span class="badge badge-{escape_attr(st)}">{escape_html(st.upper())}</span></td>'
                    f"<td>{', '.join(ef_links) or '<span class=\"muted\">—</span>'}</td>"
                    f'<td class="small muted">{escape_html(ac.get("notes", ""))}</td>'
                    "</tr>"
                )
            trace_html = (
                '<div class="card">'
                f'<div class="card-title"><span>Issue Traceability &amp; Acceptance Criteria</span>'
                f'<span class="small">{issue_link}</span></div>'
                + (
                    '<div class="table-wrap"><table>'
                    "<thead><tr><th>Acceptance Criterion</th><th>Status</th><th>Evidence Files</th><th>Notes</th></tr></thead>"
                    f"<tbody>{ac_rows}</tbody></table></div>"
                    if ac_rows
                    else '<p class="muted small" style="margin:0">No acceptance criteria items recorded.</p>'
                )
                + "</div>"
            )

        rnotes = narrative.data.get("reviewer_notes") or []
        if rnotes:
            notes_html = (
                '<div class="card">'
                '<div class="card-title"><span>High-Signal Reviewer Notes</span></div>'
                '<ul style="margin:0;padding-left:1.2rem">'
                + "".join(f"<li>{escape_html(n)}</li>" for n in rnotes)
                + "</ul></div>"
            )

    # Section 2: Guided Review Walkthrough
    layers_present = sorted({str(g.get("layer", "other")) for g in groups})
    filter_chips = [
        '<button type="button" class="chip filter-chip active" data-filter="all">All</button>',
        '<button type="button" class="chip filter-chip" data-filter="unreviewed">Unreviewed</button>',
        '<button type="button" class="chip filter-chip" data-filter="high-signal">High-Signal</button>',
    ]
    for lyr in layers_present:
        filter_chips.append(
            f'<button type="button" class="chip filter-chip" data-filter="layer:{escape_attr(lyr)}">{escape_html(lyr)}</button>'
        )

    walkthrough_cards: list[str] = []
    for step_idx, grp in enumerate(groups, start=1):
        gid = str(grp.get("id", f"group-{step_idx}"))
        layer = str(grp.get("layer", "other"))
        rf = str(grp.get("risk_focus", "low")).lower()
        rf_tier = {"low": "Low", "medium": "Medium", "high": "High", "critical": "Critical"}.get(rf, "Low")
        title = str(grp.get("title", f"Step {step_idx}"))
        summary = str(grp.get("summary", ""))
        scrutinize = grp.get("scrutinize") or []
        gfiles = grp.get("files") or []

        scr_html = ""
        if scrutinize:
            scr_html = (
                '<div class="scrutinize-box">'
                '<div class="small" style="font-weight:700">What to Scrutinize</div>'
                "<ul>" + "".join(f"<li>{escape_html(s)}</li>" for s in scrutinize) + "</ul>"
                "</div>"
            )

        file_rows_html: list[str] = []
        for fitem in gfiles:
            fpath = normalize_posix(str(fitem.get("path", "")))
            frole = str(fitem.get("role", ""))
            ahint = str(fitem.get("anchor_hint", ""))
            fc = file_by_path.get(fpath)
            status_code = fc.status if fc else "M"
            stats_html = (
                f'<span class="mono small"><span class="stat-add">+{fc.additions}</span> '
                f'<span class="stat-del">-{fc.deletions}</span></span>'
                if fc is not None
                else '<span class="muted small mono">diff</span>'
            )
            hint_html = f' · <code class="small">{escape_html(ahint)}</code>' if ahint else ""
            search_blob = f"{fpath} {frole} {ahint}"
            file_rows_html.append(
                f'<div class="file-row" data-search-text="{escape_attr(search_blob)}">'
                '<div class="file-left">'
                f'<input type="checkbox" class="file-check no-print" data-file-path="{escape_attr(fpath)}" '
                f'aria-label="Mark {escape_attr(fpath)} reviewed">'
                "<div>"
                f'<div>{_status_badge(status_code)} <span class="file-path mono">{escape_html(fpath)}</span>{hint_html}</div>'
                f'<div class="file-role">{escape_html(frole)}</div>'
                "</div></div>"
                f'<div class="file-right">{stats_html}{_file_link_html(pr_meta.pr_url, fpath)}</div>'
                "</div>"
            )

        group_search = f"{title} {layer} {summary}"
        walkthrough_cards.append(
            f'<article class="card walkthrough-card risk-{escape_attr(rf)}" '
            f'data-layer="{escape_attr(layer)}" data-risk="{escape_attr(rf)}" '
            f'data-search-text="{escape_attr(group_search)}">'
            '<div class="card-title">'
            f'<span><span class="badge badge-subtle mono">Step {step_idx}</span> {escape_html(title)}</span>'
            '<span style="display:flex;align-items:center;gap:0.45rem;flex-wrap:wrap">'
            f'<span class="badge badge-subtle mono">{escape_html(layer)}</span>'
            f"{_tier_badge(rf_tier)}"
            '<label class="small no-print" style="display:inline-flex;align-items:center;gap:0.35rem;cursor:pointer">'
            f'<input type="checkbox" class="step-check" data-group-id="{escape_attr(gid)}"> Mark Step Reviewed'
            "</label>"
            "</span></div>"
            f'<p style="margin:0 0 0.5rem">{escape_html(summary)}</p>'
            f"{scr_html}"
            f'<div class="file-list">{"".join(file_rows_html)}</div>'
            "</article>"
        )

    phantom_html = ""
    if has_valid_narrative and narrative.phantom_files:
        pitems = ", ".join(f"<code>{escape_html(p)}</code>" for p in narrative.phantom_files)
        phantom_html = (
            '<div class="banner banner-warn small">'
            f"<strong>Note:</strong> Narrative references file(s) not present in the current git diff: {pitems}"
            "</div>"
        )

    # Section 3: Change Risk & 6-Pillar WAF Dashboard
    esc_html = ""
    if escalations:
        esc_html = "".join(
            '<div class="banner banner-warn small" style="margin-bottom:0.55rem">'
            f"<strong>Escalation Floor (&gt;= {int(e.get('floor', 0))}):</strong> {escape_html(e.get('reason', ''))}"
            "</div>"
            for e in escalations
        )

    pillar_bars_html: list[str] = []
    pillar_accordions: list[str] = []
    for key in PILLAR_ORDER:
        p = pillars.get(key, {})
        pname = str(p.get("display_name", key))
        pscore = int(p.get("score", 0))
        ptier = str(p.get("tier", "Low"))
        scopes = p.get("scopes_triggered") or []
        evidence = p.get("evidence") or []
        prompts = p.get("review_prompts") or []
        bar_col = _pillar_bar_color(ptier)
        scope_badges = "".join(f' <span class="badge badge-subtle">{escape_html(s)}</span>' for s in scopes)

        pillar_bars_html.append(
            '<div class="pillar-bar-row">'
            f'<div class="small" style="font-weight:600">{escape_html(pname)}</div>'
            f'<div class="pillar-bar-track"><div class="pillar-bar-fill" style="width:{max(2, min(100, pscore))}%;background:{bar_col}"></div></div>'
            f'<div class="mono small" style="text-align:right"><strong>{pscore}</strong>/100</div>'
            "</div>"
        )

        ev_items = ""
        if evidence:
            for ev in evidence:
                ev_files = ", ".join(
                    (
                        f'<a href="{escape_attr(github_pr_file_url(pr_meta.pr_url, fp))}" target="_blank" rel="noopener noreferrer"><code>{escape_html(fp)}</code></a>'
                        if github_pr_file_url(pr_meta.pr_url, fp)
                        else f"<code>{escape_html(fp)}</code>"
                    )
                    for fp in (ev.get("files") or [])[:8]
                )
                ev_items += (
                    "<li>"
                    f"<code>{escape_html(ev.get('rule_id', ''))}</code> "
                    f"<strong>(+{int(ev.get('points', 0))})</strong> "
                    f'<span class="badge badge-subtle">{escape_html(ev.get("scope", ""))}</span>: '
                    f"{escape_html(ev.get('reason', ''))}"
                    + (f" — {ev_files}" if ev_files else "")
                    + "</li>"
                )
        else:
            ev_items = '<li class="muted">No heuristic signals triggered for this pillar.</li>'

        prompt_html = ""
        if prompts:
            prompt_html = (
                '<div class="small" style="margin-top:0.5rem"><strong>Review Prompts:</strong>'
                '<ul style="margin:0.25rem 0 0;padding-left:1.2rem">'
                + "".join(f"<li>{escape_html(pr)}</li>" for pr in prompts)
                + "</ul></div>"
            )

        open_attr = " open" if pscore >= 25 else ""
        pillar_accordions.append(
            f'<details class="pillar-detail"{open_attr}>'
            f"<summary>{escape_html(pname)} — <span class=\"mono\">{pscore}/100</span> {_tier_badge(ptier)}{scope_badges}</summary>"
            f'<ul class="small" style="margin:0.55rem 0 0;padding-left:1.2rem">{ev_items}</ul>'
            f"{prompt_html}"
            "</details>"
        )

    vgap_reasons = vgap.get("reasons") or []
    vgap_html = ""
    if vgap_reasons:
        vgap_html = (
            '<div class="banner banner-warn small" style="margin-top:0.65rem;margin-bottom:0">'
            f"<strong>Verification Gap (+{int(vgap.get('penalty', 0))}):</strong> "
            + escape_html(" ".join(str(r) for r in vgap_reasons))
            + "</div>"
        )

    rec_html = (
        '<ul class="small" style="margin:0.4rem 0 0;padding-left:1.2rem">'
        + "".join(f"<li>{escape_html(a)}</li>" for a in rec_actions)
        + "</ul>"
        if rec_actions
        else '<p class="small muted" style="margin:0.4rem 0 0">No special actions required.</p>'
    )

    # Section 4: Diagrams (Inline SVGs + Optional Mermaid)
    mermaid_cards_html = ""
    if diagrams:
        mcards: list[str] = []
        for idx, diag in enumerate(diagrams, start=1):
            mcards.append(
                '<div class="card mermaid-card">'
                f'<div class="card-title"><span>Diagram {idx}: {escape_html(diag.get("title", "Architecture Flow"))}</span>'
                '<span class="badge badge-subtle">Mermaid (Progressive)</span></div>'
                + (
                    f'<p class="small muted" style="margin:0 0 0.65rem">{escape_html(diag.get("caption", ""))}</p>'
                    if diag.get("caption")
                    else ""
                )
                + '<div class="mermaid-host">'
                '<div class="mermaid-rendered hidden"></div>'
                f'<pre class="mermaid-source mono">{escape_html(diag.get("mermaid", ""))}</pre>'
                "</div></div>"
            )
        mermaid_cards_html = "".join(mcards)

    # Build strict CSP with SHA-256 of inline workbench script
    workbench_js = _render_workbench_script(storage_key, has_diagrams)
    csp_hash = compute_script_csp_hash(workbench_js)
    csp_meta = build_csp_meta_tag(inline_script_hash=csp_hash, allow_mermaid_cdn=has_diagrams)

    mermaid_script_tag = (
        f'<script defer src="{escape_attr(MERMAID_CDN_URL)}" '
        f'integrity="{escape_attr(MERMAID_CDN_SRI)}" crossorigin="anonymous"></script>'
        if has_diagrams
        else ""
    )

    pr_link = safe_url(pr_meta.pr_url)
    pr_header_link = (
        f'<a class="btn no-print" href="{escape_attr(pr_link)}" target="_blank" rel="noopener noreferrer">Open PR on GitHub →</a>'
        if pr_link
        else ""
    )
    hub_link = safe_url(hub_relative_url, allow_relative=True)
    hub_btn = f'<a class="btn no-print" href="{escape_attr(hub_link)}">← PR Hub</a>' if hub_link else ""

    generated_ts = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    branch_info = (
        f"<code>{escape_html(pr_meta.base_branch)}</code> ← <code>{escape_html(pr_meta.head_branch)}</code>"
        if pr_meta.head_branch
        else f"Base: <code>{escape_html(pr_meta.base_branch)}</code>"
    )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  {csp_meta}
  <title>{escape_html(page_title)}</title>
  <style>{render_shared_css()}</style>
</head>
<body>
  <header class="topbar">
    <div class="topbar-inner">
      <div class="brand">
        <span class="brand-dot" aria-hidden="true"></span>
        <span>Shed PR Dossier</span>
        <span class="badge badge-subtle mono">{escape_html(pr_id_label)}</span>
      </div>
      <div class="progress-wrap" aria-live="polite">
        <div class="progress-track"><div id="progress-fill" class="progress-fill"></div></div>
        <span id="progress-label" class="progress-label mono">0 / {len(files)} files reviewed</span>
      </div>
      <div class="nav-actions">
        {hub_btn}
        {pr_header_link}
        <button type="button" id="theme-toggle" class="btn no-print">☾ Dark Mode</button>
      </div>
    </div>
  </header>

  <main class="container">
    <section class="card" aria-labelledby="dossier-title">
      <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:1rem;flex-wrap:wrap">
        <div>
          <h1 id="dossier-title" style="margin:0 0 0.35rem;font-size:1.4rem;line-height:1.25">{escape_html(pr_meta.title)}</h1>
          <div class="small muted">
            Repo: <code>{escape_html(pr_meta.repo)}</code> · {branch_info} · Head SHA: <code>{escape_html(short_sha)}</code>
            {f' · Author: <code>{escape_html(pr_meta.author)}</code>' if pr_meta.author else ''}
          </div>
        </div>
        <div style="display:flex;gap:0.45rem;align-items:center;flex-wrap:wrap">
          <span class="badge badge-{escape_attr(risk_tier.lower())} mono">Risk {overall_score}/100 ({escape_html(risk_tier)})</span>
          {_verdict_badge(critic.verdict)}
        </div>
      </div>
    </section>

    {"".join(banners)}
    {exec_html}
    {trace_html}
    {notes_html}

    <h2 class="section-heading" id="walkthrough">Guided Review Walkthrough</h2>
    <div class="toolbar no-print">
      <input type="search" id="file-search" class="search-input" placeholder="Filter by file path, role, or walkthrough group..." aria-label="Filter walkthrough files">
      {"".join(filter_chips)}
      <button type="button" id="reset-progress" class="btn">Reset Progress</button>
    </div>
    {phantom_html}
    <div id="walkthrough-list">
      {"".join(walkthrough_cards) or '<div class="card muted">No changed files in this diff.</div>'}
    </div>
    <div id="walkthrough-empty" class="card muted hidden">No files match the current search and filter criteria.</div>

    <h2 class="section-heading" id="change-risk">Change Risk &amp; 6-Pillar Well-Architected Dashboard</h2>
    {esc_html}
    <div class="grid-2">
      <div class="card">
        <div class="card-title"><span>Composite Risk Score</span>{_tier_badge(risk_tier)}</div>
        {gauge_svg}
        <div class="grid-4" style="margin-top:0.9rem">
          <div class="metric-box"><div class="metric-label">Size</div><div class="metric-val mono">{int(size.get("score", 0))}</div><div class="small muted mono">+{int(size.get("effective_additions", 0))}/-{int(size.get("effective_deletions", 0))}</div></div>
          <div class="metric-box"><div class="metric-label">Blast Radius</div><div class="metric-val mono">{int(br.get("score", 0))}</div><div class="small muted">{escape_html(br.get("scope_label", "Isolated"))}</div></div>
          <div class="metric-box"><div class="metric-label">WAF Composite</div><div class="metric-val mono">{pillar_comp}</div><div class="small muted">6 pillars</div></div>
          <div class="metric-box"><div class="metric-label">Verify Gap</div><div class="metric-val mono">+{int(vgap.get("penalty", 0))}</div><div class="small muted">penalty</div></div>
        </div>
        {vgap_html}
        <div style="margin-top:0.85rem">
          <div class="metric-label">Recommended Actions</div>
          {rec_html}
        </div>
      </div>

      <div class="card">
        <div class="card-title"><span>Well-Architected Framework Profile</span><span class="small muted">0–100 per pillar</span></div>
        {radar_svg}
        <div style="margin-top:0.75rem">{"".join(pillar_bars_html)}</div>
      </div>
    </div>

    <div class="card">
      <div class="card-title">
        <span>Detailed Pillar Evidence &amp; Review Prompts</span>
        <button type="button" id="toggle-all-evidence" class="btn small no-print">Expand All Evidence</button>
      </div>
      {"".join(pillar_accordions)}
    </div>

    <h2 class="section-heading" id="architecture">Architecture &amp; Blast Radius</h2>
    <div class="grid-2">
      <div class="card">
        <div class="card-title"><span>Clean Architecture Layer Impact Map</span><span class="badge badge-subtle">Inline SVG</span></div>
        {arch_svg}
      </div>
      <div class="card">
        <div class="card-title"><span>Dependency Blast-Radius Graph</span><span class="badge badge-subtle">Inline SVG</span></div>
        {blast_svg}
      </div>
    </div>
    {mermaid_cards_html}

    <h2 class="section-heading" id="verification">Verification Gates &amp; Independent Critic Audit</h2>
    <div class="grid-2">
      <div class="card">
        <div class="card-title"><span>CI Check-Run Matrix</span><span class="small muted">{len(pr_meta.check_runs)} reported</span></div>
        {_render_check_runs(pr_meta.check_runs)}
      </div>
      <div class="card">
        <div class="card-title"><span>Independent Critic Audit</span>{_verdict_badge(critic.verdict)}</div>
        {_render_critic_panel(critic)}
      </div>
    </div>

    <footer>
      <span>Generated by Shed PR Dossier Renderer · Privacy-safe metadata only (no raw diff dumps)</span>
      <span class="mono">Rendered {escape_html(generated_ts)} · Head {escape_html(short_sha)}</span>
    </footer>
  </main>

  {mermaid_script_tag}
  <script>{workbench_js}</script>
</body>
</html>
"""


def render_sticky_pr_comment(
    *,
    pr_meta: PRMetadata,
    change_risk: dict[str, Any],
    narrative: NarrativeResult,
    critic: CriticReport,
    preview_url: str = "",
    hub_url: str = "",
    artifact_url: str = "",
) -> str:
    """Render the compact sticky PR comment linking to the live PR Dossier & Hub."""
    overall = int(change_risk.get("overall_score", 0))
    tier = str(change_risk.get("risk_tier", "Low"))
    tier_icon = {"Low": "🟢", "Medium": "🟡", "High": "🟠", "Critical": "🔴"}.get(tier, "⚪")
    br = change_risk.get("components", {}).get("blast_radius", {})
    size = change_risk.get("components", {}).get("size", {})

    if narrative.present and narrative.valid:
        narrative_status = (
            f"⚠️ Stale (`{narrative.narrative_sha[:7]}` vs `{pr_meta.head_sha[:7]}`)"
            if narrative.is_stale
            else "✅ Enriched"
        )
    elif narrative.present and not narrative.valid:
        narrative_status = "❌ Invalid narrative (Deterministic-only fallback)"
    else:
        narrative_status = "ℹ️ Deterministic-only"

    critic_icon = {"PASS": "✅", "FAIL": "❌", "PENDING": "⏳"}.get(critic.verdict.upper(), "⏳")
    critic_status = f"{critic_icon} `{critic.verdict.upper()}`"

    links: list[str] = []
    safe_preview = safe_url(preview_url)
    safe_hub = safe_url(hub_url)
    safe_art = safe_url(artifact_url)
    if safe_preview:
        links.append(f"[**Open Interactive PR Dossier**]({safe_preview})")
    if safe_hub:
        links.append(f"[PR Review Hub]({safe_hub})")
    if safe_art:
        links.append(f"[Download HTML Artifact]({safe_art})")

    headline_line = ""
    if narrative.present and narrative.valid:
        hl = " ".join(str(narrative.data.get("executive_summary", {}).get("headline", "")).split())
        if hl:
            headline_line = f"\n> {hl}\n"

    lines = [
        STICKY_COMMENT_MARKER,
        f"## 📋 Shed PR Dossier — {tier_icon} **{overall}/100 ({tier})**",
        "",
        " · ".join(links) if links else "_Dossier HTML uploaded as workflow artifact `pr-dossier-html`._",
        headline_line.rstrip(),
        "",
        "| Change Risk | Blast Radius | Diff Size | Narrative | Independent Critic |",
        "| --- | --- | --- | --- | --- |",
        (
            f"| {tier_icon} `{overall}/100` ({tier}) | `{br.get('scope_label', 'Isolated')}` ({br.get('score', 0)}/100) | "
            f"`+{size.get('effective_additions', 0)} / -{size.get('effective_deletions', 0)}` across `{size.get('files_changed', 0)}` file(s) | "
            f"{narrative_status} | {critic_status} |"
        ),
        "",
        f"<sub>Head SHA: `{(pr_meta.head_sha or 'local')[:12]}` · Updated automatically by `.github/workflows/pr-dossier.yml`</sub>",
        "",
    ]
    return "\n".join(line for line in lines if line is not None)
