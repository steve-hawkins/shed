# Implementation Plan: Shed `documenter` Agent & Interactive PR Dossier

**Status:** Draft Plan (Ready for Implementation)  
**Target Repository:** `steve-hawkins/shed`  
**Owner:** `@steve-hawkins`  
**Related Governance:** [`AGENTS.md`](../AGENTS.md), [`.github/change-risk/risk-policy.json`](../.github/change-risk/risk-policy.json), [`.agents/agents/critic.md`](../.agents/agents/critic.md)

---

## 1. Objective & Context

As `steve-hawkins/shed` matures into an autonomous software factory where GitHub issues are implemented by headless Builder agents, pull requests will grow larger and span multiple Clean Architecture layers. Deterministic gates (`gitleaks`, `semgrep`, `path-guard`, `config-validation`, `dotnet test`), Change Risk & 6-pillar Well-Architected scoring, and independent `critic` audits already validate correctness and risk — but human reviewers still need a fast, structured way to comprehend *why* a PR changed, *how* the pieces fit together, and *where* to focus scrutiny.

This plan establishes:

1. **A shared Shed documentation & visual standard** (`docs/documentation-standard.md`) so all repository docs and generated HTML share one consistent engineering aesthetic, tone, and structure.
2. **A dedicated `documenter` agent** (`.agents/agents/documenter.md`) mirroring the `critic` pattern, built around modular skills — starting with **`pr-dossier`** in v1, and extensible to a **`repo-docs`** skill (READMEs, ADRs, runbooks, architecture docs) next.
3. **A hybrid, zero-dependency interactive PR HTML Dossier pipeline** (`.github/pr-dossier/` + `.github/workflows/pr-dossier.yml`) that publishes:
   - Ephemeral interactive PR previews at `/pr-<number>/` on an orphan `gh-pages` branch (deleted on unmerged close).
   - A persistent **PR Review Hub** at `/` listing active open PRs alongside a searchable **Merged PR Changelog** (`/changelog/`) retaining all merged PR dossiers — keeping `main` git history 100% clean.
   - A downloadable self-contained HTML artifact (`pr-dossier-html`) and a compact sticky PR comment on every PR.

---

## 2. Target Architecture

```mermaid
flowchart LR
    subgraph Inputs["Trusted Inputs (No Raw Diff Dumps)"]
        CR["score-change-risk.py\n(Change Risk JSON + .csproj graph)"]
        GD["Git Diff Metadata\n(file paths, status, +/- stats)"]
        CI["GitHub Check Runs\n(gitleaks, semgrep, path-guard, tests)"]
        DN["Documenter Narrative JSON\n(PR comment marker or --narrative)"]
        CRIT["Critic Audit Report\n(standalone PR comment or --critic-report)"]
    end

    subgraph Engine["Deterministic Renderer (.github/pr-dossier/)"]
        VAL["Schema Validator &\nSecret/XSS Guard"]
        SVG["Native Inline SVG Generator\n(Layer Map, Blast Radius, WAF Radar)"]
        HTML["Self-Contained HTML Renderer\n(+ Pinned SRI Mermaid Progressive Render)"]
        HUB["Hub & Changelog Indexer\n(Open PRs + Merged Archive)"]
    end

    subgraph Delivery["Outputs (main stays 100% clean)"]
        ART["Actions Artifact\n(pr-dossier-html)"]
        GHP["Orphan gh-pages Branch\n(/, /pr-<n>/, /changelog/pr-<n>/)"]
        CMT["Compact Sticky PR Comment\n(Live Preview Link + Summary)"]
    end

    CR --> VAL
    GD --> VAL
    CI --> VAL
    DN --> VAL
    CRIT --> VAL
    VAL --> SVG --> HTML
    HTML --> ART
    HTML --> GHP
    HUB --> GHP
    GHP --> CMT
```

### Key Architectural Invariants

- **Strict Separation of Duties:** `critic` publishes its own standalone PR comment (`<!-- shed-critic-report -->` or `--critic-report` locally). The deterministic renderer parses it directly — `documenter` can never rewrite or soften a Critic verdict.
- **Privacy Invariant:** Aligned with `.github/change-risk/score-change-risk.py`, the PR HTML never embeds raw diff dumps or secret values — only structured metadata, architectural walkthroughs, diagrams, and clickable deep links to GitHub's native PR diff view (`#diff-<sha256-of-posix-path>`).
- **Zero External Python Dependencies:** All renderer, parser, schema validation, SVG, and hub scripts use Python 3.11+ standard library only.
- **Progressive Offline-Safe HTML:** Deterministic visuals (Clean Architecture layer map, `.csproj` blast-radius graph, 6-pillar WAF radar/bars) render as native inline SVG. Optional agent-authored Mermaid diagrams render progressively via a pinned SRI-verified CDN script with a clean readable `<pre>` fallback when offline.
- **Graceful Fallback & Staleness Detection:** Every PR renders cleanly in deterministic-only mode even before `documenter` runs. If new commits are pushed after the narrative's recorded `head_sha`, the renderer displays up-to-date deterministic metrics alongside a prominent *"Stale walkthrough"* warning banner.
- **Zero Untrusted Code Execution in CI:** On `issue_comment` events, `.github/workflows/pr-dossier.yml` always checks out trusted `main` workflow/renderer scripts, authorizes comment authors strictly (`OWNER`, `MEMBER`, `COLLABORATOR`, or trusted automation bot), and never executes code from the PR head branch.

---

## 3. Repository File Inventory

All new paths follow `AGENTS.md` §4 Rule 10 (lowercase `kebab-case`, with documented exceptions for `SKILL.md` and imported Python packages).

### New Files

| Path | Control Plane? | Purpose |
| --- | --- | --- |
| `docs/documentation-standard.md` | No | Shared Shed visual design tokens (slate neutrals + emerald/carbon-green accent, risk tier palette, typography, dark/light tokens) and foundational repo documentation standards (naming, ADRs, runbooks, architecture docs, Mermaid conventions, evidence-backed tone). |
| `.github/pr-dossier/narrative-schema.json` | Yes (`.github/`) | Machine-readable schema defining the `documenter` narrative JSON contract (summary, issue traceability, logical walkthrough groups, Mermaid diagrams, head SHA provenance). |
| `.github/pr-dossier/render-pr-dossier.py` | Yes (`.github/`) | CLI entrypoint producing a single self-contained PR dossier HTML file from Change Risk JSON, git diff metadata, CI checks JSON, optional narrative JSON, and optional Critic report. |
| `.github/pr-dossier/update-pages-hub.py` | Yes (`.github/`) | CLI entrypoint managing the `gh-pages` site tree: publishes `/pr-<n>/`, removes unmerged closed PRs, archives merged PRs to `/changelog/pr-<n>/`, updates `manifest.json`, and renders root `/index.html` and `/changelog/index.html`. |
| `.github/pr-dossier/pr_dossier/__init__.py` | Yes (`.github/`) | Python package exports. |
| `.github/pr-dossier/pr_dossier/models.py` | Yes (`.github/`) | Dataclasses, marker constants (`<!-- shed-pr-dossier-narrative -->`, `<!-- shed-critic-report -->`, `<!-- shed-pr-dossier-comment -->`), HTML escaping, CSP header, GitHub diff anchor hashing, and secret-pattern redaction guard. |
| `.github/pr-dossier/pr_dossier/narrative.py` | Yes (`.github/`) | Extracts and validates narrative JSON from either a local file (`--narrative`) or PR comment body marker block; checks `head_sha` staleness and rejects oversized/malformed/secret-bearing payloads. |
| `.github/pr-dossier/pr_dossier/critic_parser.py` | Yes (`.github/`) | Parses the structured Markdown format defined in `.agents/skills/critic-review/SKILL.md` (`PASS/FAIL` verdict, blocking findings, non-blocking observations, qualitative risk delta) from standalone Critic comments or local files. |
| `.github/pr-dossier/pr_dossier/svg_charts.py` | Yes (`.github/`) | Native inline SVG generators for: (1) overall Change Risk gauge, (2) 6-pillar Well-Architected radar & bars, (3) Clean Architecture layer impact map, and (4) `.csproj` dependency blast-radius graph. |
| `.github/pr-dossier/pr_dossier/html_renderer.py` | Yes (`.github/`) | Renders the single self-contained interactive HTML dossier with Shed CSS design tokens, OS-aware dark/light toggle, stateful `localStorage` review workbench (per PR + SHA), search/filter controls, and pinned SRI Mermaid progressive script. |
| `.github/pr-dossier/pr_dossier/hub_renderer.py` | Yes (`.github/`) | Renders the GitHub Pages root **Shed PR Review Hub** (`/index.html`) and searchable **Merged PR Changelog** (`/changelog/index.html`) from `manifest.json`. |
| `.github/pr-dossier/tests/test_narrative.py` | Yes (`.github/`) | Unit tests for narrative extraction, schema validation, staleness detection, and secret/XSS sanitization. |
| `.github/pr-dossier/tests/test_critic_parser.py` | Yes (`.github/`) | Unit tests for Critic Markdown parsing (`PASS`, `FAIL`, missing sections, malformed input). |
| `.github/pr-dossier/tests/test_html_renderer.py` | Yes (`.github/`) | Unit tests for deterministic-only rendering, enriched rendering, stale banner, inline SVGs, GitHub diff deep links, CSP meta tag, and XSS escaping. |
| `.github/pr-dossier/tests/test_hub_renderer.py` | Yes (`.github/`) | Unit tests for `gh-pages` manifest updates (open, sync, close-unmerged delete, merge-archive, changelog rendering). |
| `.github/workflows/pr-dossier.yml` | Yes (`.github/`) | Automated GitHub Actions workflow publishing PR dossiers, updating the orphan `gh-pages` branch, uploading `pr-dossier-html` artifacts, and upserting the compact sticky PR comment. |
| `.agents/agents/documenter.md` | Yes (`.agents/`) | Dedicated `documenter` custom agent (`model: pro`, `mainAgent: true`, `subagent: true`, `commandExecutionPolicy: sandbox`, tools: `read_file`, `write_file`, `edit_file`, `run_command`, `send_message`, strictly barred from `src/`, `tests/`, and control plane). |
| `.agents/skills/pr-dossier/SKILL.md` | Yes (`.agents/`) | Focused v1 skill guiding the agent to inspect diff + Change Risk + linked issue, author schema-validated narrative JSON, render local preview HTML into `/tmp/shed-pr-dossier/`, and optionally post the marker comment via `gh`. |

### Existing Files to Update

| Path | Control Plane? | Change Summary |
| --- | --- | --- |
| `.github/workflows/security-checks.yml` | Yes | Add `.github/pr-dossier` to `python3 -m compileall` and `python3 -m unittest discover -s .github/pr-dossier/tests -v` inside `config-validation` (JSON validation already scans `.github`). |
| `.github/change-risk/risk-policy.json` | Yes | Register a `pr-dossier-engine` entry under `verification_gap.factory_script_groups` so substantive renderer changes without tests incur the verification-gap penalty. |
| `.github/change-risk/change_risk/project_graph.py` *(optional small helper)* | Yes | Expose serialized `.csproj` edges (`project_edges`) in `blast_radius` output (or import `build_project_graph` directly from `.github/change-risk`) so `.github/pr-dossier` renders the exact `.csproj` dependency graph with zero duplicated XML parsing. |
| `infra/factory-observability/run-agent.sh` | Yes | Add `documenter` to `--stage` usage documentation (`builder|critic|planner|documenter`). |
| `AGENTS.md` | Yes | Document the `documenter` agent and `/pr-dossier` skill in the Pre-PR Verification Protocol (§6) and confirm control-plane protection covers `.github/pr-dossier/`. |
| `README.md` | No | Document the `documenter` agent, `/pr-dossier` skill, and GitHub Pages PR Review Hub / Changelog setup steps. |

---

## 4. Phased Step-by-Step Implementation Plan

> **Control-Plane Note:** Because `.github/`, `.agents/`, `infra/factory-observability/`, and `AGENTS.md` are protected control-plane paths, implementation PRs modifying these paths must be authored and merged by `@steve-hawkins` (authorized human repository owner).

### Phase 1 — Shared Documentation & Visual Standard

1. **Create `docs/documentation-standard.md`** defining:
   - **Shed Visual Design System:**
     - Color tokens for light and dark themes (slate neutral surfaces, emerald/carbon-green primary accent, semantic risk tier colors: Low = emerald, Medium = amber, High = orange, Critical = red).
     - Typography stack (system sans-serif UI + monospace for paths, SHAs, rule IDs, and metrics).
     - Accessible contrast targets (WCAG AA) and responsive breakpoints.
   - **Foundational Repository Documentation Conventions (for future `repo-docs` skill):**
     - Lowercase `kebab-case` naming rules (aligned with `AGENTS.md` §4 Rule 10).
     - Standard document archetypes and required sections: `README.md`, ADRs (`docs/adr/0001-<slug>.md`), Runbooks (`docs/runbooks/<slug>.md`), Architecture Docs (`docs/architecture/<slug>.md`).
     - Diagram conventions (prefer Mermaid `flowchart`, `sequenceDiagram`, `stateDiagram-v2`; quote special characters; avoid raw HTML in Mermaid labels).
     - Writing principles: concise, scannable, evidence-backed, and *"link to source of truth rather than duplicating config values"*.
   - **PR Dossier Narrative Principles:**
     - Group changes into a logical review narrative (domain → application → infrastructure → edge/worker → tests), not alphabetical file order.
     - Always call out *"what to scrutinize"* and verification evidence for each group.

### Phase 2 — Narrative Contract & Data Parsers (`.github/pr-dossier/`)

2. **Define `.github/pr-dossier/narrative-schema.json`** (schema version `1.0`):
   - Top-level fields:
     - `schema_version`: `"1.0"`
     - `head_sha`: full 40-char or short git commit SHA the narrative was written for
     - `generated_at`: ISO-8601 UTC timestamp
     - `author_agent`: e.g. `"documenter"` (and optional `model` / `issue_number`)
     - `executive_summary`: `{ headline, problem, approach, breaking_changes[], follow_ups[] }`
     - `issue_traceability`: `{ issue_number, issue_title, issue_url, acceptance_criteria: [{ criterion, status, evidence_files[], notes }] }`
     - `walkthrough_groups`: ordered list of `{ id, title, layer, risk_focus, summary, scrutinize[], files: [{ path, role, anchor_hint }] }`
     - `diagrams`: optional list of `{ title, caption, mermaid }` (capped count and length; sanitized on render)
     - `reviewer_notes`: optional concise list of high-signal callouts (e.g., migrations, feature flags, rollback plan)
   - Explicitly **exclude** any Critic verdict fields from this schema (enforcing separation of duties).

3. **Implement `.github/pr-dossier/pr_dossier/models.py`**:
   - Marker constants:
     - Narrative comment marker: `<!-- shed-pr-dossier-narrative:v1 -->` (wrapping a fenced ```` ```json ```` block inside a `<details>` tag so the PR thread stays readable).
     - Critic comment marker: `<!-- shed-critic-report -->` (plus fallback detection for `## Critic Verdict:` authored by trusted actors).
     - Sticky PR dossier link comment marker: `<!-- shed-pr-dossier-comment -->`.
   - Helper `github_diff_anchor(posix_path)` computing `#diff-<sha256(posix_path)>` to deep-link directly to any file in GitHub's `pull/<n>/files` view.
   - Strict HTML/attribute escaping and secret-pattern scanner (blocks AWS keys, GitHub tokens, private key headers, `Password=`/`Pwd=`, `Bearer ` tokens from ever rendering into HTML).
   - Content Security Policy `<meta>` tag permitting only `'self'` inline styles/scripts required for the single-file workbench and the pinned Mermaid CDN origin (with SRI hash).

4. **Implement `.github/pr-dossier/pr_dossier/narrative.py`**:
   - Parse narrative JSON from a local file or extract from a PR comment body marker.
   - Validate types, required keys, length bounds, and unknown/disallowed secret patterns.
   - Compare `narrative.head_sha` against the PR's current `head_sha` and compute staleness metadata (`is_stale`, `narrative_sha`, `current_sha`).
   - Reconcile walkthrough file references against the actual git diff file list (flag any changed files not covered in a walkthrough group under an automatic *"Other Changed Files"* section so nothing can be hidden from the reviewer).

5. **Implement `.github/pr-dossier/pr_dossier/critic_parser.py`**:
   - Deterministically parse the exact Markdown template in `.agents/skills/critic-review/SKILL.md`:
     - Verdict (`PASS` / `FAIL` / `PENDING`)
     - Summary counts (scope assessed, blocking count, non-blocking count)
     - Critic Qualitative Risk Delta
     - Blocking Findings list
     - Non-Blocking Observations list
   - Support parsing from either `--critic-report <path>` locally or a trusted GitHub PR comment in CI.

### Phase 3 — Native SVG Visualizations & Self-Contained HTML Renderer

6. **Implement `.github/pr-dossier/pr_dossier/svg_charts.py`**:
   - **Risk Score Semi-Circular Gauge SVG:** Displays `overall_score/100`, `risk_tier`, raw score vs. applied escalation floor.
   - **6-Pillar Well-Architected Radar & Bar SVG:** Plots Reliability, Security, Performance Efficiency, Operational Excellence, Cost Optimisation, and Sustainability (`0–100`), highlighting elevated pillars (`>= 25`) and `Domain Logic` vs. `Operational Footprint` scopes.
   - **Clean Architecture Layer Map SVG:** Visualizes Shed's layered architecture (`src/domain` → `src/application` → `src/infrastructure` / `src/api` / `src/worker` / `src/web` / `src/app-host` / `src/service-defaults`, plus `tests/`, `docs/`, and Control Plane) with active highlight badges and file counts per impacted layer.
   - **`.csproj` Dependency Blast-Radius Graph SVG:** Renders directly changed `src/` projects, transitive dependents, and impacted `tests/` verification projects as a clean layered directed graph (with graceful fallback to impact-area nodes before `.csproj` files exist or when non-.NET factory files change).

7. **Implement `.github/pr-dossier/pr_dossier/html_renderer.py`**:
   - Render a **single self-contained HTML5 document** implementing all 6 agreed sections:
     1. **Header & Executive Summary + Issue Traceability:** PR title/number/branch/SHA, risk badge, deterministic-only or stale-walkthrough banner (when applicable), headline/problem/approach, acceptance criteria table mapped to files/tests, provenance metadata.
     2. **Guided Review Walkthrough:** Ordered logical cards grouped by concern/layer, *"What to Scrutinize"* callouts, per-group and per-file *"Mark as Reviewed"* checkboxes, and one-click GitHub PR diff deep links.
     3. **Interactive Change Risk & 6-Pillar WAF Dashboard:** Inline SVG gauge & radar, escalation floor callouts, verification gap penalty breakdown, expandable pillar evidence accordions with rule IDs, scores, and `Domain Logic` / `Operational Footprint` badges.
     4. **Architecture & Blast Radius Diagrams:** Inline SVG Clean Architecture map + `.csproj` blast-radius graph + optional agent-authored Mermaid diagrams (rendered progressively via pinned SRI Mermaid JS with clean `<pre>` fallback offline).
     5. **Verification & Critic Audit Panel:** Live CI check-run status matrix (`path-guard`, `gitleaks`, `semgrep`, `config-validation`, `build-and-test`, `change-risk`) + standalone Critic `PASS/FAIL` panel (verdict, qualitative risk delta, blocking findings, non-blocking observations).
     6. **Stateful Reviewer Workbench Controls:** Sticky top progress bar (`X / Y files reviewed`, `A / B walkthrough steps reviewed`), persisted in `localStorage` keyed by `shed:pr-dossier:<repo>:<pr>:<head_sha>`, file search input, filter chips (All / Unreviewed / High-Signal / Layer), OS-aware dark/light theme toggle, and clean `@media print` styling.
   - Handle large PRs (100+ files) gracefully with collapsible sections and fast client-side filtering.

8. **Implement `.github/pr-dossier/render-pr-dossier.py` CLI**:
   - Arguments:
     - `--change-risk-json <path>` *(optional; if omitted, invokes `.github/change-risk/score-change-risk.py` in-process/subprocess)*
     - `--base <ref> --head <ref>` / `--staged` / `--working-tree` (matching `score-change-risk.py`)
     - `--pr-meta-json <path>` (PR number, title, URL, author, head SHA, base branch, check runs)
     - `--narrative <path>` (optional documenter narrative JSON or Markdown comment file)
     - `--critic-report <path>` (optional standalone critic Markdown file)
     - `--out <path>` (required output HTML path, e.g. `/tmp/shed-pr-dossier/index.html`)
     - `--validate-only` (validates narrative JSON against schema & secret guard without writing HTML — useful for `documenter` self-check)

### Phase 4 — GitHub Pages Hub & Changelog Manager

9. **Implement `.github/pr-dossier/pr_dossier/hub_renderer.py` and `.github/pr-dossier/update-pages-hub.py`**:
   - Maintain a `manifest.json` at the root of the `gh-pages` site tree with two lists:
     - `open_prs`: keyed by PR number (title, URL, author, head SHA, updated timestamp, overall risk score, risk tier, has_narrative, critic_verdict, preview path `pr-<n>/`).
     - `merged_prs`: append-only archive of all merged PRs (merged timestamp, PR number, title, risk score, tier, impacted areas, summary headline, archive path `changelog/pr-<n>/`).
   - Operations supported by `update-pages-hub.py`:
     - `publish-open`: writes `pr-<n>/index.html`, updates `open_prs` entry, regenerates `/index.html` and `/changelog/index.html`.
     - `archive-merged`: copies/writes final dossier into `changelog/pr-<n>/index.html`, removes `pr-<n>/`, moves entry from `open_prs` to `merged_prs`, regenerates `/index.html` and `/changelog/index.html`.
     - `cleanup-closed`: deletes `pr-<n>/`, removes entry from `open_prs`, regenerates `/index.html`.
   - Render `/index.html` (**Shed PR Review Hub**) with tabs/sections for Open PRs + Recent Merged PRs, and `/changelog/index.html` with client-side search and filter by risk tier / architecture layer / date — using the exact same Shed visual tokens and zero external dependencies.

### Phase 5 — `documenter` Agent & `pr-dossier` Skill

10. **Create `.agents/agents/documenter.md`**:
    - Frontmatter matching `agy 1.5.14` constraints:
      ```yaml
      name: documenter
      description: Documentation specialist that produces standardized Shed repository docs and interactive PR review dossiers without modifying application code, tests, or control-plane files.
      model: pro
      mainAgent: true
      subagent: true
      commandExecutionPolicy: sandbox
      inheritMcp: false
      inheritCustomizations: true
      tools:
        - read_file
        - write_file
        - edit_file
        - run_command
        - send_message
      ```
    - Strict Behavioral Contract:
      - Always follow `docs/documentation-standard.md`.
      - **Never** create, edit, or delete files in `src/`, `tests/`, or protected control-plane paths (`AGENTS.md` §2).
      - **Never** alter, suppress, or fabricate Critic verdicts or Change Risk scores.
      - Dispatch to `.agents/skills/pr-dossier/SKILL.md` for PR dossiers (and reserve clean dispatch slot for future `.agents/skills/repo-docs/SKILL.md`).

11. **Create `.agents/skills/pr-dossier/SKILL.md`**:
    - Step-by-step procedure:
      1. Inspect diff (`git status`, `git diff --stat`, changed files, linked issue context if provided).
      2. Run `python3 .github/change-risk/score-change-risk.py --format json --json-out /tmp/shed-pr-dossier/change-risk.json` (read-only).
      3. Synthesize a concise, evidence-backed narrative JSON conforming to `.github/pr-dossier/narrative-schema.json`:
         - Executive summary (problem, approach, breaking changes, follow-ups)
         - Issue traceability (map acceptance criteria to actual files/tests)
         - Ordered logical walkthrough groups covering every substantive changed file, with specific *"what to scrutinize"* points
         - Optional Mermaid diagram(s) when architectural flow/state changes warrant visualization
      4. Write narrative JSON to `/tmp/shed-pr-dossier/narrative.json` (keeping git working tree clean).
      5. Validate & render local HTML preview:
         ```bash
         python3 .github/pr-dossier/render-pr-dossier.py \
           --change-risk-json /tmp/shed-pr-dossier/change-risk.json \
           --narrative /tmp/shed-pr-dossier/narrative.json \
           --out /tmp/shed-pr-dossier/index.html
         ```
      6. Return a concise summary with the local preview path and the formatted marker comment block (`<!-- shed-pr-dossier-narrative:v1 -->`).
      7. Only post/upsert the narrative comment onto the open GitHub PR via `gh` when explicitly requested by the user or invoked in headless factory mode with an open PR number.

### Phase 6 — GitHub Actions Workflow & Governance Integration

12. **Create `.github/workflows/pr-dossier.yml`**:
    - Triggers:
      - `pull_request`: `types: [opened, synchronize, reopened, closed]` targeting `main`
      - `issue_comment`: `types: [created, edited]` (filtered immediately to open PRs where the comment contains `<!-- shed-pr-dossier-narrative:v1 -->` or `<!-- shed-critic-report -->` AND author is trusted: `OWNER`, `MEMBER`, `COLLABORATOR`, or `github-actions[bot]`)
      - `workflow_dispatch`: manual rebuild for a given PR number
    - Permissions: `contents: write` (for orphan `gh-pages` branch), `pull-requests: write` (for compact sticky PR comment), `checks: read`.
    - Concurrency: serialized `group: shed-gh-pages-publish`, `cancel-in-progress: false` (critical so parallel PR updates never race or lose updates on `gh-pages`).
    - Job steps:
      1. Check out trusted `main` branch (`fetch-depth: 0`) — never execute code from PR head.
      2. Fetch PR metadata, head/base SHAs, check-run statuses, and trusted narrative / Critic comments via `gh api`.
      3. Run `.github/change-risk/score-change-risk.py --base <base> --head <head> --json-out ...`.
      4. Run `.github/pr-dossier/render-pr-dossier.py` to generate self-contained `index.html`.
      5. Upload `pr-dossier-html` artifact (14-day retention) on open/sync/comment events.
      6. Checkout/initialize orphan `gh-pages` branch in a separate worktree, run `update-pages-hub.py` (`publish-open`, `archive-merged`, or `cleanup-closed`), commit, and push to `gh-pages` (with retry-on-rebase guard and fail-open notice if Pages isn't configured yet).
      7. Upsert a compact sticky PR comment (`<!-- shed-pr-dossier-comment -->`) showing:
         - Direct link to `https://steve-hawkins.github.io/shed/pr-<number>/`
         - Risk score/tier badge, narrative status (`Enriched` / `Deterministic-only` / `Stale`), Critic status (`PASS` / `FAIL` / `Pending`), and link to the workflow artifact download.

13. **Wire CI Validation, Policy & Documentation**:
    - Update `.github/workflows/security-checks.yml` (`config-validation` job) to compile `.github/pr-dossier` and run `python3 -m unittest discover -s .github/pr-dossier/tests -v`.
    - Update `.github/change-risk/risk-policy.json` to add `pr-dossier-engine` under `verification_gap.factory_script_groups`.
    - Update `infra/factory-observability/run-agent.sh` usage string to include `documenter` in `--stage`.
    - Update `AGENTS.md` and `README.md` with invocation examples (`agy --agent documenter`, `/pr-dossier`, `run-agent.sh --stage documenter`) and one-time GitHub Pages enablement instructions (*Settings → Pages → Deploy from branch `gh-pages` / `(root)`*).

### Phase 7 — Testing & Pre-PR Verification

14. **Write comprehensive unit tests** under `.github/pr-dossier/tests/` covering:
    - Narrative schema validation (valid, missing fields, oversized payload, secret-pattern rejection, XSS payload escaping, stale SHA detection, uncovered diff file auto-grouping).
    - Critic Markdown parser (`PASS`, `FAIL` with multiple blocking findings, qualitative risk delta extraction, missing/unrecognized comment graceful fallback to `Pending`).
    - HTML & SVG renderer (deterministic-only mode, enriched mode, stale banner, `.csproj` graph SVG, non-.NET fallback SVG, CSP meta tag present, zero unescaped `<script>` injection, GitHub diff anchor SHA-256 links).
    - Pages Hub manager (open PR publish, update in place, unmerged close cleanup, merge archive into `/changelog/pr-<n>/`, manifest integrity, root/changelog HTML generation).

15. **Run all Shed Pre-PR Verification Gates (`AGENTS.md` §6)**:
    - `python3 -m compileall -q .github/pr-dossier`
    - `python3 -m unittest discover -s .github/pr-dossier/tests -v`
    - `python3 -m unittest discover -s .github/change-risk/tests -v`
    - `semgrep --config .semgrep.yml --error .`
    - `gitleaks detect --source . --redact`
    - `python3 .github/change-risk/score-change-risk.py --format markdown --expanded`
    - End-to-end local smoke test: run `render-pr-dossier.py` against the current branch diff with a sample narrative JSON and sample Critic report, and inspect the rendered HTML in a browser.
    - Delegate independent read-only audit to the `critic` subagent and resolve all blocking findings before opening/merging the PR.

---

## 5. One-Time GitHub Repository Setup (Post-Merge)

After merging the implementation PR into `main`, enable GitHub Pages once on `steve-hawkins/shed`:

1. Trigger `.github/workflows/pr-dossier.yml` (either automatically via the first PR or via `workflow_dispatch`) so the orphan `gh-pages` branch is initialized.
2. Go to **GitHub → Settings → Pages → Build and deployment**:
   - **Source:** `Deploy from a branch`
   - **Branch:** `gh-pages` / `/ (root)`
3. Verify `https://steve-hawkins.github.io/shed/` renders the **Shed PR Review Hub** and `/pr-<number>/` loads on open PRs.

---

## 6. Future Extension Roadmap (v2 — `repo-docs` Skill)

Once v1 (`pr-dossier`) is running smoothly, standardizing repository documents plugs directly into the exact same `documenter` agent and `docs/documentation-standard.md`:

- Add `.agents/skills/repo-docs/SKILL.md` for creating/auditing standardized `README.md`, ADRs (`docs/adr/`), runbooks (`docs/runbooks/`), and architecture docs (`docs/architecture/`).
- Add a deterministic doc-lint check (verifying `kebab-case` paths, required headers, broken relative links, and stale references) to `security-checks.yml`.
- Optional: once unattended CI LLM access (Google AI Studio / LiteLLM) is enabled, add an automated CI step in `pr-dossier.yml` that invokes the `documenter` agent automatically whenever a PR is opened without a pre-existing narrative comment.
