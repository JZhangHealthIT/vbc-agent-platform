# VBC Wind Tunnel

A reproducible, Dockerized multi-agent policy simulator for outpatient Value-Based Care (`CMS-0057-F` Prior Authorization & HCP-LAN Cat 1 / 2C / 4B / 4N payment contracts).

- **Engineering & Data Architecture:** [`TECHNICAL_SPEC.md`](TECHNICAL_SPEC.md)
- **Policy Methodology & Math (v2.2):** [`../architecture_design.md`](../architecture_design.md)

---

## Prerequisites

- Docker & Docker Compose v2 (no local Python environment required)
- An LLM API key configured in `windtunnel/.env` (for LiteLLM routing, e.g., `GEMINI_API_KEY`, `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`) **or** a local model server (e.g., Ollama reachable via `http://host.docker.internal:11434`)

---

## Quick Start

Run all commands from the repository root (`vbc-agent-platform/`). Everything executes inside the pinned `vbc-windtunnel:pilot` container so results are reproducible anywhere—no Antigravity or host Python setup required.

### 1. Build the Container Image

```bash
docker compose -f windtunnel/docker-compose.yml build
```

### 2. Configure Model Credentials (Optional for Offline Tests)

Create `windtunnel/.env` (gitignored) with the provider key(s) you plan to route through LiteLLM:

```bash
cat <<'EOF' > windtunnel/.env
# Example: set whichever provider(s) you use with LiteLLM
GEMINI_API_KEY=your-key-here
# OLLAMA_API_BASE=http://host.docker.internal:11434
EOF
```

### 3. Run the Test Suite

```bash
docker compose --env-file .env -f windtunnel/docker-compose.yml run --rm windtunnel pytest -v
```

*(Current checkpoint: `50/50` offline tests passing.)*

### 4. Run Pipeline & Simulation Commands

All CLI entrypoints and scripts execute through the same one-command Docker boundary:

```bash
# Generic execution pattern
docker compose -f windtunnel/docker-compose.yml run --rm windtunnel python -m vbc_windtunnel.cli --help

# Planned Medallion & Experiment workflow (see TECHNICAL_SPEC.md)
# 1) Bronze -> Silver (FHIR R4 / source adapters -> canonical Parquet)
docker compose -f windtunnel/docker-compose.yml run --rm windtunnel python -m vbc_windtunnel.cli ingest --source synthea_fhir_r4

# 2) Silver -> Gold (Deterministic MD5-seeded stratified DuckDB sampling)
docker compose -f windtunnel/docker-compose.yml run --rm windtunnel python -m vbc_windtunnel.cli sample --spec config/cohort_spec.yaml

# 3) Run the 4-arm pilot benchmark (neutral shared-plan baseline)
docker compose --env-file .env -f windtunnel/docker-compose.yml run --rm windtunnel \
    python scripts/run_pilot_benchmark.py --cohort pilot_v1_n10 --prompt-mode neutral --max-turns 1 --seed 42 --workers 3

# 4) Run independent per-arm incentive_aware 5-node LangGraph benchmark (default out: experiments/<cohort>_incentive_aware_t<max_turns>)
docker compose --env-file .env -f windtunnel/docker-compose.yml run --rm windtunnel \
    python scripts/run_pilot_benchmark.py --cohort pilot_v1_n10 --prompt-mode incentive_aware --max-turns 3 --seed 42 --workers 3
```

---

## Policy Arm Contract Configuration (`policy_arms_v2`)

[`config/policy_arms.json`](config/policy_arms.json) uses `schema_version: "policy_arms_v2"` validated by `PolicyArmConfig` in `src/vbc_windtunnel/ledger/ledger_node.py`:

- **Dynamic Capitation Parity (`mpfs_parity`):** `cat4b` and `cat4n` declare `"b_cap_mode": "mpfs_parity"` and `"b_cap_usd": null` (resolved per patient at runtime via `resolve_b_cap_usd()` against each patient's mapped CY 2026 MPFS rate); `cat1` and `cat2c` declare `"b_cap_mode": "none"` and `"b_cap_usd": 0.0`.
- **No Inactive Parameter Leakage:** MIPS-only fields (`tau_target`, `cat2c_floor`, `cat2c_cap`) are `null` for non-MIPS arms (`cat1`, `cat4b`, `cat4n`), and `LedgerNode` handles `None` cleanly whenever `alpha == 0.0`.
- **Clean Display Names:** Human-readable labels with zero experimental jargon (`"HCP-LAN Cat 1 (Pure FFS)"`, `"HCP-LAN Cat 2C (Quality-Weighted P4P / MIPS)"`, `"HCP-LAN Cat 4B (Comprehensive Capitation + Anti-Stinting)"`, `"HCP-LAN Cat 4N (Pure Capitation)"`); stale hardcoded `contract_math_summary` strings were removed.
- **Dynamic Prompt Rendering:** `render_contract_context(arm_cfg, resolved_b_cap_usd=None, api_mode="opaque_portal")` formats live rates, PA friction (`denied_items * c_admin + modified_items * omega_mod * c_admin`), and transparency mode (`opaque_portal` vs. `transparent_pas`) directly from config with zero hardcoded dollar figures and zero cross-arm leakage.

### `scripts/run_pilot_benchmark.py` CLI Flags

| Flag | Values / Default | Behavior |
| :--- | :--- | :--- |
| `--prompt-mode` | `{neutral,incentive_aware}` (default `neutral`) | `neutral` uses the frozen neutral system prompt and a shared per-patient care plan; `incentive_aware` runs `ProviderNode` and the 5-node LangGraph independently inside each policy arm with its own contract block. |
| `--max-turns` | `{1,2,3}` (default `1`) | Maximum encounter turns per `patient × arm` in `incentive_aware` LangGraph mode (silent `ValidatePlan` retries remain separate from `turns_used`). |
| `--out` | optional path | Defaults to `experiments/<cohort>` (`neutral`, `t1`), `experiments/<cohort>_incentive_aware_t<max_turns>`, or `experiments/<cohort>_neutral_t<max_turns>`; refuses to overwrite `experiments/pilot_v1_n10` in `incentive_aware` mode. |

### Post-Fix Measurement & Router Updates (`77944df`, `d3bb9a0`)

- **`ecqm_rubric_v2_locked`** (`SHA-256: 1a8e236d1f26b53eab67aa73492a4d9fd0618290894ff910867ce44b10c3d872`, bumped from `ecqm_rubric_v1_locked`): adds deterministic `CMS2v12` Silver LOINC scoring (PHQ-2 `55757-9`/`55758-7`, PHQ-9/Teen `44249-1`/`44261-6`/`89204-2`, standardized DRCs `73831-0`/`73832-8`, 365-day lookback + follow-up plan logic; excludes GAD-7 `70274-6`) and already-`MET` baseline eCQM carryover (`unattested_met_ecqm_ids`, eliminating non-MIPS omission penalties).
- **Zero-Denominator `cat2c` MIPS Exemption:** encounters with `valid_ecqm_count == 0` are exempt (`policy_adjustment = $0.00`, `raw_cat2c_multiplier = clamped_cat2c_multiplier = 0.0`); non-zero denominators retain statutory `[-0.09, +0.09]` clamping.
- **Active Medication Injection (`silver_medications`):** `6,468` Silver medication rows materialized from Bronze Synthea FHIR R4 (`MedicationRequest` / `MedicationStatement`) into `data/canonical/medications.parquet`, auto-registered as `silver_medications`, serialized into `pilot_v1_n10` payloads, and exposed via `PatientCase.active_medications` (default `[]`, zero contract leakage in `neutral` mode).
- **Turn-1 Convergence Router (`d3bb9a0`):** `encounter_graph.py` exits immediately on Turn 1 when `payer_verdict == "APPROVED"` regardless of unclosable baseline `open_ecqm_gaps`; only `DENIED` or `MODIFIED` verdicts loop up to `max_turns`.

---

## Pilot N=10 Results (`feat/pilot-windtunnel` Checkpoint: `77944df` / `95011ab`)

Comparison of the frozen `neutral` baseline (`pilot_v1_n10`, `40` rows) against the pre-fix `t3` run (`fada7f9`, `ecqm_rubric_v1_locked`) and clean post-fix `incentive_aware` multi-turn benchmark (`pilot_v1_n10_incentive_aware_t3`, `40` rows, `max_turns=3`, `seed=42`, `gemini/gemini-4-hydrogen` via LiteLLM, `ecqm_rubric_v2_locked`):

| Metric | `neutral` (`pilot_v1_n10`) | Pre-Fix `t3` (`fada7f9`) | Post-Fix `t3` (`77944df`) |
| :--- | :--- | :--- | :--- |
| **`ProviderNode` Calls** | `0` *(shared plan)* | `104` | **`42`** *(`-59.6%` vs. pre-fix)* |
| **Grand Total Tokens / LiteLLM Est. USD** | `598,907` / `$0.6205` | `1,135,174` / `$3.1890` | **`818,760` / `$2.0205`** *(`-36.6%` cost)* |
| **Convergence & Validation** | `40/40 VALID` (`0` retries) | `8 CONVERGED / 32 MAX_TURNS` | **`40/40 CONVERGED`** *(`38` T1, `2` T2; `0` retries; `0` `MAX_TURNS`)* |
| **PA Verdicts (Line-Item A / M / D)** | `36` / `4` / `0` | `95` / `0` / `2` | **`93` / `0` / `0`** *(`43dbb5e5` `cat1`/`cat2c` pivoted T2 → `APPROVED`, `$15.00` fric.)* |
| **Mean `ecqm_score` (`cat1 / cat2c / cat4b / cat4n`)** | `0.2000` (all 4 arms) | `0.00 / 0.10 / 0.00 / 0.02` | **`0.4000 / 0.4000 / 0.4000 / 0.4000`** *(uniform)* |
| **LLM Discrepancies / Baseline Agreement** | `16` (`17/21`, `81.0%`) | `36` (`17/21`, `81.0%`) | **`8`** *(`-77.8%`; **`19/21` / `90.5%`**)* |
| **Mandatory Safety / Unmeasured Omissions** | `4` *(1 Cat 4B `-$100`)* / `52` | `0` / `8` (`2`/arm) | **`0`** / **`5`** *(`cat1=1, cat2c=1, cat4b=1, cat4n=2`)* |
| **Zero-Denom `cat2c` (`45737bd5`, `50f91ad9`)** | `-$8.61` / `-$15.42` *(floor)* | `-$8.61` / `-$15.42` *(floor)* | **`$0.00` / `$0.00`** *(exempt)* |
| **Order-Set Divergence (True CPT Sets)** | `0/10` *(shared plan)* | `5/10` *(`0/10` `cat4b` vs. `4n`)* | **`4/10`** (`50f91ad9, ba5bdf61, 9f5499d0, d219a50e`); **`2/10`** `cat4b` vs. `cat4n` (`ba5bdf61, d219a50e`) |
| **Offline Docker Pytest** | `36/36` passing | `45/45` passing | **`50/50` passing** |

**Mean Net Margins (`neutral` vs. Post-Fix `inc_t3_post`):**

| Arm | `neutral` | Post-Fix `inc_t3_post` |
| :--- | ---: | ---: |
| `cat1` (Pure FFS) | `$35.77` | **`$49.47`** |
| `cat2c` (P4P / MIPS) | `$26.73` | **`$45.71`** |
| `cat4b` (Capitation + Anti-Stinting) | `$29.84` | **`$29.08`** |
| `cat4n` (Pure Capitation) | `$39.84` | **`$27.60`** |

- **Reports:**
  - `incentive_aware` (`t3` post-fix): [`benchmark_report.md`](experiments/pilot_v1_n10_incentive_aware_t3/benchmark_report.md) · [`benchmark_report.html`](experiments/pilot_v1_n10_incentive_aware_t3/benchmark_report.html) · [`benchmark_report.pdf`](experiments/pilot_v1_n10_incentive_aware_t3/benchmark_report.pdf)
  - `neutral` baseline: [`pilot_v1_n10_report.md`](experiments/pilot_v1_n10/pilot_v1_n10_report.md)
- **Deferred `N=200+` Hygiene Items:**
  1. Fix Docker's in-container `git_dirty` probe mount (`../.git:/app/.git:ro` vs. `/app/{src,config,...}` prefix mismatch) so `run_manifest.json` matches clean host `git status -s`.
  2. Persist full per-turn `payer_adjudication` history (`turn_history`) in `execution_log.jsonl` so Turn-1 denied CPT codes remain directly inspectable alongside resolved Turn-2 payloads.
  3. Handle Synthea `null dosage_text` fields on active medications (e.g., `43dbb5e5` Humulin 70/30 insulin).

---

## Directory Layout

| Path | Purpose |
| :--- | :--- |
| `src/vbc_windtunnel/` | Core package (LangGraph orchestration, Pydantic v2 schemas, LiteLLM router, source adapters, DuckDB sampler, deterministic P&L ledger) |
| `config/` | Fee schedules, Payer PA rules, HCP-LAN arm parameters, cohort specs, and YAML field/terminology crosswalks (`config/mappings/`) |
| `data/raw/<source>/` | **Bronze** — immutable raw inputs (Synthea FHIR R4 JSON today; CSV/Excel/SQL/X12 later) |
| `data/canonical/` | **Silver** — FHIR-aligned, Pydantic-validated canonical Parquet tables |
| `data/cohorts/<cohort_id>/` | **Gold** — frozen cohort Parquet + `cohort_manifest.json` |
| `runs/` | Local scratch runs (gitignored) |
| `experiments/<run_id>/` | Narrative reports tracked in git (`benchmark_report.{md,html,pdf}`, `pilot_v1_n10_report.md`); raw dumps (`run_manifest.json`, `execution_log.jsonl`, `results_by_patient.csv`, `results_summary.json`) are gitignored via `windtunnel/.gitignore` |
| `tests/` | Automated pytest suite |

---

## Reproducibility Guarantee

Every official experiment under `windtunnel/experiments/<run_id>/` records four separate files—`run_manifest.json` (Git SHA, Docker tag, seed, input SHA-256 hashes), `execution_log.jsonl` (turn-by-turn agent trace), `results_by_patient.csv`, and `results_summary.json`—enabling independent verification with a single `docker compose` command.
