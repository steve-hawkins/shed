# shed

**Goal:** Shedding idle compute, excess spend, and carbon intensity — a `.NET 10` cost and carbon auditing and recommendations tool built inside a policy-enforced, metered AI software factory.

We will get onto this once the base software factory is set up...

---

## Enforcement Base & Governance

Repository rules and control-plane protections ensure automated Builder agents cannot weaken security, tests, or infrastructure:

- **Agent Contract:** [`AGENTS.md`](AGENTS.md) defines Clean Architecture boundaries (`src/domain`, `src/application`, `src/infrastructure`, `src/api`, `src/worker`, `src/app-host`, `src/service-defaults`, `src/web`, `tests/*`), secret hygiene, and pre-PR verification requirements.
- **Static Policy Enforcement:** [`.semgrep.yml`](.semgrep.yml) blocks missing controller auth, raw SQL interpolation, `DbContext` in Minimal API endpoints, sync-over-async, empty `catch` blocks, hardcoded credentials, skipped tests, and tautological assertions.
- **Secret Scanning & Policy:** [`SECURITY.md`](SECURITY.md) documents our zero-secrets-on-disk policy; Gitleaks runs locally and in CI.
- **CI Workflows:**
  - [`.github/workflows/path-guard.yml`](.github/workflows/path-guard.yml) blocks unauthorized edits to protected control-plane files.
  - [`.github/workflows/security-checks.yml`](.github/workflows/security-checks.yml) runs `gitleaks`, `semgrep`, and `config-validation` (including change-risk policy and engine tests) on PRs, merge groups, and pushes to `main`.
  - [`.github/workflows/change-risk.yml`](.github/workflows/change-risk.yml) runs deterministic Change Risk & 6-pillar Well-Architected scoring on PRs and merge groups, publishing an advisory sticky PR comment, Job Summary, and metadata-only JSON/Markdown artifacts.
  - [`.github/workflows/pr-dossier.yml`](.github/workflows/pr-dossier.yml) renders self-contained interactive PR review dossiers (`.github/pr-dossier/`), publishes ephemeral previews (`/pr-<n>/`) and a persistent **PR Review Hub & Merged PR Changelog** on an orphan `gh-pages` branch, uploads `pr-dossier-html` artifacts, and upserts a compact sticky PR comment.
  - [`.github/dependabot.yml`](.github/dependabot.yml) schedules weekly dependency updates for GitHub Actions and container configs.
- **Change Risk Scoring & Well-Architected Engine:** [`.github/change-risk/score-change-risk.py`](.github/change-risk/score-change-risk.py) and [`.github/change-risk/risk-policy.json`](.github/change-risk/risk-policy.json) compute deterministic size, production `.csproj` blast radius, test verification scope, and 6-pillar Well-Architected Framework risk scores; usable locally via `/change-risk` ([`.agents/skills/change-risk/SKILL.md`](.agents/skills/change-risk/SKILL.md)) and handed off as read-only input to `critic`.
- **Documentation Standard, `documenter` Agent & Interactive PR Dossier:** [`docs/documentation-standard.md`](docs/documentation-standard.md), [`.agents/agents/documenter.md`](.agents/agents/documenter.md), and [`.agents/skills/pr-dossier/SKILL.md`](.agents/skills/pr-dossier/SKILL.md) produce schema-validated PR review walkthroughs without modifying `src/`, `tests/`, or control-plane files, while preserving strict separation of duties from `critic`.
- **Branch Protection & Code Ownership:** [`.github/CODEOWNERS`](.github/CODEOWNERS) and [`.github/rulesets/main-protection.json`](.github/rulesets/main-protection.json) protect `main` with PR review, code-owner approval, and required status checks.
- **Independent Critic Agent & Skill:** [`.agents/agents/critic.md`](.agents/agents/critic.md) and [`.agents/skills/critic-review/SKILL.md`](.agents/skills/critic-review/SKILL.md) define the read-only pre-PR reviewer (with qualitative Well-Architected review handoff).

---

## Local AI Observability & ROI Stack (`agy` → OTel Collector → Grafana Cloud)

By default, Shed ships AI telemetry directly from **Antigravity CLI (`agy`)** sessions (running on your Google AI Pro plan) via the protected [`.agents/hooks.json`](.agents/hooks.json) `Stop` hook → local **OpenTelemetry Collector (`127.0.0.1:4318`)** → **Grafana Cloud** (`service.namespace=software-factory`), with **zero Google AI Studio API billing required**.

All required secrets (`GRAFANA_OTLP_ENDPOINT` and `GRAFANA_OTLP_AUTH_HEADER` for default OTel-only mode; plus `LITELLM_*` and provider keys if using the optional `--with-litellm` profile) are documented in [`.devcontainer/devcontainer.json`](.devcontainer/devcontainer.json) and injected exclusively via GitHub Codespaces secrets / runtime environment variables (no `.env` files on disk).

Using agy with the Google AI Pro plan limits us as the agent can only run pro or flash as models, so we cannot have a different model family adversary critic agent.  This pushes us towards having to set up Google AI Studio to fully demo the software factory.

### Quick Start (Default: `agy` → OTel → Grafana Cloud)

```bash
# Start OpenTelemetry Collector only (no LiteLLM or AI Studio API key required)
./infra/factory-observability/up.sh

# Verify health, telemetry hook privacy/idempotency/fail-open, and Grafana Cloud OTLP export
./infra/factory-observability/smoke-test-agy.sh

# Optional: include a live headless `agy -p` turn in the smoke test
./infra/factory-observability/smoke-test-agy.sh --live

# Run a FinOps-tagged headless Builder or Critic task
./infra/factory-observability/run-agent.sh \
  --stage builder --issue 12 --lane feature \
  --prompt "Implement the emissions calculation handler..."
```

Imported [`infra/factory-observability/grafana-dashboard.json`](infra/factory-observability/grafana-dashboard.json) into Grafana Cloud to visualize [**Google AI Pro ROI**](https://vastmistletoe3011.grafana.net/goto/sdvlkn), estimated API-equivalent spend vs. prompt-cache savings, token breakdown by model, tool error rates, and Tempo traces.

### Optional API Gateway Mode (LiteLLM + PostgreSQL)

For unattended CI runners or multi-provider API-key metering, start the full stack with `--with-litellm`:

```bash
./infra/factory-observability/up.sh --with-litellm
./infra/factory-observability/smoke-test.sh
```

---

## Tagging Every Agent Call for FinOps Attribution

When an agent or CI script calls your LiteLLM endpoint (`http://localhost:4000/v1/chat/completions`), pass `metadata` in the request body so spend and latency break down by repo, stage, issue, and retry attempt in Grafana (`service.namespace=software-factory`):

```json
{
  "model": "factory-builder",
  "messages": [
    { "role": "user", "content": "Implement the emissions calculation handler..." }
  ],
  "metadata": {
    "repo": "steve-hawkins/shed",
    "stage": "builder",
    "issue": "12",
    "lane": "feature",
    "attempt": 1
  }
}
```

*Observability tip:* You can point `agy` at your local LiteLLM gateway (`--gateway` / proxy endpoint) if you want `agy`'s own Gemini turns metered in the same Grafana Cloud FinOps dashboard.

---

## How to Invoke & Verify the `critic` Agent & Skill in `agy`

The review checklist lives in the reusable skill [`.agents/skills/critic-review/SKILL.md`](.agents/skills/critic-review/SKILL.md) and is wrapped by the custom agent [`.agents/agents/critic.md`](.agents/agents/critic.md):

1. **Verify discovery:** Inside an interactive `agy` session in `steve-hawkins/shed`, run:
   - `/agents` to confirm `critic` appears (using `model: pro`).
   - `/skills` to confirm `critic-review` is available for interactive use (e.g., `/critic-review`).
2. **Run or delegate a review:**
   - **Interactive skill:** Run `/critic-review` inside your current `agy` session.
   - **Dedicated agent:** Run `agy --agent critic -p "Review the current branch diff"` or ask the orchestrator:
     > *"Delegate a review of the current branch diff to the `critic` subagent before opening the PR."*
     The `critic` agent starts in a clean context window, inspects `git diff` and surrounding files without modifying code, and returns a structured `PASS | FAIL` verdict.

### Known `agy` Limitation & Implications for the Full Factory Demo

- **Frontmatter model restriction (`agy 1.5.14`):** Antigravity CLI custom agent YAML frontmatter only accepts tier aliases (`pro` or `flash`) in the `model:` field. Specifying a concrete model ID (such as `claude-sonnet-5-5-medium` or `claude-sonnet-5-5`) causes `agy` to silently skip loading the agent file. For now, [`.agents/agents/critic.md`](.agents/agents/critic.md) is set to `model: pro`.
- **Why this pushes us toward Google AI Studio (and `--with-litellm`) for the full factory demo:** While `agy` on Google AI Pro is great for interactive development, true automated **cross-family verification** (e.g., an independent non-Gemini Critic auditing a Gemini Builder's PR automatically), deterministic model pinning per factory stage, and unattended CI execution require explicit API-level model routing. Setting up **Google AI Studio** (alongside Anthropic/provider API keys through the optional `--with-litellm` gateway) unlocks exact per-stage model routing, full cross-family Builder/Critic separation, and end-to-end automated factory demos.
- **Workaround for headless CLI runs:** Until `agy` supports explicit model IDs in agent frontmatter, you can override the model at invocation time via `./infra/factory-observability/run-agent.sh --stage critic --agent critic --model <model-id> --prompt "..."`.

---

## How to Invoke the `documenter` Agent & GitHub Pages PR Review Hub

The interactive PR Dossier workflow combines deterministic Change Risk + SVG architecture maps + CI checks + standalone Critic verdicts with optional prose walkthroughs authored by the `documenter` agent ([`.agents/agents/documenter.md`](.agents/agents/documenter.md)):

- **Interactive skill:** Run `/pr-dossier` inside an `agy` session to generate a schema-validated narrative JSON and open `/tmp/shed-pr-dossier/index.html` locally (zero workspace mutation).
- **Dedicated agent:** Run `agy --agent documenter -p "Generate a PR dossier for the current branch diff"` or via the metered wrapper:
  ```bash
  ./infra/factory-observability/run-agent.sh \
    --stage documenter --agent documenter --issue 12 --lane feature \
    --prompt "Run /pr-dossier for the current branch diff"
  ```
- **Deterministic-only local preview (no LLM required):**
  ```bash
  python3 .github/pr-dossier/render-pr-dossier.py --out /tmp/shed-pr-dossier/index.html
  ```

### One-Time GitHub Pages Setup (PR Review Hub & Merged Changelog)

All published dossiers live exclusively on an orphan `gh-pages` branch so `main` stays 100% clean:

1. Trigger [`.github/workflows/pr-dossier.yml`](.github/workflows/pr-dossier.yml) once (automatically on the first PR after merge, or via **Actions → PR Dossier & Review Hub → Run workflow**) to initialize the orphan `gh-pages` branch.
2. In **GitHub → Settings → Pages → Build and deployment**:
   - **Source:** `Deploy from a branch`
   - **Branch:** `gh-pages` / `/ (root)`
3. Open `https://steve-hawkins.github.io/shed/` for the live **Shed PR Review Hub** (active `/pr-<number>/` previews + searchable `/changelog/` archive of all merged PR dossiers).
