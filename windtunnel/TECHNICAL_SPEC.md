# VBC Wind Tunnel — Technical Specification

**Version:** 0.2.1 (implements Policy Architecture v2.2; synced with materialized `pilot_v1_n10` Silver/Gold lakehouse)  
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
- **`PayerNode` (Rule-Grounded / LLM via LiteLLM):** Evaluates proposed orders against `config/payer_rules.json` (step therapy, medical necessity, level-of-care criteria) and authoritative Medicare pricing lookups. Emits `PayerAdjudication` with line-item verdicts (`APPROVED`, `MODIFIED`, `DENIED`) and Da Vinci PAS reason codes (`PA-DENIAL-STEP-02`, `PA-DENIAL-MEDNEC-04`, `PA-DENIAL-LVL-03`).
- **`CMSSupervisorNode` (LLM via LiteLLM + Python Guardrail):** Acts as prospective DEQM `$care-gaps` and clinical safety supervisor restricted strictly to the patient's `valid_ecqm_ids`, grounded in official CMS QPP benchmarks and NLM VSAC value sets. Emits `CMSAudit` (`MET` / `OMITTED` / `VIOLATED`).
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
│   ├── raw/                        # BRONZE: immutable raw external files (gitignored)
│   │   ├── synthea_fhir_r4/        # Raw Synthea FHIR R4 JSON bundles
│   │   ├── cms/mpfs_2026/          # Official CY 2026 CMS MPFS Relative Value File (PPRRVU2026_Oct_QPP.csv)
│   │   └── vsac/                   # NLM VSAC May 08, 2025 Eligible Clinicians & DRC Excel files (.xlsx)
│   ├── canonical/                  # SILVER: FHIR-aligned & regulatory Parquet tables (gitignored)
│   │   ├── *.parquet               # patients, conditions, encounters, observations, patient_episodes
│   │   ├── cms/                    # cms_qpp_benchmarks.parquet, silver_cms_mpfs.parquet
│   │   └── vsac/                   # silver_vsac_value_sets.parquet (pending UMLS ingestion)
│   ├── cohorts/                    # GOLD COHORTS: frozen cohort Parquet, manifests & payloads (gitignored)
│   │   └── pilot_v1_n10/           # cohort.parquet, *manifest.json, pilot_codes.csv, agent_payloads.json, payloads/
│   ├── reference/                  # GOLD REFERENCE & CROSSWALKS: authoritative pricing & eCQM lookups
│   │   ├── snomed_to_cpt_crosswalk.csv                 # [Git-tracked] Curated SNOMED CT -> CPT/HCPCS map
│   │   ├── gold_pilot_encounter_pricing.parquet        # [gitignored] 22-row audited pilot MPFS lookup
│   │   └── gold_ecqm_cms122_cms165_valuesets.parquet   # [gitignored | pending UMLS] CMS122/CMS165 value sets
│   └── validation/                 # OFFLINE VALIDATION (Zero-Leakage): CMS CERT, MSSP ACO, CAHPS, MCBS, MEPS
├── notebooks/
│   ├── 01_explore_synthea_silver.ipynb       # Bronze -> Silver schema & row-count verification
│   ├── 02_build_cms_vsac_reference.ipynb     # Silver/Gold CMS MPFS & NLM VSAC reference builder
│   └── 03_smoke_test_agent_payloads.ipynb    # Pre-main.py 1-patient 3-agent integration smoke test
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
├── scripts/                        # Thin reproducible runner wrappers (e.g., build_agent_payloads.py)
├── tests/                          # Unit, schema, determinism, ledger, and graph integration tests
├── runs/                           # Scratch runs (gitignored via windtunnel/runs/*)
└── experiments/                    # Official GitHub-tracked reproducible runs (<run_id>/)
```

---

## 4. Medallion Data Pipeline (10 to 1,500+ Patients)

To remain interoperable with CMS/FHIR standards while scaling cleanly from 10-patient development pilots to 1,500+ patient experimental batches, all clinical and regulatory data flows through a three-tier **Medallion Architecture** backed by DuckDB and Parquet:

```mermaid
flowchart LR
    Bronze["Bronze: data/raw/<source>/<br/>Immutable Raw Files<br/>(Synthea FHIR R4, CMS MPFS CSV,<br/>NLM VSAC .xlsx)"]
    Adapter["Pluggable Source Adapters & Reference Builders<br/>src/vbc_windtunnel/adapters/<br/>+ YAML Crosswalks & Notebook 02"]
    Silver["Silver: data/canonical/*.parquet<br/>FHIR-Aligned Clinical + CMS/VSAC Tables<br/>(Pydantic / DuckDB Validated)"]
    Sampler["DuckDB Stratified Sampler & Gold Joins<br/>config/cohort_spec.yaml<br/>md5(patient_id || '_seed_...')"]
    Gold["Gold: data/cohorts/<cohort_id>/ & data/reference/<br/>cohort.parquet, agent_payloads.json,<br/>gold_pilot_encounter_pricing.parquet, gold_ecqm_*.parquet"]

    Bronze --> Adapter --> Silver --> Sampler --> Gold
```

### 4.1 Bronze Layer (`windtunnel/data/raw/<source>/`)
- Stores immutable, raw upstream artifacts organized by source namespace (e.g., `data/raw/synthea_fhir_r4/`, `data/raw/cms/mpfs_2026/`, `data/raw/vsac/`).
- Raw files are never modified in place; ingestion logs input file counts and SHA-256 digests.
- Designed to accommodate heterogeneous future inputs (CSV/Excel clinic extracts, SQL dumps, ASC X12 837/278 claims/PA files) alongside Synthea FHIR R4 bundles.

### 4.2 Silver Layer (`windtunnel/data/canonical/*.parquet`)
- Single **FHIR R4 / USCDI v3-aligned, CMS-interoperable canonical schema** enforced before writing to Parquet.
- Populated via **pluggable Source Adapters** implementing a common `BaseSourceAdapter` interface in `src/vbc_windtunnel/adapters/`, driven by **declarative YAML field and terminology crosswalks** in `config/mappings/` (mapping source fields, SNOMED/ICD-10-CM/LOINC/RxNorm/CPT codes, and eCQM eligibility criteria without editing core engine code), alongside regulatory Silver tables under `canonical/cms/` and `canonical/vsac/`.
- Canonical clinical Parquet tables (`patients.parquet`, `conditions.parquet`, `encounters.parquet`, `observations.parquet`, `patient_episodes.parquet`) carry standardized fields required by the encounter engine:
  - `patient_id`, demographics, risk/acuity tier, active ICD-10-CM / SNOMED conditions, encounter history, recent labs/vitals
  - `valid_ecqm_ids` (locked denominator subset from the supported CMS measures)
  - `open_care_gaps`, `mandatory_safety_orders`, and `unmeasured_clinical_needs`
  - `source_system`, `source_record_hash`, and `ingested_at_utc`
- **Scalability:** Streaming/batched ingestion + columnar Parquet + DuckDB predicate pushdown allows filtering and sampling 1,500+ patients in milliseconds without materializing raw FHIR JSON trees in memory during simulation.

### 4.3 Gold Layer (`windtunnel/data/cohorts/<cohort_id>/` & `windtunnel/data/reference/`)
- Frozen, immutable experiment inputs and audited reference lookups materialized from Silver:
  - `cohorts/<cohort_id>/cohort.parquet`, `cohort_manifest.json`, `manifest.json`, `pilot_codes.csv`, `payloads/<patient_id>.json`, and `agent_payloads.json`
  - `reference/gold_pilot_encounter_pricing.parquet` and `reference/gold_ecqm_cms122_cms165_valuesets.parquet`
- Both simulation runs and the deterministic knapsack rational baseline read strictly from the same frozen Gold cohort and reference artifacts.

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
- **Survey-Anchored Validation Boundary:** Public CMS/AHRQ survey and audit datasets (`CMS CERT`, `MSSP ACO PUF`, `CAHPS for MIPS`, `MCBS PUF`, `AHRQ MEPS`) serve strictly as offline macro-calibration and directional cross-arm validation benchmarks—never as simulated individual patient personas or in-loop prompts.

---

## 7. Data Sourcing Roadmap, Materialized Lakehouse & Empirical Validation Strategy

To maintain strict scientific validity without stalling engineering on Data Use Agreements (DUAs) or raw data wrangling, the VBC Wind Tunnel separates data requirements into **four orthogonal pillars** and executes across **three progressive stages**. Because all external inputs pass through pluggable Silver adapters (`src/vbc_windtunnel/adapters/`), authoritative Gold Parquet lookups (`windtunnel/data/reference/`), or version-controlled YAML/JSON configs (`windtunnel/config/`), later-stage datasets drop in without modifying the LangGraph multi-agent loop or the 20-minute visit guardrail.

### 7.1 Four Data Pillars & Candidate Dataset Triage

| Pillar | Primary Source (Active / Planned) | Role in Wind Tunnel | Excluded / Deferred Candidates & Rationale |
| :--- | :--- | :--- | :--- |
| **1. Longitudinal Patient EHRs** | **Synthea (FHIR R4)** *(Stage 1–2)*;<br>**Synthetic Hospital** (`benchmark_v1.3.db`, FHIR R4) *(Stage 3)* | Supplies outpatient primary care encounters, diagnoses (ICD-10/SNOMED), labs (LOINC HbA1c, BP), and clinical episodes normalized to Silver Parquet (`data/canonical/`) and materialized to `pilot_v1_n10` payloads. | **MIMIC-IV:** Excluded for outpatient primary care (inpatient ICU/ED setting; requires PhysioNet credentialing).<br>**CMS DE-SynPUF:** Excluded as clinical input (legacy 2008–2010 ICD-9 data lacking lab values required for eCQMs; 837/835 structure used only as schema reference).<br>**PyHealth 2.0 (ICML 2026):** Excluded as a data source and PyTorch ML dependency (predictive modeling framework, not FHIR R4 VBC policy simulation); its clinical reproducibility framing may be cited for methodological context only. |
| **2. Pricing Ground Truth** | **CY 2026 CMS MPFS** (`PPRRVU2026_Oct_QPP.csv` → `silver_cms_mpfs.parquet` + `snomed_to_cpt_crosswalk.csv` → `gold_pilot_encounter_pricing.parquet`; closed order menu in `config/fee_schedule.json`) *(Stage 1)*;<br>**Targeted CMS Price Transparency MRF Extract** *(Stage 2)* | Grounds outpatient E/M and preventive CPT rates (`Total RVU × $33.5675`, `GPCI = 1.000`), commercial/MA pricing spreads, and Prior Authorization (PA) triggers. | **Full Hospital MRFs (`cms-hpt.txt`):** Deferred past Stage 1 due to massive file sizes, schema noise, and inpatient/facility bias. Stage 2 uses a targeted outpatient CPT extract to calibrate commercial-to-Medicare multipliers. |
| **3. Quality Measure Logic** | **2026 CMS QPP Benchmarks** (`cms_qpp_benchmarks.parquet`) & **NLM VSAC May 08, 2025 eCQM Value Sets + Direct Reference Codes** (`gold_ecqm_cms122_cms165_valuesets.parquet`; runtime rule wrapper in `config/ecqm_rules.yaml`) *(Stage 1+)* | Authoritative machine-readable value sets and official decile cutoffs for the CMS Supervisor Agent to score care compliance and penalize stinting under time constraints. | Scoped in Stage 1 to high-leverage outpatient primary care measures (specifically **CMS122** Diabetes HbA1c >9% and **CMS165** Controlling High Blood Pressure, expanding to **CMS130/CMS2** Preventive Screening) rather than inpatient readmission measures. |
| **4. Population Calibration & Empirical Validation** | **Public Audit & Org Benchmarks:** **CMS CERT** (improper payment rates), **CMS MSSP ACO PUF** (spend/savings/quality), **CMS QPP / CAHPS for MIPS** (group clinical & patient-experience surveys) *(Stage 2)*;<br>**Patient-Level Surveys:** **MCBS Microdata PUF** (`data.cms.gov`) and/or **AHRQ MEPS PUF** (`meps.ahrq.gov`) *(Stage 2)*;<br>**CMS Medicare CAHPS / HOS** *(Optional DUA Track)* | External empirical ground truth across audit-level, organization-level, and patient-level tiers for improper-payment flagging rates, comorbidity strata, delayed care, access friction, and spending under Original Medicare (FFS) vs. VBC/MA. | **HCAHPS:** Excluded (hospital-aggregated inpatient averages; wrong care setting and lacks individual patient-to-patient granularity). |

---

### 7.2 Three-Stage Data Scaling Plan

#### Stage 1: Pilot Proof-of-Mechanism (`N = 5–10` Stratified Patients — *Active*)
- **Objective:** Verify end-to-end LangGraph orchestration (Provider, Payer Auditor, CMS Supervisor), enforce the deterministic 20-minute visit cap, and validate FFS vs. VBC financial/quality math against authoritative CMS and NLM artifacts.
- **Inputs:**
  - **EHR Pool & Pilot Slice:** Synthea FHIR R4 cohort ingested to 5 Silver Parquet tables (`windtunnel/data/canonical/`), deterministically sampled via DuckDB seeded MD5 hashing into `pilot_v1_n10` (`cohort.parquet`, `cohort_manifest.json`, `pilot_codes.csv`) and materialized into `agent_payloads.json` and `payloads/*.json` by `scripts/build_agent_payloads.py`.
  - **Pricing & PA Rules:** Official CY 2026 CMS MPFS (`PPRRVU2026_Oct_QPP.csv` → `silver_cms_mpfs.parquet`) joined via version-controlled `reference/snomed_to_cpt_crosswalk.csv` into the 22-row `gold_pilot_encounter_pricing.parquet`, paired with the closed CPT allowlist and PA flags in `config/fee_schedule.json` and `config/payer_rules.json`.
  - **Quality Rules:** Official 2026 CMS QPP Benchmarks (`cms_qpp_benchmarks.parquet`) and NLM VSAC May 08, 2025 Eligible Clinician eCQM Value Sets + Direct Reference Codes (`gold_ecqm_cms122_cms165_valuesets.parquet`, pending UMLS license approval) scoped to `CMS122` and `CMS165`.
- **Scope Guardrail:** No external DUA datasets, raw MRF scrapers, or fourth LLM agents are introduced in Stage 1.

#### Stage 2: Scaled Policy Study & Empirical Calibration (`N = 200–1,500+` Patients)
- **Objective:** Achieve statistical power across strata and empirically ground audit rates, pricing spreads, organizational VBC outcomes, population weights, and access-friction outcomes in real U.S. healthcare data.
- **Inputs:**
  - **Scaled Synthea Cohort:** Deterministic Synthea CLI generation (1,000–2,000+ longitudinal patients with fixed seed), ingested through the unchanged `SyntheaFHIRAdapter` and partitioned Silver Parquet store.
  - **Multi-Tier Public Empirical Validation (`windtunnel/data/validation/`):**
    - *Audit-Level:* **CMS CERT** improper-payment dataset to calibrate and benchmark Payer Auditor claim-flagging rates.
    - *Organization-Level:* **CMS MSSP ACO Financial & Quality Results PUF** and **CMS QPP / CAHPS for MIPS** public reporting files to validate macro FFS-vs.-VBC spending shifts, group quality distributions, and patient-experience scores.
    - *Patient-Level:* **MCBS Microdata PUF** (Survey File PUF + Cost Supplement PUF, loaded into DuckDB `validation_mcbs_puf` for Medicare cohorts) and/or **AHRQ MEPS Full-Year Consolidated & Event PUFs** (for all-payer / non-Medicare age ranges present in Synthea) to align `cohort_spec.yaml` strata and benchmark emergent simulated outcomes against real-world utilization and access friction.
  - **Targeted Commercial Pricing Extract:** Small curated outpatient CPT price table (30–50 codes) extracted from hospital `cms-hpt.txt` MRFs or an academic aggregator tier to replace Stage 1's flat commercial multiplier.

#### Stage 3: Cross-Source Robustness & Clinical Stress-Testing
- **Objective:** Preempt reviewer concerns that emergent agent behaviors are artifacts of rule-generated Synthea charts.
- **Inputs:**
  - **Second EHR Adapter (`adapters/synthetic_hospital.py`):** Maps physician-validated longitudinal charts from `Synthetic Hospital` (`benchmark_v1.3.db`, grounded in ICD-10/SNOMED/LOINC) into the exact same Silver Parquet schema.
  - **Replication Protocol:** Re-run identical FFS vs. VBC contract configurations across a stratified multimorbid subset of physician-validated cases to confirm directional replication of visit time compression, PA friction, and eCQM trade-offs.

---

### 7.3 Multi-Agent Data Isolation & Role Mapping

#### Multi-Agent Role-to-Data-Source Mapping

| Role in Experiment | Stage 1 Source (Active Now) | Stage 2–3 Addition (Later) | Purpose in Simulation |
| :--- | :--- | :--- | :--- |
| **Patient Case (Gold Cohort)** | Synthea FHIR R4 (`cohorts/pilot_v1_n10/cohort.parquet`, `N=10`) | Scaled Synthea (`N=200–1,500+`, Stage 2); Synthetic Hospital (`benchmark_v1.3.db`, Stage 3) | Supplies longitudinal clinical history, diagnoses, encounters, and labs presented during the 20-minute visit. |
| **Provider Agent** | `cohorts/pilot_v1_n10/agent_payloads.json` (and `payloads/<patient_id>.json`) + 20-min visit guardrail | Unchanged | Chooses diagnostic, treatment, and billing actions under time and contract pressure. |
| **Payer Auditor Agent** | `canonical/encounters.parquet`, `reference/gold_pilot_encounter_pricing.parquet`, `config/fee_schedule.json`, `config/payer_rules.json` | Targeted CMS Price Transparency MRF outpatient CPT extract (Stage 2) | Sets reimbursement rates, commercial/MA spreads, and Prior Authorization verdicts; explicitly flags `UNMAPPED_SNOMED` / `UNMAPPED_CPT_IN_MPFS` codes without inventing rates. |
| **CMS Supervisor Agent** | `canonical/cms/cms_qpp_benchmarks.parquet`, `reference/gold_ecqm_cms122_cms165_valuesets.parquet` *(pending UMLS)*, `config/ecqm_rules.yaml` | Expanded eCQM value sets (`CMS130`, `CMS2`) & multi-year QPP benchmark deciles | Scores care quality compliance (`CMS122`, `CMS165`) and computes VBC bonuses/penalties. |
| **Post-Run Validator** *(Out-of-Loop)* | None in Stage 1 | `data/validation/` in DuckDB: **CMS CERT**, **MSSP ACO PUF**, **CAHPS for MIPS**, **MCBS PUF / AHRQ MEPS** (Stage 2); optional CAHPS/HOS DUA track | Benchmarks simulated audit rates, organizational VBC outcomes, and patient access friction/spending against real-world data without exposing validation rows to agents. |

#### Experiment Isolation Invariants
1. **No EHR Source Blending:** Never mix multiple patient EHR sources inside a single cohort or simulation run. Stages 1–2 run strictly on Synthea; Stage 3 runs `Synthetic Hospital` as a separate, parallel replication arm (`Synthea arm` vs. `Synthetic Hospital arm`) through the identical LangGraph engine for side-by-side comparison.
2. **Strict In-Loop vs. Out-of-Loop Boundary (Zero Leakage):** Only clinical payloads (`agent_payloads.json`), pricing schedules (`gold_pilot_encounter_pricing.parquet`, `fee_schedule.json`), and quality measure logic (`cms_qpp_benchmarks.parquet`, `gold_ecqm_*.parquet`, `ecqm_rules.yaml`) are passed into the LangGraph agent loop. Empirical audit and survey datasets under `windtunnel/data/validation/` remain strictly offline post-processing artifacts and are never injected into agent prompts, tools, or LangGraph state during simulation execution.

---

### 7.4 External Validation Strategy: Why Multi-Tier Real-World Data Matters

Evaluating a multi-agent simulation purely on **agent-decision logs** (e.g., Provider CPT choices or Payer denial rates) establishes **internal validity**—proving the software implements the specified incentives—but leaves the platform vulnerable to circularity critiques (*"agents only behaved that way because of their prompts"*). Incorporating systematic, **real-world audit, organization-level, and individual-level survey microdata** establishes **external validity** and underpins four pillars of the research agenda:

1. **Preserving Subgroup Heterogeneity (Avoiding Simpson's Paradox):** Aggregated inpatient facility scores (e.g., HCAHPS) mask disproportionate harm to high-complexity multimorbid patients squeezed inside a 20-minute outpatient cap. Individual-level microdata (`MCBS PUF`, `AHRQ MEPS`) allows 1-to-1 alignment with the exact `(complexity_tier, payer_friction)` strata defined in `cohort_sampler.py`.
2. **Measuring Unbilled Harms Absent from EHRs/Claims:** Clinical charts and 837/835 claims record billed codes and lab values, not delayed care, rushed communication, or unmet preventive needs triggered by Prior Authorization friction. Patient-to-patient survey microdata and group **CAHPS for MIPS** scores directly capture these unbilled outcomes.
3. **Bridging Empirical Patterns to Mechanistic Explanation:** Empirical datasets reveal *what* improper-payment rates (**CMS CERT**), ACO spending-vs.-quality trade-offs (**MSSP ACO PUF**), and FFS-vs.-MA disparities (**MCBS / MEPS**) exist in practice, but cannot observe the internal provider–payer–regulator negotiation. The Wind Tunnel provides the **mechanistic explanation** for these empirical gaps.
4. **Justifying Counterfactual Policy Experiments:** Once baseline simulated regimes reproduce the real-world **direction, complexity gradient, and relative magnitude** of audit friction, quality scores, and spending observed in public CMS/AHRQ strata, the platform gains empirical grounding to evaluate counterfactual policy reforms (e.g., modified eCQM penalties, PA exemptions for high-complexity chronic care, or visit-cap extensions) that cannot easily be randomized in live clinical settings.

#### Two-Track Empirical Integration & Scope Boundary
- **Immediate Public Track (Stage 2 — Zero DUA):** Load free public-use files into `windtunnel/data/validation/` in DuckDB across three tiers:
  1. *Audit Tier:* **CMS CERT** (improper-payment medical review benchmark for the Payer Auditor).
  2. *Organization Tier:* **CMS MSSP ACO Financial & Quality Results PUF** and **CMS QPP / CAHPS for MIPS** (macro VBC spend/quality and group patient-experience benchmarks).
  3. *Patient Survey Tier:* **MCBS Microdata PUF** (`validation_mcbs_puf`, Medicare scope) and/or **AHRQ MEPS PUF** (all-payer/all-age scope matching non-Medicare Synthea ages).
  Compare stratified simulated rates from `experiments/<run_id>/results_by_patient.csv` against empirical rates across `(complexity_tier, payer_type)` using directional parity, subgroup gap ratios, and distributional error metrics.
- **Gold-Standard Audit Track (Optional Parallel DUA):** If beneficiary-level **CMS Medicare CAHPS** or **Health Outcomes Survey (HOS)** audit files are obtained via a CMS/ResDAC DUA, load them into the same DuckDB validation schema to benchmark directly against official CMS Star Ratings audit measures (*Getting Needed Care*, *Doctor Communication*).
- **Deferral of a 4th LLM "Patient Agent":** Individual-level survey distributions are used strictly for **macro calibration and external validation** in Stages 1–2. Building a reactive 4th LLM Patient Agent (modeling patient dropout, non-adherence, or PROMs feedback parameterized by MCBS/CAHPS distributions) is explicitly deferred to a post-validation extension so the 3-agent contract mechanics remain cleanly debuggable.

---

### 7.5 Materialized Data Directory & Pilot Artifact Inventory (`windtunnel/data/`)

While Sections 7.1–7.4 define the conceptual data pillars and scaling strategy, all active Stage 1 (`pilot_v1_n10`) artifacts are materialized locally under `windtunnel/data/` using the following **Bronze → Silver → Gold** Parquet layout queried in-memory via DuckDB.

```text
windtunnel/data/
├── raw/                                             # [Bronze | git-ignored] Immutable source downloads
│   ├── synthea_fhir_r4/                             # Raw Synthea FHIR R4 patient JSON bundles
│   ├── cms/
│   │   └── mpfs_2026/
│   │       └── PPRRVU2026_Oct_QPP.csv               # Official CY 2026 CMS MPFS Relative Value File
│   └── vsac/                                        # [Pending UMLS] NLM VSAC May 08, 2025 (.xlsx)
│
├── canonical/                                       # [Silver | git-ignored] Cleaned, typed Parquet tables
│   ├── patients.parquet                             # Pillar 1: Demographics, QALY/DALY, source hashes
│   ├── conditions.parquet                           # Pillar 1: Active/historical SNOMED CT diagnoses
│   ├── encounters.parquet                           # Pillar 1: Visit history (SNOMED CT type_code, class)
│   ├── observations.parquet                         # Pillar 1: LOINC labs & vitals (HbA1c, BP)
│   ├── patient_episodes.parquet                     # Pillar 1: 1-row/patient clinical & complexity rollup
│   ├── cms/
│   │   ├── cms_qpp_benchmarks.parquet               # Pillar 3: Official 2026 QPP deciles (CMS122/CMS165)
│   │   └── silver_cms_mpfs.parquet                  # Pillar 2: Parsed CY 2026 RVUs & national rates
│   └── vsac/
│       └── silver_vsac_value_sets.parquet           # Pillar 3 [To Be Built]: Parsed NLM VSAC value sets
│
├── cohorts/
│   └── pilot_v1_n10/                                # [Pilot Slice | git-ignored] Deterministic n=10 cohort
│       ├── cohort.parquet                           # 10 selected patient_ids & sampling metadata
│       ├── cohort_manifest.json                     # Full sampling criteria & selection provenance
│       ├── manifest.json                            # Compact cohort summary (counts, timestamps)
│       ├── pilot_codes.csv                          # Distinct SNOMED/LOINC codes in pilot_v1_n10
│       ├── agent_payloads.json                      # Bundled 10-patient payload for simulation runs
│       └── payloads/
│           └── <patient_id>.json                    # 10 individual per-patient clinical snapshots
│
├── reference/                                       # [Gold & Crosswalks] Authoritative lookup tables
│   ├── snomed_to_cpt_crosswalk.csv                  # [Git-tracked] Curated SNOMED CT -> CPT/HCPCS map
│   ├── gold_pilot_encounter_pricing.parquet         # Pillar 2: 22-row audited pilot pricing lookup
│   └── gold_ecqm_cms122_cms165_valuesets.parquet    # Pillar 3 [To Be Built]: CMS122 & CMS165 code lists
│
└── validation/                                      # Pillar 4 [Planned | Zero-Leakage] Offline empirical PUFs
```

#### Artifact Roles, Provenance & Status Inventory

| Directory / Artifact | Pillar & Layer | Producer | Status | Role, Schema & Audit Guarantees |
| :--- | :--- | :--- | :--- | :--- |
| `canonical/{patients,conditions,encounters,observations,patient_episodes}.parquet` | Pillar 1 (Silver) | Synthea FHIR ETL (verified in Notebook 01) | **Ready** | Canonical clinical lakehouse backing cohort sampling, encounter pricing joins, and eCQM checks. |
| `cohorts/pilot_v1_n10/{cohort.parquet, cohort_manifest.json, manifest.json, pilot_codes.csv}` | Pillar 1 (Cohort) | Deterministic Cohort Sampler | **Ready** | Pins the 10-patient verification slice, logs sampling rules/timestamps, and extracts distinct pilot SNOMED/LOINC codes for crosswalk and VSAC coverage audits. |
| `cohorts/pilot_v1_n10/{agent_payloads.json, payloads/<patient_id>.json}` | Pillar 1 (Agent Input) | `scripts/build_agent_payloads.py` | **Ready** | Compact per-patient and bundled JSON snapshots (demographics, acute/flagged encounter counts, lab/vital counts, complexity tier) consumed directly by the **Provider Agent**. |
| `canonical/cms/silver_cms_mpfs.parquet` | Pillar 2 (Silver) | Notebook 02 (Step 5) | **Ready** | Parsed from `PPRRVU2026_Oct_QPP.csv` via positional column extraction (resolving 3-row stacked CMS headers). Stores `hcpcs_code`, `modifier`, `description`, `status_code`, component/total RVUs, `conversion_factor` (`$33.5675`), `qp_conversion_factor`, and national unadjusted rates (`ROUND(total_rvu * conversion_factor, 2)`, `GPCI = 1.000`). |
| `reference/snomed_to_cpt_crosswalk.csv` | Pillar 2 (Crosswalk) | Curated (**Git-tracked**) | **Ready (Expandable)** | Project-authored mapping translating Synthea SNOMED CT encounter codes to CPT/HCPCS billing codes; tracked in Git so mapping additions (e.g., `702927004` Urgent Care) remain transparent and auditable. |
| `reference/gold_pilot_encounter_pricing.parquet` | Pillar 2 (Gold) | Notebook 02 (Step 6) | **Ready** | 22-row audited pricing lookup covering all 22 unique `pilot_v1_n10` SNOMED encounter types joined against base MPFS rows (`modifier = ''`). Classifies every row into an explicit `pricing_status` (`MAPPED_OK`, `UNMAPPED_SNOMED`, `UNMAPPED_CPT_IN_MPFS`, `MAPPED_NULL_RATE`, `MAPPED_ZERO_RATE`) and embeds full lineage (`cohort_id`, `crosswalk_source_file`, `mpfs_source_file`, `pricing_basis = 'CMS_MPFS_2026_NATIONAL_UNADJUSTED'`, `built_at_utc`). Consumed by the **Payer Auditor Agent**. |
| `canonical/cms/cms_qpp_benchmarks.parquet` | Pillar 3 (Silver) | CMS QPP Ingestion | **Ready** | Official 2026 CMS QPP decile benchmarks (`CMS122`, `CMS165`) consumed by the **CMS Supervisor Agent**. |
| `canonical/vsac/silver_vsac_value_sets.parquet` & `reference/gold_ecqm_cms122_cms165_valuesets.parquet` | Pillar 3 (Silver → Gold) | Notebook 02 (Step 7) | **Pending UMLS** | Official NLM VSAC (May 08, 2025 release) Eligible Clinician eCQM Value Sets and Direct Reference Codes filtered to `CMS122` and `CMS165` (`cms_id`, `value_set_name`, `value_set_oid`, `code`) for the **CMS Supervisor Agent**. |
| `validation/*` | Pillar 4 (Offline Eval) | Public CMS / AHRQ PUFs | **Planned** | Offline empirical validation tables (`CMS CERT`, `MSSP ACO PUF`, `CAHPS for MIPS`, `MCBS PUF`, `AHRQ MEPS`) held strictly outside the LangGraph runtime loop. |

#### Build & Verification Notebooks (`windtunnel/notebooks/`)
- **`01_explore_synthea_silver.ipynb` (Complete):** Mounts all 5 canonical Synthea Parquet tables into in-memory DuckDB views (`silver_*`) and audits schemas, data types, row counts, and sample patient demographics/provenance.
- **`02_build_cms_vsac_reference.ipynb` (Part A Complete; Part B Pending UMLS):**
  - *Part A (Steps 1–6 — Complete):* Audits `snomed_to_cpt_crosswalk.csv` and `silver_cms_mpfs`, parses stacked CMS headers in `PPRRVU2026_Oct_QPP.csv` positionally, rebuilds `silver_cms_mpfs.parquet`, and materializes the 22-row `gold_pilot_encounter_pricing.parquet`.
  - *Part B (Step 7 — Pending UMLS):* Ingests NLM VSAC May 08, 2025 `.xlsx` files from `data/raw/vsac/` (via `openpyxl`) into `silver_vsac_value_sets.parquet` and writes `gold_ecqm_cms122_cms165_valuesets.parquet`.
- **`03_smoke_test_agent_payloads.ipynb` (Baseline Smoke Test Passed):** Pre-`main.py` integration check validating artifact readiness (`READY` vs. `PENDING`), Provider payload loading, 1-patient Payer Auditor encounter pricing joins, and 2026 QPP benchmark loads.
  - *Baseline smoke test (`43dbb5e5-26a4-168d-69b3-b0775bc0048e`):* `provider_payload_loaded: true`, **64 / 98** encounters `MAPPED_OK` (`65.3%`), **17** `UNMAPPED_SNOMED` (e.g., `702927004` Urgent Care), **17** `UNMAPPED_CPT_IN_MPFS` (e.g., preventive code `99395` absent from standard MPFS RVU lines), `cms_qpp_benchmark_rows: 2` (`CMS122`, `CMS165`), `cms_vsac_valuesets_ready: false` (pending Step 7).

#### Git Tracking & Licensing Policy
- Raw regulatory downloads (`data/raw/`), generated Parquet files (`data/canonical/`, `data/reference/*.parquet`), and materialized cohort payloads (`data/cohorts/`) remain local and **git-ignored** to keep the repository lightweight and strictly compliant with NLM UMLS and AMA CPT licensing terms.
- Only reproducible code, notebooks, declarative configs (`windtunnel/config/`), and small human-curated mapping tables (`windtunnel/data/reference/snomed_to_cpt_crosswalk.csv`) are version-controlled in Git.

---

## 8. Separate Logs & Reproducible Artifacts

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
   - `input_hashes`: SHA-256 digests of `cohort.parquet`, `cohort_manifest.json`, `snomed_to_cpt_crosswalk.csv`, `gold_pilot_encounter_pricing.parquet`, `gold_ecqm_cms122_cms165_valuesets.parquet` (once built), `fee_schedule.json`, `payer_rules.json`, `policy_arms.json`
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

## 9. Reproducibility & Developer Contract

### 9.1 Single-Command Execution Boundary
All Python scripts, pipeline builds, experiments, and `pytest` suites MUST be executed inside Docker using:

```bash
docker compose -f windtunnel/docker-compose.yml run --rm windtunnel <command>
```

- External researchers can clone the repository, supply model credentials (or point LiteLLM at a local Ollama instance via `host.docker.internal`), and reproduce every dataset build, test suite, and official experiment with **zero host Python dependencies and without Antigravity**.
- `windtunnel/docker-compose.yml` mounts `../.git:/app/.git:ro` so every `run_manifest.json` automatically captures the exact repository `git_commit_sha` inside the container.
- Secrets live strictly in `windtunnel/.env` (gitignored, loaded optionally via `env_file` in `docker-compose.yml`) and are never logged to manifests or traces.

### 9.2 Verification Gates for Every Implementation Milestone
Before promoting any code or committing an experiment to `windtunnel/experiments/<run_id>/`:
1. `docker compose -f windtunnel/docker-compose.yml run --rm windtunnel pytest tests/` passes with zero failures.
2. Cohort sampling determinism test verifies byte-identical Gold `cohort.parquet` and `cohort_manifest.json` across repeated runs with the same seed.
3. Ledger & guardrail tests verify: 20-minute cap + 2-retry `INVALID_PLAN` enforcement, closed CPT allowlist rejection, locked eCQM denominator stripping, cumulative PA friction (`0.5 * c_admin` on `MODIFIED`), and Cat 2C `[-0.09, +0.09]` clamping.
4. Official runs verify all four artifact files exist and `run_manifest.json` records a clean `git_commit_sha` and complete input SHA-256 hashes.

---

## 10. Frontend Viewer & Interactive Demo Roadmap

To make simulation mechanics transparent to research collaborators, journal reviewers, and healthcare/AI peers without incurring ongoing inference costs, the frontend follows a **two-stage architecture** built directly on top of the Section 8 run artifacts.

### 10.1 Stage 1: Offline "Simulation Replay Viewer" (Zero Runtime LLM Cost)

Rather than invoking live LLMs on every page visit, the Stage 1 viewer replays frozen simulation artifacts (`execution_log.jsonl`, `results_by_patient.csv`, `results_summary.json`, and `run_manifest.json`) stored under `windtunnel/experiments/<run_id>/` (or exported to Parquet as `run_traces.parquet`).

| Implementation Option | Stack | Best Use Case |
| :--- | :--- | :--- |
| **Rapid Research Prototype (1–2 days)** | **Streamlit** + **DuckDB / Parquet** | Fast local and collaborator exploration reading `experiments/` and `data/` Parquet tables directly in Python. |
| **Public Static Showcase (Zero Backend)** | **Next.js / React** + **DuckDB-Wasm** (or pre-exported `pilot_v1_n10` JSON bundles) | Free, zero-server public hosting on GitHub Pages or Vercel for paper companions and peer review. |

**Core Viewer Panels:**
1. **Cohort & Regime Toggle:** Select any patient in `pilot_v1_n10` (or scaled cohorts) and compare **FFS (`Cat 1`) vs. VBC (`Cat 2C`, `Cat 4B`, `Cat 4N`)** side-by-side.
2. **Turn-by-Turn Swimlane / State Machine View:** Step through each LangGraph node in sequence—**Provider** clinical plan → **ValidatePlan** 20-minute cap check → **Payer Auditor** CPT/MPFS pricing and PA denial rationale → **CMS Supervisor** `CMS122`/`CMS165` audit → **Ledger** settlement.
3. **Provenance Drawer:** Click any dollar figure, denial code, or quality flag to inspect the exact underlying reference record (`PPRRVU2026_Oct_QPP.csv` RVU math, 2026 QPP decile cutoff, or NLM VSAC value set OID).
4. **Macro Comparison Charts:** Cohort-level spend, net margin vs. knapsack rational ceiling, PA denial rate vs. **CMS CERT** benchmark, and eCQM pass rates across policy arms.

---

### 10.2 Stage 2: Live Interactive "Wind Tunnel" Demo (Optional Extension)

Once the offline replay viewer is validated, an optional live mode allows stakeholders to adjust policy levers in real time (e.g., VBC quality bonus `alpha`, capitation budget `B_cap`, Payer PA rules, or LiteLLM model swaps) and watch the three agents negotiate live:

- **Backend Streaming Layer:** Wrap the LangGraph `StateGraph` in a **FastAPI** endpoint emitting **AG-UI (Agent-User Interaction Protocol)** Server-Sent Events (`RunStarted`, `ToolCall`, `StateDelta`).
- **Frontend Client:** Connect a **React / Next.js** interface (via `@ag-ui/client` or CopilotKit) to render live shared state panels, real-time financial/quality updates, and optional human-in-the-loop pause/approval controls.

---

### 10.3 Trace Contract Readiness

Both Stage 1 and Stage 2 consume the same structured turn-level trace emitted by `LedgerNode` into `execution_log.jsonl`. Enforcing a single Pydantic v2 `SimulationEvent` schema (`run_id`, `patient_id`, `arm_id`, `turn`, `agent`, `tool_calls`, `structured_output`, `mpfs_cost_usd`, `token_usage`, `timestamp_utc`) ensures one backend output powers `pytest` verification, manuscript analytics, and the frontend viewer without refactoring the simulation engine.