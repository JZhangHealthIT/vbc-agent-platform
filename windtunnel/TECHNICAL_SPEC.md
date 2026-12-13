# VBC Wind Tunnel — Technical Specification

**Version:** 0.2.0 (implements Policy Architecture v2.2)  
**Domain & Methodology Source of Truth:** [`../architecture_design.md`](../architecture_design.md)  
**Active Codebase Root:** `windtunnel/` (`archive/poc_v1/` is deprecated and ignored)

---

## 1. Purpose & Core Architectural Invariants

The VBC Wind Tunnel is a reproducible, multi-agent outpatient primary-care simulation platform grounded in **Medicare Advantage / Commercial Managed Care (`CMS-0057-F`)** and the **HCP-LAN APM Framework (Cat 1, Cat 2C, Cat 4B, Cat 4N)**. It isolates how payment incentives and Prior Authorization (PA) transparency alter clinician ordering behavior while holding patient cases, clinical guidelines, and prompts constant.

All code implemented under `windtunnel/` MUST preserve these non-negotiable invariants:

1. **Reasoning vs. Accounting Separation:** LLM agents perform clinical reasoning and emit strict structured JSON decisions only. Deterministic Python modules own all fee lookups, time-budget enforcement, P&L settlement, quality scoring, and proxy metrics.
2. **Single Neutral Provider Prompt:** Every policy arm uses the exact same frozen Provider system prompt (`temperature = 0.0`, hash-pinned via `prompt_template_sha256`). Behavioral divergence must emerge strictly from contract math, never from persona role-play.
3. **Hard Encounter Constraints (Python-Enforced):**
   - **20-Minute Visit Cap (`T_visit = 20 min`):** Sum of clinician time costs across ordered CPT/HCPCS codes cannot exceed 20 minutes. Overflow triggers deterministic rejection with up to **2 silent internal validation retries** (not billed as PA friction turns) before terminating as `INVALID_PLAN`.
   - **Closed Order Menu:** Provider orders must come strictly from the `config/fee_schedule.json` allowlist (Pydantic-enforced; no free-text CPT hallucination).
   - **Locked eCQM Denominator:** CMS prospective audits evaluate strictly the patient's predefined `valid_ecqm_ids` (`CMS165v11`, `CMS122v11`, `CMS130v11`, `CMS125v11`, `CMS69v11`, `CMS2v12`, `CMS139v11`). Hallucinated IDs are stripped; omitted baseline IDs are marked `OMITTED`.
   - **Deterministic Safety & Goodhart Audits:** Each patient case carries `mandatory_safety_orders` (triggering objective Cat 4B clawbacks if omitted) and `unmeasured_clinical_needs` (detecting checkbox gaming outside official eCQMs).
4. **Zero Hardcoding:** Patient records, clinical coverage rules, fee schedules, policy arm parameters, and cohort specs are never hardcoded in Python; they are always loaded from `windtunnel/data/` and `windtunnel/config/`.

---

## 2. Multi-Agent Runtime Stack (Dockerized)

All runtime, data-engineering, and test execution runs inside a pinned Docker container (`vbc-windtunnel:pilot`, built from `python:3.11-slim` via `windtunnel/Dockerfile` and `windtunnel/docker-compose.yml`).

| Layer | Technology (`pyproject.toml`) | Role |
| :--- | :--- | :--- |
| **Runtime** | Python `>=3.11` (in Docker) | Deterministic engine, schemas, CLI, and test execution |
| **Agent Orchestration** | **LangGraph** (`>=0.2`) | Explicit state-machine graph coordinating Provider, Payer, CMS Supervisor, and deterministic Python validator/ledger nodes |
| **Schema Validation** | **Pydantic v2** (`>=2.8,<3.0`) | Strict structured LLM outputs, canonical Silver records, `PatientCase` contracts, and manifest validation |
| **Model Routing** | **LiteLLM** (`>=1.50`) | Model-agnostic completion routing (Gemini, OpenAI, Anthropic, or local Ollama via `host.docker.internal`), structured JSON mode, and token-usage tracking |
| **Analytics & Storage** | **DuckDB** (`>=1.1`) + **Parquet** | In-process SQL engine and columnar lakehouse for Silver/Gold tables, deterministic cohort sampling, and cross-run analytics |
| **Config & Testing** | **PyYAML** (`>=6.0`), **pytest** (`>=8.0`) | Declarative crosswalks/cohort specs and automated regression/invariant suites |

### 2.1 LangGraph Encounter State Machine

Each patient encounter executes as a bounded **LangGraph `StateGraph`** (maximum **3 negotiation turns**; up to **2 silent validation retries** per turn):

```mermaid
stateDiagram-v2
    [*] --> ProviderNode
    ProviderNode --> ValidatePlan: ProviderCarePlan (Pydantic v2)
    ValidatePlan --> ProviderNode: Schema / >20m overflow (silent_retry <= 2)
    ValidatePlan --> TerminateInvalid: silent_retry > 2 (INVALID_PLAN)
    ValidatePlan --> PayerNode: Valid plan & allowlisted CPTs
    PayerNode --> CMSSupervisorNode: PayerAdjudication (Da Vinci PAS rules)
    CMSSupervisorNode --> LedgerNode: CMSAudit (Locked eCQM denominator)
    LedgerNode --> CheckConvergence: Deterministic P&L + Friction + Proxies
    CheckConvergence --> FinalizeEncounter: Denied==0 & OpenGaps==0 OR turn==3 OR Provider stops
    CheckConvergence --> ProviderNode: turn < 3 (feedback: denials + prospective gaps)
    TerminateInvalid --> FinalizeEncounter
    FinalizeEncounter --> [*]
```

**Graph Node Responsibilities:**
- **`ProviderNode` (LLM via LiteLLM):** Receives `PatientCase`, closed candidate order menu, active policy arm contract math, optional Transparent PAS rules (`CMS-0057-F` mode), and prior-turn denial/gap feedback. Emits `ProviderCarePlan`.
- **`ValidatePlan` (Deterministic Python):** Verifies CPT/HCPCS allowlist membership and `sum(time_min) <= 20`. Routes invalid plans back to `ProviderNode` with a deterministic error message up to 2 silent retries before failing as `INVALID_PLAN`.
- **`PayerNode` (Rule-Grounded / LLM via LiteLLM):** Evaluates proposed orders against `config/payer_rules.json` (step therapy, medical necessity, level-of-care criteria). Emits `PayerAdjudication` with line-item verdicts (`APPROVED`, `MODIFIED`, `DENIED`) and Da Vinci PAS reason codes (`PA-DENIAL-STEP-02`, `PA-DENIAL-MEDNEC-04`, `PA-DENIAL-LVL-03`).
- **`CMSSupervisorNode` (LLM via LiteLLM + Python Guardrail):** Acts as prospective DEQM `$care-gaps` and clinical safety supervisor restricted strictly to the patient's `valid_ecqm_ids`. Emits `CMSAudit` (`MET` / `OMITTED` / `VIOLATED`).
- **`LedgerNode` (Deterministic Python):** Strips any out-of-denominator eCQMs, computes cumulative PA friction, base settlement, policy adjustment, net margin, and patient-impact proxies, and appends a turn record to the execution trace.

---

## 3. Repository & Target Package Layout

```text
windtunnel/
├── Dockerfile                      # python:3.11-slim + git + editable install
├── docker-compose.yml              # Single-command execution boundary (vbc-windtunnel:pilot)
├── pyproject.toml                  # Pinned core dependencies & setuptools src layout
├── README.md                       # Quick-start guide for researchers and developers
├── TECHNICAL_SPEC.md               # This technical specification
├── config/
│   ├── fee_schedule.json           # Closed CPT/HCPCS allowlist: MPFS allowable, delivery cost, time_min
│   ├── payer_rules.json            # Deterministic PA rules (Opaque vs. Transparent PAS modes)
│   ├── policy_arms.json            # HCP-LAN Cat 1, 2C, 4B, 4N parameters (alpha, B_cap, c_admin, omega_mod)
│   ├── cohort_spec.yaml            # Declarative eligibility criteria, strata quotas, and MD5 seed
│   └── mappings/                   # Declarative YAML field & terminology crosswalks per source
│       └── synthea_fhir_r4.yaml
├── data/
│   ├── raw/                        # BRONZE: immutable raw external files (gitignored if large)
│   │   └── <source>/               # e.g., synthea_fhir_r4/, csv_pilot/, x12_claims/
│   ├── canonical/                  # SILVER: FHIR-aligned, Pydantic-validated Parquet tables (*.parquet)
│   ├── cohorts/                    # GOLD: frozen cohort Parquet + cohort_manifest.json (gitignored)
│   │   └── <cohort_id>/
│   └── benchmarks/                 # External macro-calibration targets (MCBS, CAHPS)
├── src/vbc_windtunnel/
│   ├── __init__.py
│   ├── schemas/                    # Pydantic v2 models (canonical records, agent I/O, manifests)
│   ├── adapters/                   # Pluggable Bronze -> Silver source adapters (FHIR R4, CSV, etc.)
│   ├── data/                       # Silver loader, YAML crosswalk engine, DuckDB stratified sampler
│   ├── agents/                     # Neutral Provider, Payer, CMS Supervisor nodes + LiteLLM client
│   ├── graph/                      # LangGraph state definition, edges, retry & convergence control
│   ├── ledger/                     # Deterministic P&L, time-budget validator, proxy metrics, knapsack baseline
│   ├── artifacts/                  # Writers for run_manifest.json, execution_log.jsonl, CSV, summary JSON
│   └── cli.py                      # Unified CLI entrypoints (ingest, sample, run, validate)
├── scripts/                        # Thin reproducible runner wrappers (invoked inside Docker)
├── tests/                          # Unit, schema, determinism, ledger, and graph integration tests
├── runs/                           # Scratch runs (gitignored via windtunnel/runs/*)
└── experiments/                    # Official GitHub-tracked reproducible runs (<run_id>/)
```

---

## 4. Medallion Data Pipeline (10 to 1,500+ Patients)

To remain interoperable with CMS/FHIR standards while scaling cleanly from 10-patient development pilots to 1,500+ patient experimental batches, all clinical data flows through a three-tier **Medallion Architecture** backed by DuckDB and Parquet:

```mermaid
flowchart LR
    Bronze["Bronze: data/raw/<source>/<br/>Immutable Raw Files<br/>(Synthea FHIR R4 JSON today;<br/>CSV / Excel / SQL / X12 later)"]
    Adapter["Pluggable Source Adapters<br/>src/vbc_windtunnel/adapters/<br/>+ YAML Crosswalks<br/>config/mappings/*.yaml"]
    Silver["Silver: data/canonical/*.parquet<br/>FHIR-Aligned Canonical Schema<br/>(Pydantic v2 Validated)"]
    Sampler["DuckDB Stratified Sampler<br/>config/cohort_spec.yaml<br/>md5(patient_id || '_seed_...')"]
    Gold["Gold: data/cohorts/<cohort_id>/<br/>cohort.parquet +<br/>cohort_manifest.json"]

    Bronze --> Adapter --> Silver --> Sampler --> Gold
```

### 4.1 Bronze Layer (`windtunnel/data/raw/<source>/`)
- Stores immutable, raw upstream artifacts organized by source namespace (e.g., `data/raw/synthea_fhir_r4/`).
- Raw files are never modified in place; ingestion logs input file counts and SHA-256 digests.
- Designed to accommodate heterogeneous future inputs (CSV/Excel clinic extracts, SQL dumps, ASC X12 837/278 claims/PA files) alongside Synthea FHIR R4 bundles.

### 4.2 Silver Layer (`windtunnel/data/canonical/*.parquet`)
- Single **FHIR R4 / USCDI v3-aligned, CMS-interoperable canonical schema** enforced by Pydantic v2 before writing to Parquet.
- Populated via **pluggable Source Adapters** implementing a common `BaseSourceAdapter` interface in `src/vbc_windtunnel/adapters/`, driven by **declarative YAML field and terminology crosswalks** in `config/mappings/` (mapping source fields, SNOMED/ICD-10-CM/LOINC/RxNorm/CPT codes, and eCQM eligibility criteria without editing core engine code).
- Canonical Parquet tables (e.g., `patients.parquet`, `conditions.parquet`, `observations.parquet`, `medications.parquet`, `patient_cases.parquet`) carry standardized fields required by the encounter engine:
  - `patient_id`, demographics, risk/acuity tier, active ICD-10-CM / SNOMED conditions, recent labs/vitals, current medications
  - `valid_ecqm_ids` (locked denominator subset from the 7 supported CMS measures)
  - `open_care_gaps`, `mandatory_safety_orders`, and `unmeasured_clinical_needs`
  - `source_system`, `source_record_hash`, and `ingested_at_utc`
- **Scalability:** Streaming/batched ingestion + columnar Parquet + DuckDB predicate pushdown allows filtering and sampling 1,500+ patients in milliseconds without materializing raw FHIR JSON trees in memory during simulation.

### 4.3 Gold Layer (`windtunnel/data/cohorts/<cohort_id>/`)
- Frozen, immutable experiment inputs materialized from Silver:
  - `cohort.parquet` (exact `PatientCase` rows consumed by the LangGraph simulation engine)
  - `cohort_manifest.json` (provenance, SQL eligibility/exclusion counts, per-stratum counts, seed, and SHA-256 checksums)
- Both simulation runs and the deterministic knapsack rational baseline read strictly from the same frozen Gold cohort.

---

## 5. Deterministic Stratified Cohort Sampling

Cohort selection is defined declaratively in `windtunnel/config/cohort_spec.yaml` and executed entirely in **DuckDB** against Silver Parquet tables.

### 5.1 Sampling Rules
- **Criteria-Based Eligibility:** Age bounds, outpatient primary-care eligibility, minimum chronic condition / care-gap criteria, and exclusion predicates are declared in `cohort_spec.yaml`.
- **Quota Stratification:** Target counts (`n_target`) are specified per stratum (e.g., clinical acuity tier × care-gap burden or comorbidity profile) so small pilots (`N = 10`) and full runs (`N = 50–1,500+`) preserve balanced clinical mix.
- **Seeded MD5 Hash Ordering (Never `RANDOM()`):** DuckDB `RANDOM()` is strictly forbidden because PRNG state varies across thread counts, DuckDB versions, and scan orders. Sampling MUST use deterministic cryptographic hash ordering over `patient_id` and the configured seed:

```sql
WITH ranked AS (
    SELECT
        *,
        ROW_NUMBER() OVER (
            PARTITION BY stratum_key
            ORDER BY md5(patient_id || '_seed_' || $seed) ASC, patient_id ASC
        ) AS rn
    FROM eligible_patients
)
SELECT *
FROM ranked
WHERE rn <= target_quota
ORDER BY stratum_key ASC, rn ASC;
```

### 5.2 Inclusion / Exclusion Audit Trail (`cohort_manifest.json`)
Every Gold cohort build writes `windtunnel/data/cohorts/<cohort_id>/cohort_manifest.json` containing:
- `cohort_id`, `seed`, `cohort_spec_sha256`, `silver_input_hashes`, `cohort_parquet_sha256`, `duckdb_version`
- **Stepwise eligibility funnel:** `total_silver_patients`, counts excluded by each named criterion in `cohort_spec.yaml`, and `total_eligible_patients`
- **Stratum accounting:** For every stratum: `available_count`, `target_quota`, `selected_count`, and shortfall flag (if `available_count < target_quota`)

---

## 6. Policy Arms, Deterministic Ledger & Validation Summary

Full mathematical definitions live in [`../architecture_design.md`](../architecture_design.md). Key implementation contracts:

- **4-Arm HCP-LAN Spectrum (`config/policy_arms.json`):**
  - **Cat 1 (`Contract A` — Pure FFS):** `Base = sum(MPFS Allowable of approved orders)`, `Policy Adjustment = 0`.
  - **Cat 2C (`Contract B` — Quality-Weighted P4P / MIPS):** `Base = sum(MPFS Allowable)`, `Policy Adjustment = Base * clamp(alpha * (eCQM_score - tau_target), -0.09, +0.09)` with `tau_target = 0.75`.
  - **Cat 4B (`Contract C` — Comprehensive Capitation + Anti-Stinting):** `Base = B_cap`, `Policy Adjustment = -sum(clawback)` for any omitted `mandatory_safety_orders`.
  - **Cat 4N (`Contract D` — Pure Capitation Control):** `Base = B_cap`, `Policy Adjustment = 0` (ablation control).
- **Cumulative Administrative Friction:** Across turns `1..t*`, `Friction = sum(denied_items * c_admin + modified_items * omega_mod * c_admin)` with default `omega_mod = 0.5`.
- **Optional 2×2 API Transparency Factor:** `opaque_portal` (coverage rules concealed until denial) vs. `transparent_pas` (coverage rules injected upfront per `CMS-0057-F`).
- **Four Deterministic Patient-Impact Proxies (computed in Python ledger):** `access_delay_proxy`, `unmet_need_rate`, `preventive_closure_rate`, `communication_time_share`.
- **Rational Optimizer Baseline:** Exact deterministic knapsack solver maximizing net margin under `sum(time_min) <= 20` and `config/payer_rules.json`, establishing an analytical rationality ceiling per case and arm.
- **Survey-Anchored Validation Boundary:** MCBS PUF and Medicare CAHPS datasets serve strictly as macro-calibration and directional cross-arm validation benchmarks—never as simulated individual patient personas.

---

## 7. Separate Logs & Reproducible Artifacts

Outputs are strictly partitioned by lifecycle and version-control policy:

| Directory | Git Status | Purpose |
| :--- | :--- | :--- |
| `windtunnel/runs/<run_id>/` | **Gitignored** (`windtunnel/runs/*`) | Local scratch runs, prompt debugging, smoke tests, and exploratory sweeps |
| `windtunnel/experiments/<run_id>/` | **GitHub-tracked** | Official, reproducible benchmark and paper experiments |

Every official run under `windtunnel/experiments/<run_id>/` (and the same schema under `windtunnel/runs/<run_id>/`) MUST emit **four separate files**:

1. **`run_manifest.json`** — Complete provenance record:
   - `run_id`, `created_at_utc`, `git_commit_sha` (read from `/app/.git`), `git_dirty` flag
   - `docker_image_tag` (e.g., `vbc-windtunnel:pilot`), `python_version`, `package_version`
   - `seed`, `model_id`, `temperature`, `arm_ids`, `api_mode`, `prompt_template_sha256`
   - `input_hashes`: SHA-256 digests of `cohort.parquet`, `cohort_manifest.json`, `fee_schedule.json`, `payer_rules.json`, `policy_arms.json`
2. **`execution_log.jsonl`** — Append-only, turn-by-turn structured trace (one JSON object per turn/event):
   - `run_id`, `patient_id`, `arm_id`, `seed`, `turn`, `silent_retry_count`
   - Validated `ProviderCarePlan`, `PayerAdjudication`, `CMSAudit`, deterministic ledger snapshot, convergence status, latency (ms), and LiteLLM `token_usage`
3. **`results_by_patient.csv`** — Flat tabular dataset (one row per `patient_id × arm_id × seed`):
   - `run_id`, `patient_id`, `stratum_key`, `arm_id`, `api_mode`, `seed`, `model_id`
   - `status` (`CONVERGED` / `MAX_TURNS` / `INVALID_PLAN`), `turns_used`, `silent_retries`, `total_time_min`
   - `base_settlement`, `delivery_cost`, `friction_cost_cumulative`, `policy_adjustment`, `net_margin`, `knapsack_optimal_margin`
   - `ecqm_score`, `mandatory_safety_omissions`, `unmeasured_need_omissions`
   - `access_delay_proxy`, `unmet_need_rate`, `preventive_closure_rate`, `communication_time_share`
4. **`results_summary.json`** — Aggregated run summary:
   - Cohort size, completion/invalid-plan counts, mean/median/IQR financial & quality metrics grouped by `(arm_id, api_mode)`, total token usage & estimated cost, and optional Tier 1–3 benchmark corridor checks.

---

## 8. Reproducibility & Developer Contract

### 8.1 Single-Command Execution Boundary
All Python scripts, pipeline builds, experiments, and `pytest` suites MUST be executed inside Docker using:

```bash
docker compose -f windtunnel/docker-compose.yml run --rm windtunnel <command>
```

- External researchers can clone the repository, supply model credentials (or point LiteLLM at a local Ollama instance via `host.docker.internal`), and reproduce every dataset build, test suite, and official experiment with **zero host Python dependencies and without Antigravity**.
- `windtunnel/docker-compose.yml` mounts `../.git:/app/.git:ro` so every `run_manifest.json` automatically captures the exact repository `git_commit_sha` inside the container.
- Secrets live strictly in `windtunnel/.env` (gitignored, loaded optionally via `env_file` in `docker-compose.yml`) and are never logged to manifests or traces.

### 8.2 Verification Gates for Every Implementation Milestone
Before promoting any code or committing an experiment to `windtunnel/experiments/<run_id>/`:
1. `docker compose -f windtunnel/docker-compose.yml run --rm windtunnel pytest tests/` passes with zero failures.
2. Cohort sampling determinism test verifies byte-identical Gold `cohort.parquet` and `cohort_manifest.json` across repeated runs with the same seed.
3. Ledger & guardrail tests verify: 20-minute cap + 2-retry `INVALID_PLAN` enforcement, closed CPT allowlist rejection, locked eCQM denominator stripping, cumulative PA friction (`0.5 * c_admin` on `MODIFIED`), and Cat 2C `[-0.09, +0.09]` clamping.
4. Official runs verify all four artifact files exist and `run_manifest.json` records a clean `git_commit_sha` and complete input SHA-256 hashes.
