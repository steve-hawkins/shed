---
name: change-risk
description: >-
  Run Shed's deterministic Change Risk & Well-Architected Framework (6-pillar)
  scorer locally against the current branch/working tree or explicit commit
  range, summarize blast radius and verification scope, and highlight actionable
  pre-PR risks. Use before opening a PR or invoking `/critic-review`.
---

# Shed Local Change Risk & Well-Architected Review

Run a strictly **read-only** local change-risk assessment for `steve-hawkins/shed` using `.github/change-risk/score-change-risk.py` and `.github/change-risk/risk-policy.json`. Never modify files during this check.

## Procedure

1. Run the deterministic scorer against the pending PR delta (branch commits vs. `main` plus working-tree and untracked non-ignored files by default):
   ```bash
   python3 .github/change-risk/score-change-risk.py --format markdown --expanded
   ```
   - If the user asks to inspect only staged changes, pass `--staged`.
   - If the user specifies explicit refs or commits, pass `--base <ref> --head <ref>`.
   - If machine-readable output is requested, pass `--format json`.
2. Review the generated score, tier (`Low` / `Medium` / `High` / `Critical`), production `.csproj` blast radius (`src/`), test verification scope (`tests/`), verification gap penalty, and any elevated Well-Architected pillars (`>= 25`).
3. Present a concise summary to the user highlighting:
   - Overall score, tier, and any triggered escalation floors.
   - Directly changed production projects, transitive dependents, and `tests/` verification scope to run.
   - Top elevated Well-Architected pillar signals (distinguishing `Domain Logic` vs `Operational Footprint` on Cost Optimisation and Sustainability).
   - Concrete pre-PR actions (e.g., adding tests to clear a verification gap, splitting a high-churn PR, or delegating a full audit to the `critic` subagent).
