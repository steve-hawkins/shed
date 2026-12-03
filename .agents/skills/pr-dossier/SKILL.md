---
name: pr-dossier
description: >-
  Generate a schema-validated, evidence-backed PR review narrative JSON and
  render a self-contained interactive Shed PR Dossier HTML preview from the
  current branch diff, Change Risk report, and linked issue context. Use before
  opening a PR or when enriching an open PR with a guided review walkthrough.
---

# Shed Interactive PR Dossier (`/pr-dossier`)

Author a concise, evidence-backed narrative JSON conforming to `.github/pr-dossier/narrative-schema.json` and render a local self-contained HTML preview under `/tmp/shed-pr-dossier/` without mutating repository source, test, or control-plane files.

## 1. Non-Negotiable Invariants

- **Keep git working tree clean:** Write all intermediate and preview files to `/tmp/shed-pr-dossier/` — never commit generated HTML or narrative JSON into `main` or feature branches.
- **Separation of duties:** Never include `critic`, `critic_verdict`, `verdict`, or Change Risk score overrides in the narrative JSON. Critic audits are ingested independently by the renderer.
- **Privacy & secret hygiene:** Never embed raw diff chunks, source code dumps, tokens, passwords, or credentials (`AGENTS.md` §3). Summarize behavior and rely on the renderer's GitHub diff deep links (`#diff-<sha256>`).
- **Complete accounting:** Cover every substantive changed file in `walkthrough_groups`. Any omitted file is automatically flagged by the renderer under *"Other Changed Files"*.

## 2. Step-by-Step Procedure

1. **Read the Shared Standard & Contract:**
   - Read `docs/documentation-standard.md` (specifically §3 Diagram Conventions and §4 PR Dossier Narrative Principles).
   - Read `.github/pr-dossier/narrative-schema.json` so your output matches schema `v1.0` exactly.

2. **Inspect the Diff & Head SHA (Read-Only):**
   - Run:
     ```bash
     git status --short
     git rev-parse HEAD
     git diff --stat origin/main...HEAD
     ```
     *(If inspecting uncommitted local work, use `git diff --stat` and list untracked files as well.)*
   - Read the modified/added files necessary to understand intent, invariants, edge cases, and test coverage.
   - If a GitHub issue number/URL or PR description was provided, extract its acceptance criteria for `issue_traceability`.

3. **Run Deterministic Change Risk Scoring (Read-Only):**
   ```bash
   mkdir -p /tmp/shed-pr-dossier
   python3 .github/change-risk/score-change-risk.py \
     --format json \
     --json-out /tmp/shed-pr-dossier/change-risk.json
   ```
   Inspect `/tmp/shed-pr-dossier/change-risk.json` to see impacted areas, `.csproj` blast radius, verification gaps, and elevated Well-Architected Framework pillars (`>= 25`) so your *"What to Scrutinize"* callouts highlight the real risks.

4. **Author Narrative JSON (`/tmp/shed-pr-dossier/narrative.json`):**
   Write valid JSON conforming to `.github/pr-dossier/narrative-schema.json`:
   - `schema_version`: `"1.0"`
   - `head_sha`: current commit SHA from `git rev-parse HEAD`
   - `generated_at`: current UTC ISO-8601 timestamp (e.g., `2026-12-03T18:00:00Z`)
   - `author_agent`: `"documenter"`
   - `executive_summary`: crisp `headline`, `problem`, `approach`, plus `breaking_changes` and `follow_ups` arrays
   - `issue_traceability`: linked issue metadata + acceptance criteria mapped to concrete `evidence_files` and honest `status` (`met` | `partial` | `unverified` | `not-applicable`)
   - `walkthrough_groups`: ordered in logical architectural review sequence (`domain` → `application` → `infrastructure` → `edge`/`worker`/`platform` → `tests` → `control-plane`/`observability`/`supply-chain`/`docs`), NOT alphabetical order. Each group must have a lowercase `kebab-case` `id`, `title`, `layer`, `risk_focus`, `summary`, specific `scrutinize` bullets, and `files` (`{ path, role, anchor_hint? }`).
   - `diagrams` *(optional, up to 4)*: add focused Mermaid `flowchart`, `sequenceDiagram`, or `stateDiagram-v2` diagrams only when architectural or data-flow changes benefit from visualization. Quote labels with special characters and never include raw HTML tags.
   - `reviewer_notes` *(optional)*: concise high-signal notes (e.g., migrations, rollback plan, one-time repo setup).

5. **Validate & Render Local HTML Preview:**
   ```bash
   python3 .github/pr-dossier/render-pr-dossier.py \
     --validate-only \
     --narrative /tmp/shed-pr-dossier/narrative.json \
     --format-comment-out /tmp/shed-pr-dossier/narrative-comment.md

   python3 .github/pr-dossier/render-pr-dossier.py \
     --change-risk-json /tmp/shed-pr-dossier/change-risk.json \
     --narrative /tmp/shed-pr-dossier/narrative.json \
     --out /tmp/shed-pr-dossier/index.html
   ```
   *(If a local Critic report file exists, pass `--critic-report <path>` as well.)*
   If `--validate-only` reports any schema or secret-guard errors, fix `/tmp/shed-pr-dossier/narrative.json` and re-run until validation passes cleanly.

6. **Deliver Results:**
   Return a concise summary containing:
   - The local interactive preview path: `/tmp/shed-pr-dossier/index.html`
   - Walkthrough coverage summary (number of groups, files covered, diagrams included, and any uncovered/follow-up notes)
   - The formatted marker comment block from `/tmp/shed-pr-dossier/narrative-comment.md` (`<!-- shed-pr-dossier-narrative:v1 -->`) ready to post on the GitHub PR.

7. **Optional GitHub PR Comment Upsert (Explicit Request Only):**
   Only post or update the narrative comment on an open GitHub PR when explicitly instructed by the user or when running in headless factory mode with a target PR number. Upsert by looking for an existing comment containing `<!-- shed-pr-dossier-narrative:v1 -->` authored by the current actor and updating it via `gh api`, or creating a new comment via `gh pr comment <pr> --body-file /tmp/shed-pr-dossier/narrative-comment.md`. Posting this comment triggers `.github/workflows/pr-dossier.yml` to refresh the live GitHub Pages preview automatically.
