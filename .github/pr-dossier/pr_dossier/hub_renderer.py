"""GitHub Pages PR Review Hub (/index.html) and Merged PR Changelog (/changelog/index.html) renderer."""

from __future__ import annotations

import datetime as dt
import json
import shutil
from pathlib import Path
from typing import Any

from .html_renderer import render_shared_css
from .models import (
    DossierError,
    build_csp_meta_tag,
    compute_script_csp_hash,
    escape_attr,
    escape_html,
    safe_url,
)


def default_manifest(repo: str = "steve-hawkins/shed") -> dict[str, Any]:
    return {
        "schema_version": "1.0",
        "repo": repo,
        "updated_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "open_prs": [],
        "merged_prs": [],
    }


def load_manifest(site_dir: Path, repo: str = "steve-hawkins/shed") -> dict[str, Any]:
    manifest_path = site_dir / "manifest.json"
    if not manifest_path.is_file():
        return default_manifest(repo)
    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise DossierError(f"Failed to read manifest.json ({manifest_path}): {exc}") from exc
    if not isinstance(data, dict):
        raise DossierError(f"Invalid manifest.json format in {manifest_path}")
    data.setdefault("schema_version", "1.0")
    data.setdefault("repo", repo)
    data.setdefault("open_prs", [])
    data.setdefault("merged_prs", [])
    return data


def _validate_pr_number(pr_number: int) -> int:
    if isinstance(pr_number, bool) or not isinstance(pr_number, int) or pr_number < 1:
        raise DossierError(f"pr_number must be a positive integer (got {pr_number!r})")
    return pr_number


def _normalize_entry(entry: dict[str, Any], pr_number: int, *, is_merged: bool) -> dict[str, Any]:
    now_iso = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    areas = [str(a) for a in (entry.get("impacted_areas") or []) if str(a).strip()]
    base: dict[str, Any] = {
        "pr_number": pr_number,
        "title": str(entry.get("title") or f"Pull Request #{pr_number}"),
        "pr_url": safe_url(str(entry.get("pr_url") or "")),
        "author": str(entry.get("author") or ""),
        "head_sha": str(entry.get("head_sha") or ""),
        "overall_score": int(entry.get("overall_score", 0)),
        "risk_tier": str(entry.get("risk_tier") or "Low"),
        "scope_label": str(entry.get("scope_label") or "Isolated"),
        "files_changed": int(entry.get("files_changed", 0)),
        "has_narrative": bool(entry.get("has_narrative", False)),
        "is_stale": bool(entry.get("is_stale", False)),
        "critic_verdict": str(entry.get("critic_verdict") or "PENDING").upper(),
        "impacted_areas": areas,
        "headline": str(entry.get("headline") or ""),
    }
    if is_merged:
        base["merged_at"] = str(entry.get("merged_at") or now_iso)
        base["archive_path"] = f"changelog/pr-{pr_number}/"
    else:
        base["updated_at"] = str(entry.get("updated_at") or now_iso)
        base["preview_path"] = f"pr-{pr_number}/"
    return base


def _tier_badge(tier: str) -> str:
    cls = {
        "Low": "badge-low",
        "Medium": "badge-medium",
        "High": "badge-high",
        "Critical": "badge-critical",
    }.get(tier, "badge-subtle")
    return f'<span class="badge {cls}">{escape_html(tier)}</span>'


def _critic_badge(verdict: str) -> str:
    v = (verdict or "PENDING").upper()
    cls = "badge-pass" if v == "PASS" else ("badge-fail" if v == "FAIL" else "badge-pending")
    return f'<span class="badge {cls}">{escape_html(v)}</span>'


def _hub_client_script() -> str:
    return """
(function() {
  const THEME_KEY = "shed:theme";
  function safeGet(k) { try { return window.localStorage.getItem(k); } catch (_e) { return null; } }
  function safeSet(k, v) { try { window.localStorage.setItem(k, v); } catch (_e) {} }
  function currentTheme() {
    const t = document.documentElement.getAttribute("data-theme");
    if (t === "dark" || t === "light") return t;
    return window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  }
  function applyTheme(theme) {
    document.documentElement.setAttribute("data-theme", theme);
    const btn = document.getElementById("theme-toggle");
    if (btn) btn.textContent = theme === "dark" ? "☀ Light Mode" : "☾ Dark Mode";
  }
  const saved = safeGet(THEME_KEY);
  if (saved === "dark" || saved === "light") document.documentElement.setAttribute("data-theme", saved);

  document.addEventListener("DOMContentLoaded", () => {
    applyTheme(currentTheme());
    const btn = document.getElementById("theme-toggle");
    if (btn) {
      btn.addEventListener("click", () => {
        const next = currentTheme() === "dark" ? "light" : "dark";
        safeSet(THEME_KEY, next);
        applyTheme(next);
      });
    }

    const searchInput = document.getElementById("hub-search");
    const areaSelect = document.getElementById("area-filter");
    const chips = Array.from(document.querySelectorAll(".tier-chip"));
    const rows = Array.from(document.querySelectorAll("#filterable-tbody .pr-row"));
    const emptyEl = document.getElementById("empty-state");
    let activeTier = "all";

    function filterRows() {
      const q = (searchInput ? searchInput.value : "").trim().toLowerCase();
      const area = (areaSelect ? areaSelect.value : "all").toLowerCase();
      let shown = 0;
      rows.forEach((row) => {
        const tier = (row.getAttribute("data-tier") || "").toLowerCase();
        const areas = (row.getAttribute("data-areas") || "").toLowerCase();
        const blob = (row.getAttribute("data-search") || "").toLowerCase();
        const okTier = activeTier === "all" || tier === activeTier;
        const okArea = area === "all" || areas.includes(area);
        const okQ = !q || blob.includes(q);
        const show = okTier && okArea && okQ;
        row.classList.toggle("hidden", !show);
        if (show) shown += 1;
      });
      if (emptyEl) emptyEl.classList.toggle("hidden", shown > 0);
    }

    if (searchInput) searchInput.addEventListener("input", filterRows);
    if (areaSelect) areaSelect.addEventListener("change", filterRows);
    chips.forEach((chip) => {
      chip.addEventListener("click", () => {
        chips.forEach((c) => c.classList.remove("active"));
        chip.classList.add("active");
        activeTier = (chip.getAttribute("data-tier") || "all").toLowerCase();
        filterRows();
      });
    });
  });
})();
""".strip()


def _render_pr_row(item: dict[str, Any], *, href: str, date_label: str) -> str:
    pr_num = int(item.get("pr_number", 0))
    title = str(item.get("title", f"PR #{pr_num}"))
    headline = str(item.get("headline", ""))
    tier = str(item.get("risk_tier", "Low"))
    score = int(item.get("overall_score", 0))
    verdict = str(item.get("critic_verdict", "PENDING"))
    areas = list(item.get("impacted_areas") or [])
    author = str(item.get("author", ""))
    pr_url = safe_url(str(item.get("pr_url", "")))
    has_narr = bool(item.get("has_narrative", False))
    is_stale = bool(item.get("is_stale", False))

    narr_badge = (
        '<span class="badge badge-stale">Stale</span>'
        if (has_narr and is_stale)
        else ('<span class="badge badge-low">Enriched</span>' if has_narr else '<span class="badge badge-subtle">Deterministic</span>')
    )
    area_pills = "".join(f'<span class="badge badge-subtle">{escape_html(a)}</span> ' for a in areas[:4])
    search_blob = f"#{pr_num} {title} {headline} {author} {tier} {' '.join(areas)}"
    gh_link = (
        f' · <a href="{escape_attr(pr_url)}" target="_blank" rel="noopener noreferrer" class="small">GitHub PR →</a>'
        if pr_url
        else ""
    )

    return (
        f'<tr class="pr-row" data-tier="{escape_attr(tier.lower())}" '
        f'data-areas="{escape_attr("|".join(areas).lower())}" '
        f'data-search="{escape_attr(search_blob)}">'
        f'<td class="mono"><strong>#{pr_num}</strong></td>'
        "<td>"
        f'<div><a href="{escape_attr(href)}" style="font-weight:700">{escape_html(title)}</a></div>'
        + (f'<div class="small muted">{escape_html(headline)}</div>' if headline else "")
        + f'<div class="small muted" style="margin-top:0.2rem">{area_pills}'
        + (f"Author: <code>{escape_html(author)}</code>" if author else "")
        + f"{gh_link}</div>"
        "</td>"
        f'<td class="mono"><strong>{score}</strong>/100 {_tier_badge(tier)}</td>'
        f"<td>{narr_badge}</td>"
        f"<td>{_critic_badge(verdict)}</td>"
        f'<td class="mono small muted">{escape_html(date_label[:16].replace("T", " "))}</td>'
        "</tr>"
    )


def render_hub_index_html(manifest: dict[str, Any]) -> str:
    """Render the GitHub Pages root Shed PR Review Hub (/index.html)."""
    repo = str(manifest.get("repo") or "steve-hawkins/shed")
    open_prs = list(manifest.get("open_prs") or [])
    merged_prs = list(manifest.get("merged_prs") or [])
    updated_at = str(manifest.get("updated_at") or "")

    high_open = sum(1 for p in open_prs if str(p.get("risk_tier", "")).lower() in ("high", "critical"))
    open_rows = "".join(
        _render_pr_row(
            p,
            href=f"pr-{int(p['pr_number'])}/index.html",
            date_label=str(p.get("updated_at", "")),
        )
        for p in open_prs
    )
    recent_merged = merged_prs[:10]
    merged_rows = "".join(
        _render_pr_row(
            p,
            href=f"changelog/pr-{int(p['pr_number'])}/index.html",
            date_label=str(p.get("merged_at", "")),
        )
        for p in recent_merged
    )

    script = _hub_client_script()
    csp_meta = build_csp_meta_tag(inline_script_hash=compute_script_csp_hash(script), allow_mermaid_cdn=False)

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  {csp_meta}
  <title>Shed PR Review Hub — {escape_html(repo)}</title>
  <style>{render_shared_css()}</style>
</head>
<body>
  <header class="topbar">
    <div class="topbar-inner">
      <div class="brand">
        <span class="brand-dot" aria-hidden="true"></span>
        <span>Shed PR Review Hub</span>
        <span class="badge badge-subtle mono">{escape_html(repo)}</span>
      </div>
      <div class="nav-actions">
        <a class="btn btn-primary" href="index.html">Open PRs ({len(open_prs)})</a>
        <a class="btn" href="changelog/index.html">Merged Changelog ({len(merged_prs)})</a>
        <button type="button" id="theme-toggle" class="btn">☾ Dark Mode</button>
      </div>
    </div>
  </header>

  <main class="container">
    <div class="grid-4" style="margin-bottom:1.1rem">
      <div class="card" style="margin:0"><div class="metric-label">Active Open PRs</div><div class="metric-val mono">{len(open_prs)}</div></div>
      <div class="card" style="margin:0"><div class="metric-label">High / Critical Open</div><div class="metric-val mono">{high_open}</div></div>
      <div class="card" style="margin:0"><div class="metric-label">Archived Merged PRs</div><div class="metric-val mono">{len(merged_prs)}</div></div>
      <div class="card" style="margin:0"><div class="metric-label">Last Published</div><div class="metric-val mono" style="font-size:0.95rem">{escape_html(updated_at[:16].replace("T", " "))}</div></div>
    </div>

    <h1 class="section-heading">Active Open Pull Requests</h1>
    <div class="toolbar">
      <input type="search" id="hub-search" class="search-input" placeholder="Search open PRs by number, title, author, or area..." aria-label="Search open pull requests">
      <button type="button" class="chip tier-chip active" data-tier="all">All Tiers</button>
      <button type="button" class="chip tier-chip" data-tier="low">Low</button>
      <button type="button" class="chip tier-chip" data-tier="medium">Medium</button>
      <button type="button" class="chip tier-chip" data-tier="high">High</button>
      <button type="button" class="chip tier-chip" data-tier="critical">Critical</button>
    </div>

    <div class="card">
      <div class="table-wrap">
        <table>
          <thead><tr><th>PR</th><th>Title &amp; Summary</th><th>Change Risk</th><th>Narrative</th><th>Critic</th><th>Updated (UTC)</th></tr></thead>
          <tbody id="filterable-tbody">
            {open_rows or '<tr><td colspan="6" class="muted">No active open PR dossiers right now.</td></tr>'}
          </tbody>
        </table>
      </div>
      <div id="empty-state" class="muted small hidden" style="padding:0.75rem 0 0">No open PRs match the current filter.</div>
    </div>

    <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:0.5rem">
      <h2 class="section-heading">Recently Merged PR Dossiers</h2>
      <a class="btn" href="changelog/index.html">Browse Full Changelog ({len(merged_prs)}) →</a>
    </div>
    <div class="card">
      <div class="table-wrap">
        <table>
          <thead><tr><th>PR</th><th>Title &amp; Summary</th><th>Final Risk</th><th>Narrative</th><th>Critic</th><th>Merged (UTC)</th></tr></thead>
          <tbody>
            {merged_rows or '<tr><td colspan="6" class="muted">No merged PR dossiers archived yet.</td></tr>'}
          </tbody>
        </table>
      </div>
    </div>

    <footer>
      <span>Shed AI Software Factory · Hosted on orphan <code>gh-pages</code> branch (<code>main</code> stays 100% clean)</span>
      <span class="mono">Updated {escape_html(updated_at)}</span>
    </footer>
  </main>
  <script>{script}</script>
</body>
</html>
"""


def render_changelog_index_html(manifest: dict[str, Any]) -> str:
    """Render the searchable Merged PR Changelog (/changelog/index.html)."""
    repo = str(manifest.get("repo") or "steve-hawkins/shed")
    open_prs = list(manifest.get("open_prs") or [])
    merged_prs = list(manifest.get("merged_prs") or [])
    updated_at = str(manifest.get("updated_at") or "")

    all_areas = sorted({str(a) for p in merged_prs for a in (p.get("impacted_areas") or []) if str(a).strip()})
    area_options = '<option value="all">All Architecture Areas</option>' + "".join(
        f'<option value="{escape_attr(a.lower())}">{escape_html(a)}</option>' for a in all_areas
    )

    rows_html = "".join(
        _render_pr_row(
            p,
            href=f"pr-{int(p['pr_number'])}/index.html",
            date_label=str(p.get("merged_at", "")),
        )
        for p in merged_prs
    )

    script = _hub_client_script()
    csp_meta = build_csp_meta_tag(inline_script_hash=compute_script_csp_hash(script), allow_mermaid_cdn=False)

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  {csp_meta}
  <title>Shed Merged PR Changelog — {escape_html(repo)}</title>
  <style>{render_shared_css()}</style>
</head>
<body>
  <header class="topbar">
    <div class="topbar-inner">
      <div class="brand">
        <span class="brand-dot" aria-hidden="true"></span>
        <span>Shed Merged PR Changelog</span>
        <span class="badge badge-subtle mono">{escape_html(repo)}</span>
      </div>
      <div class="nav-actions">
        <a class="btn" href="../index.html">← Open PRs ({len(open_prs)})</a>
        <a class="btn btn-primary" href="index.html">Merged Changelog ({len(merged_prs)})</a>
        <button type="button" id="theme-toggle" class="btn">☾ Dark Mode</button>
      </div>
    </div>
  </header>

  <main class="container">
    <h1 class="section-heading">Merged Pull Request Archive ({len(merged_prs)})</h1>
    <div class="toolbar">
      <input type="search" id="hub-search" class="search-input" placeholder="Search merged PRs by number, title, headline, author, or area..." aria-label="Search merged pull requests">
      <select id="area-filter" class="btn" aria-label="Filter by architecture area">{area_options}</select>
      <button type="button" class="chip tier-chip active" data-tier="all">All Tiers</button>
      <button type="button" class="chip tier-chip" data-tier="low">Low</button>
      <button type="button" class="chip tier-chip" data-tier="medium">Medium</button>
      <button type="button" class="chip tier-chip" data-tier="high">High</button>
      <button type="button" class="chip tier-chip" data-tier="critical">Critical</button>
    </div>

    <div class="card">
      <div class="table-wrap">
        <table>
          <thead><tr><th>PR</th><th>Title &amp; Summary</th><th>Final Risk</th><th>Narrative</th><th>Critic</th><th>Merged (UTC)</th></tr></thead>
          <tbody id="filterable-tbody">
            {rows_html or '<tr><td colspan="6" class="muted">No merged PR dossiers archived yet.</td></tr>'}
          </tbody>
        </table>
      </div>
      <div id="empty-state" class="muted small hidden" style="padding:0.75rem 0 0">No merged PRs match the current filter.</div>
    </div>

    <footer>
      <span>Shed AI Software Factory · Permanent Merged PR Dossier Archive</span>
      <span class="mono">Updated {escape_html(updated_at)}</span>
    </footer>
  </main>
  <script>{script}</script>
</body>
</html>
"""


def _write_site_indexes(site_dir: Path, manifest: dict[str, Any]) -> None:
    site_dir.mkdir(parents=True, exist_ok=True)
    changelog_dir = site_dir / "changelog"
    changelog_dir.mkdir(parents=True, exist_ok=True)

    manifest["updated_at"] = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    (site_dir / ".nojekyll").write_text("", encoding="utf-8")
    (site_dir / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    (site_dir / "index.html").write_text(render_hub_index_html(manifest), encoding="utf-8")
    (changelog_dir / "index.html").write_text(render_changelog_index_html(manifest), encoding="utf-8")


def publish_open_pr(
    site_dir: Path,
    pr_number: int,
    dossier_html: Path,
    entry: dict[str, Any],
    *,
    repo: str = "steve-hawkins/shed",
) -> dict[str, Any]:
    """Publish or update an ephemeral open PR preview under pr-<n>/index.html."""
    num = _validate_pr_number(pr_number)
    if not dossier_html.is_file():
        raise DossierError(f"Dossier HTML file not found: {dossier_html}")

    manifest = load_manifest(site_dir, repo=repo)
    pr_dir = site_dir / f"pr-{num}"
    pr_dir.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(dossier_html, pr_dir / "index.html")

    normalized = _normalize_entry(entry, num, is_merged=False)
    open_list = [p for p in manifest.get("open_prs", []) if int(p.get("pr_number", 0)) != num]
    open_list.append(normalized)
    open_list.sort(key=lambda p: (str(p.get("updated_at", "")), int(p.get("pr_number", 0))), reverse=True)
    manifest["open_prs"] = open_list

    _write_site_indexes(site_dir, manifest)
    return manifest


def archive_merged_pr(
    site_dir: Path,
    pr_number: int,
    entry: dict[str, Any],
    *,
    dossier_html: Path | None = None,
    repo: str = "steve-hawkins/shed",
) -> dict[str, Any]:
    """Archive a merged PR into changelog/pr-<n>/index.html and remove ephemeral pr-<n>/."""
    num = _validate_pr_number(pr_number)
    manifest = load_manifest(site_dir, repo=repo)

    open_dir = site_dir / f"pr-{num}"
    archive_dir = site_dir / "changelog" / f"pr-{num}"
    archive_dir.mkdir(parents=True, exist_ok=True)

    if dossier_html is not None and dossier_html.is_file():
        shutil.copyfile(dossier_html, archive_dir / "index.html")
    elif (open_dir / "index.html").is_file():
        shutil.copyfile(open_dir / "index.html", archive_dir / "index.html")
    else:
        raise DossierError(
            f"Cannot archive PR #{num}: neither --dossier-html nor existing pr-{num}/index.html exists."
        )

    if open_dir.exists():
        shutil.rmtree(open_dir)

    # Preserve metadata from existing open_prs entry when not provided in archive entry
    existing_open = next((p for p in manifest.get("open_prs", []) if int(p.get("pr_number", 0)) == num), {})
    merged_entry_src = {**existing_open, **entry}
    normalized = _normalize_entry(merged_entry_src, num, is_merged=True)

    manifest["open_prs"] = [p for p in manifest.get("open_prs", []) if int(p.get("pr_number", 0)) != num]
    merged_list = [p for p in manifest.get("merged_prs", []) if int(p.get("pr_number", 0)) != num]
    merged_list.append(normalized)
    merged_list.sort(key=lambda p: (str(p.get("merged_at", "")), int(p.get("pr_number", 0))), reverse=True)
    manifest["merged_prs"] = merged_list

    _write_site_indexes(site_dir, manifest)
    return manifest


def cleanup_closed_pr(
    site_dir: Path,
    pr_number: int,
    *,
    repo: str = "steve-hawkins/shed",
) -> dict[str, Any]:
    """Delete an unmerged closed PR preview directory and remove it from open_prs."""
    num = _validate_pr_number(pr_number)
    manifest = load_manifest(site_dir, repo=repo)

    open_dir = site_dir / f"pr-{num}"
    if open_dir.exists():
        shutil.rmtree(open_dir)

    manifest["open_prs"] = [p for p in manifest.get("open_prs", []) if int(p.get("pr_number", 0)) != num]
    _write_site_indexes(site_dir, manifest)
    return manifest
