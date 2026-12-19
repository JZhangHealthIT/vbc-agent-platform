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

*(Current checkpoint: `45/45` offline tests passing.)*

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

---

## Pilot N=10 Results (`feat/pilot-windtunnel` Checkpoint)

Comparison of the frozen `neutral` baseline (`pilot_v1_n10`, `40` rows) against the post-validator `incentive_aware` multi-turn benchmark (`pilot_v1_n10_incentive_aware_t3`, `40` rows, `max_turns=3`, `seed=42`, `gemini/gemini-4-hydrogen` via LiteLLM):

| Metric | `neutral` (`pilot_v1_n10`) | `incentive_aware` (`t3`) |
| :--- | :--- | :--- |
| **Plan Validation** | `40/40 VALID` (`0` retries, `0` invalid) | `40/40 VALID` (`0` retries, `0` invalid) |
| **Diverging Patients (Unique Order Sets)** | `0/10` *(shared plan)* | **`5/10`** *(`7/10` raw string; `0/10` substantive `cat4b` vs. `cat4n`)* |
| **Mandatory Safety Omissions** | `4` (`1` Cat 4B clawback: `-$100.00`) | **`0`** (`0` Cat 4B clawbacks) |
| **Unmeasured Need Omissions** | `52` (`13`/arm) | **`8`** (`2`/arm, `-84.6%`) |
| **PA Verdicts (Line-Item A / M / D)** | `36` / `4` / `0` | `95` / `0` / `2` (`43dbb5e5` `97161` in `cat1`/`cat2c`) |
| **Tokens / LiteLLM Est. Cost (USD)** | `598,907` / `$0.620546` | `1,135,174` / `$3.188963` (`104` `ProviderNode` calls) |
| **Offline Docker Pytest** | `36/36` passing | **`45/45` passing** |

- **Reports:**
  - `incentive_aware` (`t3`): [`benchmark_report.md`](experiments/pilot_v1_n10_incentive_aware_t3/benchmark_report.md) · [`benchmark_report.html`](experiments/pilot_v1_n10_incentive_aware_t3/benchmark_report.html) · [`benchmark_report.pdf`](experiments/pilot_v1_n10_incentive_aware_t3/benchmark_report.pdf)
  - `neutral` baseline: [`pilot_v1_n10_report.md`](experiments/pilot_v1_n10/pilot_v1_n10_report.md)
- **Post-Run Router Fix (`d3bb9a0`):** Commit `d3bb9a0` subsequently fixed Turn-1 convergence in `src/vbc_windtunnel/graph/encounter_graph.py` so `APPROVED` encounters terminate on Turn 1 regardless of unclosable baseline `open_ecqm_gaps` (eliminating the `30/40` zero-PA-denial 3-turn loops observed in `t3`); `DENIED` and `MODIFIED` verdicts continue looping up to `max_turns`.
- **Deferred `N=200+` Measurement Items:**
  1. Direct deterministic `CMS2v12` Silver LOINC scoring (resolving baseline `CMS2v12` LLM-vs-deterministic conflicts).
  2. Zero-denominator `cat2c` penalty exemption for patients with `valid_ecqm_ids == []` (`45737bd5`, `50f91ad9`).
  3. Active medication list (`silver_medications` / `MedicationRequest` / `MedicationStatement`) injection into `agent_payloads.json`.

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
