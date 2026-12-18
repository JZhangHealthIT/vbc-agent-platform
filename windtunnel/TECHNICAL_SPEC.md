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

## 7. Data Sourcing Roadmap & Empirical Validation Strategy

To maintain strict scientific validity without stalling engineering on Data Use Agreements (DUAs) or raw data wrangling, the VBC Wind Tunnel separates data requirements into **four orthogonal pillars** and executes across **three progressive stages**. Because all external inputs pass through pluggable Silver adapters (`src/vbc_windtunnel/adapters/`) or version-controlled YAML/JSON configs (`windtunnel/config/`), later-stage datasets drop in without modifying the LangGraph multi-agent loop or the 20-minute visit guardrail.

### 7.1 Four Data Pillars & Candidate Dataset Triage

| Pillar | Primary Source (Active / Planned) | Role in Wind Tunnel | Excluded / Deferred Candidates & Rationale |
| :--- | :--- | :--- | :--- |
| **1. Longitudinal Patient EHRs** | **Synthea (FHIR R4)** *(Stage 1–2)*;<br>**Synthetic Hospital** (`benchmark_v1.3.db`, FHIR R4) *(Stage 3)* | Supplies outpatient primary care encounters, diagnoses (ICD-10/SNOMED), labs (LOINC HbA1c, BP), and CPTs normalized to Silver Parquet. | **MIMIC-IV:** Excluded for outpatient primary care (inpatient ICU/ED setting; requires PhysioNet credentialing).<br>**CMS DE-SynPUF:** Excluded as clinical input (legacy 2008–2010 ICD-9 data lacking lab values required for eCQMs; 837/835 structure used only as schema reference).<br>**PyHealth 2.0 (ICML 2026):** Excluded as a data source and PyTorch ML dependency (predictive modeling framework, not FHIR R4 VBC policy simulation); its clinical reproducibility framing may be cited for methodological context only. |
| **2. Pricing Ground Truth** | **CMS MPFS** (`config/fee_schedule.json`) *(Stage 1)*;<br>**Targeted CMS Price Transparency MRF Extract** *(Stage 2)* | Grounds outpatient E/M and preventive CPT rates, commercial/MA pricing spreads, and Prior Authorization (PA) triggers. | **Full Hospital MRFs (`cms-hpt.txt`):** Deferred past Stage 1 due to massive file sizes, schema noise, and inpatient/facility bias. Stage 2 uses a targeted outpatient CPT extract to calibrate commercial-to-Medicare multipliers. |
| **3. Quality Measure Logic** | **CMS eCQM Specifications & MIPS Benchmarks** (`config/ecqm_rules.yaml`) *(Stage 1+)* | Machine-readable rules for the CMS Supervisor Agent to score care compliance and penalize stinting under time constraints. | Scoped in Stage 1 to high-leverage outpatient primary care measures (e.g., **CMS122** Diabetes HbA1c >9%, **CMS165** Controlling High Blood Pressure, **CMS130/CMS2** Preventive Screening) rather than inpatient readmission measures. |
| **4. Population Calibration & Validation** | **MCBS Microdata PUF** (`data.cms.gov`) *(Stage 2)*;<br>**CMS Medicare CAHPS / HOS** *(Optional DUA Track)* | External empirical ground truth for beneficiary-level comorbidity strata, delayed care, access friction, and spending under Original Medicare (FFS) vs. Medicare Advantage (MA). | **HCAHPS:** Excluded (hospital-aggregated inpatient averages; wrong care setting and lacks individual patient-to-patient granularity). |

---

### 7.2 Three-Stage Data Scaling Plan

#### Stage 1: Pilot Proof-of-Mechanism (`N = 5–10` Stratified Patients — *Active*)
* **Objective:** Verify end-to-end LangGraph orchestration (Provider, Payer Auditor, CMS Supervisor), enforce the deterministic 20-minute visit cap, and validate FFS vs. VBC financial/quality math.
* **Inputs:**
  * **EHR Pool:** 100-patient Synthea FHIR R4 sample (114 bundles) ingested to Silver Parquet (`windtunnel/data/canonical/`), deterministically down-sampled via DuckDB seeded MD5 hashing to `pilot_v1_n10` across `low`, `moderate`, and `high` clinical complexity tiers.
  * **Pricing & PA Rules:** Compact `windtunnel/config/fee_schedule.json` encoding ~15–20 CMS MPFS outpatient primary care CPT codes (`99213`–`99215`, labs, screenings), configurable commercial/MA multipliers, and PA flags.
  * **Quality Rules:** `windtunnel/config/ecqm_rules.yaml` encoding 3 core outpatient eCQMs (`CMS122`, `CMS165`, `CMS130/CMS2`) and MIPS benchmark thresholds.
* **Scope Guardrail:** No external DUA datasets, raw MRF scrapers, or fourth LLM agents are introduced in Stage 1.

#### Stage 2: Scaled Policy Study & Empirical Calibration (`N = 200–1,500+` Patients)
* **Objective:** Achieve statistical power across strata and empirically ground pricing spreads, population weights, and access-friction outcomes in real U.S. Medicare data.
* **Inputs:**
  * **Scaled Synthea Cohort:** Deterministic Synthea CLI generation (1,000–2,000+ longitudinal patients with fixed seed), ingested through the unchanged `SyntheaFHIRAdapter` and partitioned Silver Parquet store.
  * **MCBS Microdata PUF Calibration:** Public individual-level Medicare Current Beneficiary Survey (Survey File PUF + Cost Supplement PUF) CSVs loaded into DuckDB (`validation_mcbs_puf`) to (a) align `cohort_spec.yaml` comorbidity and payer quotas with real community-dwelling Medicare distributions, and (b) benchmark emergent simulated outcomes against empirical FFS vs. MA distributions.
  * **Targeted Commercial Pricing Extract:** Small curated outpatient CPT price table (30–50 codes) extracted from hospital `cms-hpt.txt` MRFs or an academic aggregator tier to replace Stage 1's flat commercial multiplier.

#### Stage 3: Cross-Source Robustness & Clinical Stress-Testing
* **Objective:** Preempt reviewer concerns that emergent agent behaviors are artifacts of rule-generated Synthea charts.
* **Inputs:**
  * **Second EHR Adapter (`adapters/synthetic_hospital.py`):** Maps physician-validated longitudinal charts from `Synthetic Hospital` (`benchmark_v1.3.db`, grounded in ICD-10/SNOMED/LOINC) into the exact same Silver Parquet schema.
  * **Replication Protocol:** Re-run identical FFS vs. VBC contract configurations across a stratified multimorbid subset of physician-validated cases to confirm directional replication of visit time compression, PA friction, and eCQM trade-offs.

---

### 7.3 Multi-Agent Data Isolation & Role Mapping

#### Multi-Agent Role-to-Data-Source Mapping

| Role in Experiment | Stage 1 Source (Active Now) | Stage 2–3 Addition (Later) | Purpose in Simulation |
| :--- | :--- | :--- | :--- |
| **Patient Case (Gold Cohort)** | Synthea FHIR R4 (`cohort.parquet`, N=10) | Synthetic Hospital (`benchmark_v1.3.db`, Stage 3) | Supplies longitudinal clinical history, diagnoses, and labs presented during the 20-minute visit. |
| **Provider Agent** | Patient episode + 20-min visit guardrail | Unchanged | Chooses diagnostic, treatment, and billing actions under time and contract pressure. |
| **Payer Auditor Agent** | `config/fee_schedule.json` (CMS MPFS outpatient CPTs + PA flags) | Targeted CMS Price Transparency MRF outpatient CPT extract (Stage 2) | Sets reimbursement rates, commercial/MA spreads, and Prior Authorization denials. |
| **CMS Supervisor Agent** | `config/ecqm_rules.yaml` (CMS122, CMS165, CMS130/CMS2 + MIPS benchmarks) | Expanded eCQM / MIPS benchmark deciles | Scores care quality compliance and computes VBC bonuses/penalties. |
| **Post-Run Validator** *(Out-of-Loop)* | None in Stage 1 | MCBS Microdata PUF in DuckDB (Stage 2); optional CAHPS/HOS DUA track | Benchmarks simulated FFS vs. VBC access friction and spending against real Medicare beneficiaries without exposing survey rows to agents. |

#### Experiment Isolation Invariants
1. **No EHR Source Blending:** Never mix multiple patient EHR sources inside a single cohort or simulation run. Stages 1–2 run strictly on Synthea; Stage 3 runs `Synthetic Hospital` as a separate, parallel replication arm (`Synthea arm` vs. `Synthetic Hospital arm`) through the identical LangGraph engine for side-by-side comparison.
2. **Strict In-Loop vs. Out-of-Loop Boundary:** Only clinical episodes, pricing schedules (`fee_schedule.json`), and quality measure logic (`ecqm_rules.yaml`) are passed into the LangGraph agent loop. Individual-level CMS survey microdata (`MCBS PUF`, optional `CAHPS/HOS`) remains strictly outside the loop in DuckDB (`validation_mcbs_puf`) to preserve an uncontaminated external benchmark.

---

### 7.4 External Validation Strategy: Why Individual-Level Survey Data Matters

Evaluating a multi-agent simulation purely on **agent-decision logs** (e.g., Provider CPT choices or Payer denial rates) establishes **internal validity**—proving the software implements the specified incentives—but leaves the platform vulnerable to circularity critiques (*"agents only behaved that way because of their prompts"*). Incorporating systematic, **individual-level CMS beneficiary survey microdata** establishes **external validity** and underpins four pillars of the research agenda:

1. **Preserving Subgroup Heterogeneity (Avoiding Simpson's Paradox):** Aggregated facility or plan scores (e.g., HCAHPS) mask disproportionate harm to high-complexity multimorbid patients squeezed inside a 20-minute outpatient cap. Individual-level microdata allows 1-to-1 alignment with the exact `(complexity_tier, payer_friction)` strata defined in `cohort_sampler.py`.
2. **Measuring Unbilled Harms Absent from EHRs/Claims:** Clinical charts and 837/835 claims record billed codes and lab values, not delayed care, rushed communication, or unmet preventive needs triggered by Prior Authorization friction. Patient-to-patient survey microdata directly captures these unbilled outcomes.
3. **Bridging Empirical Patterns to Mechanistic Explanation:** Survey data reveals *what* disparities exist between Original Medicare (FFS) and risk-bearing/MA plans across health tiers, but cannot observe the internal provider–payer–regulator negotiation. The Wind Tunnel provides the **mechanistic explanation** for empirical survey gaps.
4. **Justifying Counterfactual Policy Experiments:** Once baseline simulated regimes reproduce the real-world **direction, complexity gradient, and relative magnitude** of access friction and spending observed in CMS survey strata, the platform gains empirical grounding to evaluate counterfactual policy reforms (e.g., modified eCQM penalties, PA exemptions for high-complexity chronic care, or visit-cap extensions) that cannot easily be randomized in live clinical settings.

#### Two-Track Survey Integration & Scope Boundary
* **Immediate Public Track (Stage 2 — No DUA):** Load **MCBS Microdata PUF** directly into DuckDB as an external benchmark table (`validation_mcbs_puf`). Compare stratified simulated rates from `experiments/<run_id>/results_by_patient.csv` against real beneficiary rates across `(complexity_tier, payer_type)` using directional parity, subgroup gap ratios, and distributional error metrics.
* **Gold-Standard Audit Track (Optional Parallel DUA):** If beneficiary-level **CMS Medicare CAHPS** or **Health Outcomes Survey (HOS)** audit files are obtained via a CMS/ResDAC DUA, load them into the same DuckDB validation schema to benchmark directly against official CMS Star Ratings audit measures (*Getting Needed Care*, *Doctor Communication*).
* **Deferral of a 4th LLM "Patient Agent":** Individual-level survey distributions are used strictly for **macro calibration and external validation** in Stages 1–2. Building a reactive 4th LLM Patient Agent (modeling patient dropout, non-adherence, or PROMs feedback parameterized by MCBS/CAHPS distributions) is explicitly deferred to a post-validation extension so the 3-agent contract mechanics remain cleanly debuggable.

---

### 7.5 Materialized Data Directory & Pilot Artifact Inventory (`windtunnel/data/`)

While Section 7.1 defines the conceptual data pillars, all Stage 1 runtime artifacts are materialized locally under `windtunnel/data/` using a **Bronze → Silver → Gold** Parquet layout queried in-memory via DuckDB.

```text
windtunnel/data/
├── raw/                                             # [Bronze | git-ignored] Immutable source downloads
│   ├── synthea_fhir_r4/                             # Raw Synthea FHIR R4 patient JSON bundles
│   ├── cms/mpfs_2026/PPRRVU2026_Oct_QPP.csv         # Official CY 2026 CMS MPFS Relative Value File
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
├── cohorts/pilot_v1_n10/                            # [Pilot Slice | git-ignored] Deterministic n=10 cohort
│   ├── cohort.parquet                               # 10 selected patient_ids & sampling metadata
│   ├── cohort_manifest.json                         # Full sampling criteria & selection provenance
│   ├── manifest.json                                # Compact cohort summary (counts, timestamps)
│   ├── pilot_codes.csv                              # Distinct SNOMED/LOINC codes in pilot_v1_n10
│   ├── agent_payloads.json                          # Bundled 10-patient payload for simulation runs
│   └── payloads/<patient_id>.json                   # 10 individual per-patient clinical snapshots
│
├── reference/                                       # [Gold & Crosswalks] Authoritative lookup tables
│   ├── snomed_to_cpt_crosswalk.csv                  # [Git-tracked] Curated SNOMED CT -> CPT/HCPCS map
│   ├── gold_pilot_encounter_pricing.parquet         # Pillar 2: 22-row audited pilot pricing lookup
│   └── gold_ecqm_cms122_cms165_valuesets.parquet    # Pillar 3 [To Be Built]: CMS122 & CMS165 code lists
│
└── validation/                                      # Pillar 4 [Planned | Zero-Leakage] Offline empirical PUFs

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
