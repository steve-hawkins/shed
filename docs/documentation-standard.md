# Shed Documentation & Visual Standard

**Scope:** Shared engineering documentation conventions and visual design tokens for `steve-hawkins/shed` repository documentation and generated interactive PR dossiers.  
**Audience:** Human engineers, the `documenter` agent ([`.agents/agents/documenter.md`](../.agents/agents/documenter.md)), and deterministic HTML/SVG renderers ([`.github/pr-dossier/`](../.github/pr-dossier/)).  
**Related Governance:** [`AGENTS.md`](../AGENTS.md), [`.github/change-risk/risk-policy.json`](../.github/change-risk/risk-policy.json)

---

## 1. Visual Design System

All generated HTML interfaces (PR Dossiers, the GitHub Pages PR Review Hub, and the Merged PR Changelog) must share one cohesive engineering aesthetic: crisp slate neutral surfaces paired with an emerald/carbon-green primary accent reflecting Shed's cost and carbon optimization mission.

### 1.1 Color Tokens (Light & Dark Themes)

Default rendering respects `prefers-color-scheme` and supports an explicit client-side Light/Dark theme toggle via `data-theme="light" | "dark"` on `<html>`.

| Token | Light Mode | Dark Mode | Usage |
| --- | --- | --- | --- |
| `--bg-canvas` | `#f8fafc` | `#0b1120` | Page canvas background |
| `--bg-surface` | `#ffffff` | `#111827` | Primary cards, panels, tables |
| `--bg-subtle` | `#f1f5f9` | `#1e293b` | Secondary bands, badges, code blocks, hover rows |
| `--border-default` | `#e2e8f0` | `#334155` | Card borders, table dividers, SVG axes |
| `--border-strong` | `#cbd5e1` | `#475569` | Input borders, interactive controls |
| `--text-primary` | `#0f172a` | `#f8fafc` | Headings, primary copy, table values |
| `--text-secondary` | `#475569` | `#94a3b8` | Labels, metadata, timestamps, captions |
| `--text-muted` | `#64748b` | `#64748b` | Tertiary hints, footer notes |
| `--accent-primary` | `#059669` | `#10b981` | Brand accent, active tabs, reviewed progress, focus highlights |
| `--accent-primary-soft` | `#ecfdf5` | `#064e3b` | Soft emerald tint for positive states & active pills |
| `--accent-link` | `#047857` | `#34d399` | Interactive links and GitHub diff deep links |

### 1.2 Semantic Risk Tier & Status Palette

Risk tiers align directly with [`.github/change-risk/risk-policy.json`](../.github/change-risk/risk-policy.json):

| Tier / Status | Foreground (Light) | Background (Light) | Foreground (Dark) | Background (Dark) | Accent Hex |
| --- | --- | --- | --- | --- | --- |
| **Low (`0–24`) / PASS** | `#065f46` | `#d1fae5` | `#6ee7b7` | `#064e3b` | `#10b981` |
| **Medium (`25–49`) / Stale / Warning** | `#92400e` | `#fef3c7` | `#fcd34d` | `#451a03` | `#f59e0b` |
| **High (`50–74`)** | `#9a3412` | `#ffedd5` | `#fdba74` | `#431407` | `#f97316` |
| **Critical (`75–100`) / FAIL** | `#991b1b` | `#fee2e2` | `#fca5a5` | `#450a0a` | `#ef4444` |
| **Neutral / Pending / Info** | `#1e40af` | `#dbeafe` | `#93c5fd` | `#172554` | `#3b82f6` |

### 1.3 Typography, Spacing & Accessibility

- **UI Sans-Serif Stack:** `system-ui, -apple-system, "Segoe UI", Roboto, Helvetica, Arial, sans-serif`
- **Monospace Stack:** `ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, "Liberation Mono", monospace` — use for file paths, git SHAs, rule IDs, project names, and tabular numeric metrics (`font-variant-numeric: tabular-nums`).
- **Contrast:** Maintain WCAG 2.1 AA contrast (`>= 4.5:1` for body text, `>= 3:1` for large headings, badges, and SVG data strokes) in both light and dark modes.
- **Responsive Breakpoints:**
  - Desktop (`>= 1024px`): two-column analytical grids for dashboards and charts; sticky top progress header.
  - Tablet (`768px–1023px`): fluid 2-column summary cards, single-column walkthrough cards.
  - Mobile (`< 768px`): single-column stack with horizontal scroll wrappers for wide tables.
- **Print Styles (`@media print`):** Force light palette, hide interactive filter/theme controls, expand `<details>` panels where practical, and avoid page breaks inside cards or SVG figures.

---

## 2. Repository Documentation Conventions

These rules govern all human- and agent-authored Markdown files in `steve-hawkins/shed` (including future `repo-docs` skill outputs).

### 2.1 File & Folder Naming

Follow `AGENTS.md` §4 Rule 10 strictly:

- Use lowercase `kebab-case` (`-` separators, no uppercase letters, no underscores `_`) for all documentation directories and files (e.g., `docs/documentation-standard.md`, `docs/adr/0001-carbon-intensity-units.md`).
- Permitted filename exceptions are restricted to `README.md`, `SECURITY.md`, `AGENTS.md`, `CODEOWNERS`, `Dockerfile`, and `SKILL.md`.

### 2.2 Document Archetypes & Required Sections

| Archetype | Location Pattern | Required Sections |
| --- | --- | --- |
| **Component / Root README** | `README.md`, `src/<layer>/README.md` | Purpose & Scope, Architecture / Boundaries, Quick Start / Usage, Configuration & Environment Variables, Verification / Tests |
| **Architecture Decision Record (ADR)** | `docs/adr/NNNN-<slug>.md` | Status (`Proposed \| Accepted \| Superseded`), Context, Decision, Consequences (Positive / Trade-offs), Verification & References |
| **Operational Runbook** | `docs/runbooks/<slug>.md` | Trigger / Symptoms, Blast Radius & Preconditions, Diagnostic Steps, Mitigation / Recovery Procedure, Post-Incident Verification |
| **Architecture / Design Doc** | `docs/architecture/<slug>.md` | Objective, System Context & Boundaries, Component / Data Flow Diagram, Invariants & Failure Modes, Operational / FinOps Impact |

### 2.3 Writing Principles

1. **Concise & Scannable:** Lead with the conclusion or architectural intent. Use short paragraphs, bullet lists, and structured tables instead of walls of prose.
2. **Evidence-Backed:** Ground claims in concrete file paths, rule IDs, test names, or measurable outputs. Never speculate about unverified behavior.
3. **Link to Source of Truth:** Link directly to `AGENTS.md`, `.github/change-risk/risk-policy.json`, workflows, or source files rather than copy-pasting thresholds or configuration blocks that will drift.
4. **Secret Hygiene:** Never include real credentials, tokens, connection strings with passwords, or `.env` snippets (`AGENTS.md` §3). Use clearly labeled placeholder values when illustrating runtime environment variables.

---

## 3. Diagram Conventions

### 3.1 Deterministic Visuals (Native Inline SVG)

For reproducible telemetry and architecture charts rendered in CI (Risk Gauge, 6-Pillar Well-Architected Radar, Clean Architecture Layer Map, `.csproj` Blast-Radius Graph):

- Emit **native inline `<svg>`** with explicit `viewBox`, `role="img"`, and descriptive `aria-label` + `<title>` elements.
- Style strokes and fills via CSS custom properties so diagrams automatically adapt to light mode, dark mode, and print mode with zero external network dependencies.

### 3.2 Agent-Authored Diagrams (Mermaid)

For PR walkthrough diagrams and repository Markdown docs:

- Prefer supported Mermaid types: `flowchart TD` / `flowchart LR`, `sequenceDiagram`, and `stateDiagram-v2`.
- Quote node labels containing special characters such as parentheses, brackets, colons, or slashes (e.g., `api["Shed.Api (Minimal API)"]`).
- Never embed raw HTML tags (`<script>`, `<img>`, `<a href>`, `<br/>`) inside Mermaid definitions; use `\n` for line breaks.
- Keep diagrams focused (`<= 15` nodes per diagram) and always pair each diagram with a short caption explaining what changed.
- In generated HTML, render Mermaid progressively with a pinned SRI-verified CDN script and preserve the raw diagram source in a styled `<pre>` fallback so dossiers remain readable offline.

---

## 4. PR Dossier Narrative Principles

When authoring narrative JSON conforming to [`.github/pr-dossier/narrative-schema.json`](../.github/pr-dossier/narrative-schema.json):

1. **Logical Review Order, Not Alphabetical Order:** Organize `walkthrough_groups` in architectural comprehension order:
   1. `domain` (entities, value objects, math invariants)
   2. `application` (handlers, commands/queries, ports)
   3. `infrastructure` (EF Core persistence, broker adapters, external collectors)
   4. `edge` / `worker` / `platform` (API/Web endpoints, background workers, Aspire host & service defaults)
   5. `tests` (architecture, unit, integration, web tests)
   6. `control-plane` / `observability` / `supply-chain` / `docs` (factory governance, CI workflows, documentation)
2. **Scrutiny Callouts:** Every walkthrough group must include concrete *"What to Scrutinize"* bullets pointing reviewers to invariants, concurrency, security boundaries, edge cases, or error paths.
3. **Complete Accounting:** Aim to cover every substantive changed file in a walkthrough group. Any changed file omitted from the narrative is automatically surfaced by the renderer under *"Other Changed Files"* so nothing can be obscured.
4. **Separation of Duties:** Narrative JSON must never assert or override a `critic` `PASS/FAIL` verdict or rewrite deterministic Change Risk scores. Critic reports are ingested independently from standalone Critic output.
5. **No Raw Diff Dumps:** Summarize intent, behavioral changes, and contract impacts in prose; rely on the renderer's GitHub diff deep links (`#diff-<sha256>`) for line-by-line code inspection.
