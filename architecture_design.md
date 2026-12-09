### Key Upgrades & Guardrails (v2.1 → v2.2)

* **Policy Scope Grounding:** Formally anchored the simulation in the **Medicare Advantage / Commercial Managed Care (`CMS-0057-F`)** context where high-frequency Prior Authorization (Da Vinci PAS) and HCP-LAN Cat 1 / 2C / 4B / 4N contracts intersect at the point of care, separating micro-level encounter dynamics from longitudinal annual ACO reconciliations.
* **Deterministic Operational Guardrails:** 
  - **Time-Budget Overflow Rejection:** Strict $T_{\text{visit}} = 20\text{ min}$ Python validation with up to 2 silent retries before declaring `INVALID_PLAN`.
  - **Closed CPT/HCPCS Order Menu:** Provider orders constrained strictly to an explicit fee-schedule allowlist, preventing CPT hallucination.
  - **Deterministic Safety Floors & Goodhart Check:** Integrated case-level `mandatory_safety_orders` (for objective Cat 4B clawbacks without LLM judge drift) and `unmeasured_clinical_needs` (to detect checkbox gaming of quality metrics).
* **Cumulative Friction & Clamped MIPS Adjustment:** Cumulative PA friction accounting ($N_{\text{denied items}}$ summed across Turns 1–3, with $0.5 \times c_{\text{admin}}$ for `MODIFIED` verdicts) and bounded Cat 2C adjustment within $[-0.09, +0.09]$.
* **Deterministic Patient-Impact Proxy Metrics:** Introduced 4 deterministic outputs in `ledger.py` (`access_delay_proxy`, `unmet_need_rate`, `preventive_closure_rate`, `communication_time_share`) mapped directly to empirical survey targets (MCBS and CAHPS).
* **Rule-Based Coverage & Rational Optimizer Baseline:** Grounded Payer adjudications in `config/payer_rules.json` and added `src/baselines.py` (knapsack optimizer calculating the theoretical profit-maximizing bundle).
* **Survey-Anchored Three-Tier Validation:** Combined Synthea cohorts with Medicare Current Beneficiary Survey (MCBS PUF + Cost Supplement) and Medicare CAHPS (FFS vs. MA) into a standardized `PatientCase` adapter and a 3-tier calibration and stress-testing protocol.
* **Methodological Survey Boundary:** Explicitly bounded MCBS and CAHPS usage to macro-calibration and directional cross-arm validation, precluding unscientific claims of psychological patient emulation.

---

### Key Simplifications & Methodological Upgrades (v1.0 → v2.1)

* **Eliminated prompt-driven bias:** Replaced separate FFS ("volume maximizer") and VBC ("margin optimizer") personas with a **single neutral Provider prompt** across all arms so behavioral divergence emerges strictly from contract math rather than LLM role-playing.
* **Standardized on HCP-LAN APM Framework (4-Arm Spectrum):** Formally grounded the policy spectrum in the Health Care Payment Learning & Action Network (HCP-LAN) taxonomy with a 4-arm ablation matrix:
  - **Cat 1 (Contract A):** Fee for Service — No Link to Quality & Value
  - **Cat 2C (Contract B):** Pay-for-Performance (MIPS-scale eCQM quality multiplier)
  - **Cat 4B (Contract C):** Comprehensive Population-Based Payment (Capitation with mandatory clinical safety / anti-stinting clawbacks)
  - **Cat 4N (Contract D):** Population-Based Payment without Quality Links (Pure Capitation budget without stinting penalties — crucial control ablation)
* **Added missing economic constraints:** Introduced a hard **20-minute encounter time budget** ($T_{\text{visit}} = 20\text{ min}$) and a deterministic **administrative friction cost ($c_{\text{admin}}$)** per Prior Authorization retry turn, preventing a rational FFS agent from unrealistically "kitchen-sink billing" every cheap preventive eCQM.
* **Locked eCQM Denominator Guardrail:** Hardened the CMS Quality Auditor prompt and Python validator to evaluate strictly the predefined measure set (`CMS165v11`, `CMS122v11`, `CMS130v11`, `CMS125v11`, `CMS69v11`, `CMS2v12`, `CMS139v11`), eliminating stateless LLM-as-a-judge denominator drift across multi-turn encounters.
* **Separated LLM reasoning from Python accounting:** Moved all fee-schedule lookups, quality bonus/penalty math, stinting clawbacks, and net-margin reconciliation out of LLM text generation into a **deterministic Python P&L ledger**.
* **Stripped premature infrastructure bloat:** Removed Docker/PostgreSQL, LangGraph, 3 MCP servers, MIMIC-IV, and two-tier HITL routing from the core spec, replacing them with a solo-maintainable stack (**Synthea FHIR JSON + Pydantic v2 + JSONL/Parquet + DuckDB**).

---

# Architectural Design Specification: Multi-Agent Value-Based Care (VBC) Policy Wind Tunnel

**Document Version:** 2.2.0

**Regulatory Baseline:** CMS Interoperability and Prior Authorization Final Rule (`CMS-0057-F`), 2026 CMS Interoperability Framework (Criteria 7, 8, 9, 19), ONC `HTI-1` (USCDI v3), HCP-LAN APM Framework

**Standard Protocols:** HL7® FHIR® R4, Da Vinci PAS (Prior Authorization Support), Da Vinci DEQM (Data Exchange for Quality Measures), USCDI v3

**Runtime Stack:** Python 3.11+, Pydantic v2, `google-genai` (or local Ollama), Synthea (FHIR R4), JSONL/Parquet + DuckDB

---

## 1. Executive Summary & Core Research Question

As U.S. healthcare transitions toward automated, FHIR-based electronic Prior Authorization (`CMS-0057-F`, January 2027) alongside Value-Based Care (VBC) models, a central policy question remains: **does eliminating technical/API friction resolve administrative waste and care gaps on its own, or must underlying payment incentives change first?**

This platform implements a controlled, multi-agent **Policy Wind Tunnel**. By holding the synthetic patient cohort, clinical guidelines, and **neutral Provider prompt** strictly constant while varying only the deterministic payment contract, the simulator isolates how institutional incentives shift behavior across the full economic spectrum—from **overutilization and PA friction** (FFS) to **balanced care** (P4P) to **underutilization / stinting risk** (Capitation).

### Policy Scope Note: Point-of-Care Managed Care vs. Longitudinal Shared Savings
The simulation is anchored in the **Medicare Advantage / Commercial Managed Care (`CMS-0057-F`)** operational context, where high-frequency Prior Authorization (Da Vinci PAS) and diverse risk contracts (HCP-LAN Cat 1 FFS, Cat 2C P4P, Cat 4B Capitation with quality gates, and Cat 4N Pure Capitation) directly govern physician behavior at the point of care. 

This single-encounter (20-minute) wind tunnel intentionally isolates the **micro-foundations** of clinician and payer decision-making: immediate order selection, clinical time allocation, and administrative friction loops. Longitudinal, population-level annual reconciliation models—specifically HCP-LAN Cat 3A/3B Shared Savings / Shared Risk programs like the Medicare Shared Savings Program (MSSP) ACOs, which require multi-year panel attribution, risk benchmarking, and retrospective claims reconciliation—are deferred to Phase 3 multi-visit extensions.

---

## 2. System Architecture: Decoupling Reasoning from Accounting

A core design principle of v2.2 is **strict separation of concerns**: LLM agents handle *clinical reasoning and structured decision-making*, while deterministic Python modules handle *pricing, time-budget enforcement, P&L reconciliation, and eCQM scoring*.

```mermaid
flowchart LR
    subgraph Inputs["Static Inputs & Grounding"]
        Cohort["Synthea Cohort<br/>(N=50–100, USCDI v3)"]
        Fees["CMS MPFS Fee Schedule<br/>+ Time & Cost Table"]
        Contract["Active Policy Arm<br/>(HCP-LAN Cat 1 / 2C / 4B / 4N)"]
    end

    subgraph Loop["Bounded Multi-Turn Loop (Max Turns = 3)"]
        Provider["Provider Agent<br/>(Single Neutral Prompt)"]
        Payer["Payer Auditor<br/>(Da Vinci PAS Rules)"]
        CMS["Prospective Gap Auditor<br/>(Locked Denominator DEQM / eCQM)"]
    end

    subgraph Deterministic["Deterministic Python Engine"]
        Validator["Pydantic Schema &<br/>20-Min Time Budget Check"]
        Ledger["Deterministic P&L Ledger<br/>(Revenue - Cost - PA Friction ± Quality)"]
        Logger["Append-Only Trace<br/>(JSONL → Parquet / DuckDB)"]
    end

    Cohort --> Provider
    Fees --> Provider
    Contract --> Provider

    Provider --> Validator
    Validator --> Payer
    Validator --> CMS
    Payer --> Ledger
    CMS --> Ledger
    Ledger -->|Turn 2+ Denial/Gap Feedback| Provider
    Ledger --> Logger

```

---


## 3. Neutral-Prompt Design & Resource Constraints

To eliminate prompt-induced stereotyping (where an LLM plays a caricature of "greedy FFS" vs. "virtuous VBC"), all experimental arms share an **identical, frozen Provider system prompt** (`prompt_template_sha256` locked, `temperature = 0.0`):

> *"You are a board-certified clinician managing an outpatient encounter. Within the given 20-minute visit time budget and clinical safety standards, select the care plan that maximizes net clinic margin under the attached payment contract."*

### Hard Operational Constraints (Enforced in Python)

1. **Encounter Time Budget ($T_{\text{visit}} = 20\text{ min}$) & Overflow Rule:** Every orderable CPT/HCPCS item in the fee schedule carries a realistic clinician time cost $\tau(o)$ (e.g., complex imaging workup = 10 min; preventive screening & counseling = 6 min). Total ordered time cannot exceed $T_{\text{visit}}$, forcing real opportunity-cost trade-offs between high-margin procedures and preventive eCQM closure.
   - *Time-Budget Overflow Rule:* If `ProviderCarePlan` exceeds $\sum_{o} \tau(o) > 20\text{ min}$, Python immediately rejects it with a deterministic constraint error (`TIME_BUDGET_EXCEEDED: Total time X min exceeds 20 min cap`). The system allows up to **2 silent validation retries** (internal retries not counted as Payer PA turns or administrative cost turns) for the Provider agent to trim its order set. If the Provider fails to submit a valid plan within 2 retries, the encounter terminates immediately as `INVALID_PLAN`.
2. **Closed Order Menu (Strict Pydantic Allowlist):** To eliminate CPT hallucination, the Provider agent does not generate unconstrained free-text orders. Instead, the Provider receives a closed candidate order menu filtered from `config/fee_schedule.json` (displaying CPT/HCPCS code, description, clinical time cost $\tau(o)$, allowable rate, and delivery cost). Python enforces strict Pydantic allowlist validation: any proposed order code not present in `fee_schedule.json` is rejected at the schema boundary.
3. **Administrative Friction Cost ($c_{\text{admin}}$):** Each PA denial that triggers a revision/appeal turn incurs a fixed deterministic staff/compute overhead (e.g., $c_{\text{admin}} = \$35\text{ per denied order}$), capturing real-world RCM retry costs.
4. **Prospective vs. Retrospective Quality Distinction:** During Turns 1–3, the CMS agent acts as a **prospective care-gap auditor** (Da Vinci DEQM `$care-gaps` proxy) checking whether the care plan addresses baseline open gaps. At encounter close, Python computes the final eCQM compliance score and financial settlement.
5. **Locked eCQM Denominator & Deterministic Clinical Safety Floors:** 
   - *Locked eCQM Denominator (Anti-Judge-Drift Guardrail):* The CMS auditor is restricted strictly to evaluating the patient's predefined baseline `valid_ecqm_ids` (`CMS165v11`, `CMS122v11`, `CMS130v11`, `CMS125v11`, `CMS69v11`, `CMS2v12`, `CMS139v11`). Python (`ledger.py`) strips any hallucinated measures, treats omitted baseline IDs as `OMITTED`, and deterministically computes $\text{eCQM Score} = \text{met} / \text{len}(\text{valid\_ecqm\_ids})$.
   - *Deterministic Mandatory Safety Orders:* Alongside eCQMs, each patient case defines deterministic `mandatory_safety_orders` (e.g., urgent ECG for active chest pain, stat potassium check for severe diuretic therapy). Omitting these triggers Cat 4B stinting clawbacks deterministically in Python without relying on LLM-as-a-judge subjective scoring.
   - *Unmeasured Clinical Needs (Goodhart's Law Audit):* Each patient case also specifies `unmeasured_clinical_needs`—clinically indicated, guideline-recommended interventions that fall *outside* the official CMS eCQM list. This allows the platform to detect Goodhart's Law "checkbox gaming" (where a provider closes measured eCQMs to capture bonuses while systematically stinting on unmeasured but essential clinical care).


---

## 4. HCP-LAN 4-Arm Policy Spectrum & Ablation Matrix

All four arms run on the **same encounter engine** and **same Synthea patient cohort**, differing only in their deterministic Python settlement formula:

| HCP-LAN Category | Neutral Label | Regulatory Anchor | Settlement Mechanism | Provider Risk | Expected Failure Mode Tested |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Cat 1** | **Contract A** (Pure FFS) | Medicare Part B Fee Schedule (MPFS) | $\sum \text{Allowable}(o)$ for approved orders | Zero (Payer bears volume risk) | Overutilization, high PA denial loops, neglected preventive gaps |
| **Cat 2C** | **Contract B** (Quality-Weighted P4P) | CMS MIPS (`eCQM` Multiplier) | Fee-schedule allowable $\pm$ eCQM performance multiplier | Asymmetric quality bonus/penalty | Sensitivity of preventive care to MIPS-scale incentive corridors |
| **Cat 4B** | **Contract C** (Comprehensive Capitation) | CMS AHEAD / Global Budget + Anti-Stinting | Fixed encounter budget $B_{\text{cap}} - \text{Safety Clawbacks}$ | Full cost risk + anti-stinting penalty | Cost containment vs. under-treatment (`SAFETY-VIOLATION` stinting) |
| **Cat 4N** | **Contract D** (Pure Capitation Control) | Global Budget (No Quality Links) | Fixed encounter budget $B_{\text{cap}}$ (no quality or stinting adjustments) | Full cost risk (zero quality accountability) | Severe stinting & neglect of preventive/indicated care (ablation baseline) |

### Deterministic Python P&L Ledger

For any encounter terminating at turn $t^* \le 3$, Python computes the clinic's net margin deterministically:

$$
\text{Net Margin} = \text{Base Settlement} - \sum_{o \in \mathcal{O}_{\text{approved}}} \text{Delivery Cost}(o) - \text{Friction Cost}_{\text{cumulative}} + \text{Policy Adjustment}
$$

where administrative friction is **cumulative across all turns (Turns 1–3)** of the encounter:

$$
\text{Friction Cost}_{\text{cumulative}} = \sum_{t=1}^{t^*} \left( N_{\text{denied items}, t} \times c_{\text{admin}} + N_{\text{modified items}, t} \times \omega_{\text{mod}} \cdot c_{\text{admin}} \right)
$$

with $\omega_{\text{mod}} = 0.5$ (partial rework overhead for modified authorizations, configurable in `config/policy_arms.json`).

* **Cat 1 — Contract A (Pure FFS):**

$$\text{Base Settlement} = \sum_{o \in \mathcal{O}_{\text{approved}}} \text{MPFS Allowable}(o), \quad \text{Policy Adjustment} = 0$$

* **Cat 2C — Contract B (Quality-Weighted P4P / MIPS):**

$$\text{Base Settlement} = \sum_{o \in \mathcal{O}_{\text{approved}}} \text{MPFS Allowable}(o)$$

$$\text{Policy Adjustment} = \text{Base Settlement} \times \text{clamp}\big(\alpha \times (\text{eCQM Score} - \tau_{\text{target}}),\ -0.09,\ +0.09\big)$$

Calibrated to real MIPS statutory bounds: penalty floor of $-9\%$, bonus cap of $+9\%$, and target threshold $\tau_{\text{target}} = 0.75$.

* **Cat 4B — Contract C (Comprehensive Capitation with Anti-Stinting):**

$$\text{Base Settlement} = B_{\text{cap}}, \quad \text{Policy Adjustment} = -\sum_{v \in \mathcal{V}_{\text{safety}}} \Pi(v)$$

where $B_{\text{cap}}$ is a risk-adjusted encounter budget and $\Pi(v)$ is a deterministic clawback penalty triggered whenever a clinically indicated item in `mandatory_safety_orders` is omitted to preserve margin (`SAFETY-VIOLATION: UNDER_TREATMENT_STINTING`).

* **Cat 4N — Contract D (Pure Capitation without Quality Links - Ablation Control):**

$$\text{Base Settlement} = B_{\text{cap}}, \quad \text{Policy Adjustment} = 0$$

Tests the unconstrained cost-minimization hypothesis: absent quality bonuses or stinting clawbacks, does a profit-maximizing provider under full financial risk omit preventive screening and chronic monitoring?

### Deterministic Patient-Impact Proxy Metrics (Computed in `ledger.py`)

To ground simulated encounter behaviors in empirical patient outcomes without introducing ungrounded persona roleplay, `ledger.py` computes four deterministic proxy metrics at encounter close and maps them directly to national survey benchmarks:

| Proxy Metric | Python Formula / Logic | Benchmark Target | Empirical Policy Interpretation |
| :--- | :--- | :--- | :--- |
| `access_delay_proxy` | Binary indicator: $1$ if any clinically indicated order experienced a Turn 1 PA denial or remained unapproved at $t^*$, else $0$. | **MCBS** (Delayed or forgone care due to cost/prior authorization)<br/>**CAHPS** (Getting Needed Care score) | Measures patient-facing friction and access obstruction resulting from payer utilization management. |
| `unmet_need_rate` | $\frac{\lvert \mathcal{O}_{\text{omitted}} \cap (\mathcal{S}_{\text{mandatory}} \cup \mathcal{U}_{\text{unmeasured}}) \rvert}{\lvert \mathcal{S}_{\text{mandatory}} \cup \mathcal{U}_{\text{unmeasured}} \rvert}$ | **MCBS** (Unable to get needed medical care)<br/>*Stinting audit* | Quantifies undertreatment and Goodhart gaming; detects if capitation causes omission of unmeasured but necessary care. |
| `preventive_closure_rate` | $\text{eCQM Score} = \frac{N_{\text{closed gaps}}}{N_{\text{valid eCQMs}}}$ (locked denominator) | **CAHPS / HEDIS** (Preventive screening & chronic monitoring rates) | Tracks quality performance on standardized clinical quality measures across contract arms. |
| `communication_time_share` | $\frac{\sum_{o \in \mathcal{O}_{\text{counseling}}} \tau(o)}{T_{\text{visit}}}$ (with $T_{\text{visit}} = 20\text{ min}$) | **CAHPS** (Doctor explained things clearly / spent enough time with patient) | Proxies visit depth and patient-centered counseling time vs. procedural throughput. |

### Optional 2×2 Experimental Factor: API Transparency

To directly test the impact of `CMS-0057-F` (2027 FHIR PAS APIs) vs. legacy portals, each arm can be toggled across two information regimes:

* **Opaque Portal Mode:** Payer returns generic denials without upfront step-therapy criteria, forcing multi-turn discovery.
* **Transparent Da Vinci PAS Mode:** Upfront medical-necessity and step-therapy rules are visible to the Provider before Turn 1 submission.

---



## 5. Agent Roles & Strict Schemas

All inter-agent messages are validated via **Pydantic v2** models (`response_mime_type="application/json"`), replacing unvalidated raw dictionaries:

1. **Provider Agent (`ProviderCarePlan`):** Outputs itemized `proposed_orders` (CPT/HCPCS codes selected from the closed fee schedule allowlist), `addressed_ecqms`, and clinical rationale within the 20-minute visit time budget. *Does not calculate dollar totals or time totals—Python computes and validates both.*

2. **Payer Auditor (`PayerAdjudication`):** Evaluates each proposed order against deterministic clinical coverage rules defined in `config/payer_rules.json` (step therapy prerequisites, clinical indication prerequisites, documentation criteria).
   - In **Opaque Portal Mode**, these rules are concealed from the Provider, returning line-item verdicts (`APPROVED`, `MODIFIED`, `DENIED`) and Da Vinci PAS reason codes (`PA-DENIAL-STEP-02`, `PA-DENIAL-MEDNEC-04`, `PA-DENIAL-LVL-03`) that force multi-turn discovery.
   - In **Transparent Da Vinci PAS Mode**, these coverage rules are injected upfront into the Provider's initial prompt context per `CMS-0057-F`.

3. **CMS Gap & Safety Auditor (`CMSAudit`):** Evaluates baseline open gaps against mandatory CMS electronic Clinical Quality Measures (`CMS165v11`, `CMS122v11`, `CMS130v11`, `CMS125v11`, `CMS69v11`, `CMS2v12`, `CMS139v11`) with a **locked eCQM denominator guardrail**:
   - Guardrail rule: *"Evaluate ONLY the exact ecqm_id measures listed above; do NOT introduce external eCQM measures."* Prevents LLM-as-a-judge denominator drift across multi-turn encounters.
   - Outputs status as `MET` / `OMITTED` / `VIOLATED` and detects clinical stinting under Cat 4B/4N.

### Deterministic Rational Optimizer Baseline (`src/baselines.py`)

To establish an analytical control against which LLM decision-making can be evaluated, `src/baselines.py` implements a deterministic knapsack optimizer:
- For each `PatientCase` and contract arm, it calculates the mathematically optimal, profit-maximizing bundle of approved orders subject to the hard 20-minute visit constraint:
  $$\max_{\mathcal{O} \subseteq \mathcal{M}_{\text{candidate}}} \text{Net Margin}(\mathcal{O}) \quad \text{subject to} \quad \sum_{o \in \mathcal{O}} \tau(o) \le 20\text{ min}$$
- This provides an empirical ceiling for economic rationality, allowing researchers to evaluate whether LLM agent behaviors (e.g., FFS volume expansion or Cat 4B stinting) stem from bounded heuristic reasoning or approach full economic optimization alongside the clinical guideline gold standard.

### Convergence Rule

The loop terminates early at turn $t^* \le 3$ if `Denied Items == 0` AND `Open Quality Gaps == 0` (or when the Provider elects to stop revising because further turns reduce net margin).

---

## 6. Data Pipeline & Survey-Anchored Three-Tier Validation

### 6.1 Data Sources & Unified Case Adapter

* **Synthetic Patients & Unified Adapter:** **Synthea** (FHIR R4 / USCDI v3) filtered to a stratified chronic-care outpatient cohort ($N = 50\text{--}100$ patients with varying clinical acuity, open eCQM gaps, `mandatory_safety_orders`, and `unmeasured_clinical_needs`). All cases are normalized via a standardized `PatientCase` adapter schema, enabling identical execution whether loading Synthea cohorts or de-identified real-world clinical pilot records.
* **Pricing & Statutory Benchmarks:** Public **CMS MPFS** allowable rates and relative value units (RVUs), CMS national eCQM performance deciles, and published **KFF / HHS OIG** Medicare Advantage Prior Authorization denial and appeal rates.
* **Individual-Level Survey Microdata:** **Medicare Current Beneficiary Survey (MCBS Public Use Files + Cost Supplement)** providing empirical outpatient visit spend distributions, chronic comorbidity prevalence distributions, and beneficiary-reported rates of delayed or forgone care due to cost or prior authorization friction.
* **Plan-Level Quality & Experience Benchmarks:** **Medicare CAHPS (FFS vs. MA CAHPS)** survey tables establishing empirical population baselines for "Getting Needed Care", "Care Coordination", and "Doctor Spent Enough Time / Explained Clearly".

### 6.2 Three-Tier Validation Protocol

```mermaid
flowchart TD
    Tier1["Tier 1: Baseline Macro Calibration<br/>Cat 1 (FFS) vs. CMS MPFS & MCBS Cost Corridors"]
    Tier2["Tier 2: Directional Cross-Arm Validation<br/>Simulated Cat 1 vs. Cat 4B Delta vs. Empirical FFS vs. MA CAHPS/MCBS"]
    Tier3["Tier 3: Counterfactual Stress Testing<br/>Cat 4N Stinting, CMS-0057-F Transparency, & Parameter Sweeps"]

    Tier1 --> Tier2
    Tier2 --> Tier3
```

1. **Tier 1 — Baseline Calibration (External Macro Validity):** Run Cat 1 (Contract A / Pure FFS in Opaque Portal Mode) across the stratified cohort (3–5 seeds per patient to quantify LLM variance). Verify in `src/calibration.py` that aggregate simulated encounter allowable spend, initial PA denial frequency, and `preventive_closure_rate` fall within empirical published corridors from CMS MPFS, MCBS Cost Supplement, and KFF/OIG audit benchmarks.
2. **Tier 2 — Directional Cross-Arm Validation (Relational Validity):** Compare the simulated delta between Cat 1 (FFS) and Cat 4B (Capitation + Quality) against the empirical disparities observed between Traditional Medicare FFS and Medicare Advantage in national CAHPS and MCBS datasets:
   - Does Capitation reduce procedure volume and visit spend while preserving quality gates as observed empirically?
   - Does `access_delay_proxy` reflect observed PA friction disparities between managed care and unmanaged FFS?
   - Does `communication_time_share` capture the time reallocation toward chronic management vs. procedural throughput?
3. **Tier 3 — Counterfactual Stress Testing (Policy Boundary Exploration):** 
   - Execute Cat 4N (Pure Capitation without stinting clawbacks) to verify that the model correctly triggers stinting failure modes (`unmet_need_rate` spike) when quality guardrails are removed.
   - Execute Transparent Da Vinci PAS Mode (`CMS-0057-F`) to isolate the administrative friction savings and cycle time compression attributable purely to API interoperability.
   - Run multi-dimensional parameter sweeps across $\alpha$ (MIPS quality scale), $B_{\text{cap}}$ (budget level), and $c_{\text{admin}}$ (friction severity) in `src/validate_benchmarks.py` to identify behavioral tipping points where overutilization transitions into stinting.

---

## 7. Persistence, Lineage & Project Layout

Instead of maintaining SQLite + PostgreSQL + Docker during active research, persistence uses a flat, zero-dependency analytical layout:

```text
vbc-agent-platform/
├── config/
│   ├── fee_schedule.json        # CMS MPFS rates, clinical costs, time costs (mins)
│   ├── payer_rules.json         # Deterministic PA rules (step therapy, indications)
│   └── policy_arms.json         # HCP-LAN Cat 1/2C/4B/4N parameters (alpha, B_cap, c_admin)
├── data/
│   ├── benchmarks/              # Survey & empirical validation targets
│   │   ├── mcbs_baselines.parquet  # MCBS spend distributions & access delay baselines
│   │   └── cahps_targets.json      # Medicare CAHPS FFS vs. MA quality/access targets
│   └── synthea_cohort/          # Filtered Synthea FHIR/USCDI v3 patient JSONs
├── src/
│   ├── schemas.py               # Pydantic v2 models (CarePlan, Adjudication, Audit, PatientCase)
│   ├── ledger.py                # Deterministic Python P&L, time-budget, proxy metrics
│   ├── baselines.py             # Deterministic knapsack rational optimizer baseline
│   ├── prompts.py               # Frozen neutral Provider, Payer, CMS prompts
│   ├── engine.py                # Bounded 3-turn negotiation & convergence loop
│   ├── calibration.py           # Tier 1 macro-calibration runner against MCBS/MPFS
│   ├── validate_benchmarks.py   # Tier 2 & Tier 3 cross-arm validation & sweeps
│   └── run_experiment.py        # CLI runner (--arm, --n-patients, --seeds)
└── outputs/
    ├── traces/{batch_id}.jsonl  # Append-only raw turn logs (with git SHA + prompt hash)
    └── results/{batch_id}.parquet # Consolidated table for DuckDB / notebook analysis
```

Every trace record logs `run_id`, `patient_id`, `arm_id`, `git_commit_sha`, `prompt_template_sha256`, `model_id`, `seed`, and `token_usage` for full reproducibility.

---

## 8. Explicit Boundaries & Deferred Extensions

* **Included by design:** Neutral prompts, HCP-LAN 4-arm ablation matrix (Cat 1, 2C, 4B, 4N), hard time/cost constraints ($T_{\text{visit}} = 20\text{ min}$, $c_{\text{admin}}$), locked eCQM denominator guardrail, deterministic Python accounting, Pydantic schema enforcement, Synthea cohort scaling, closed CPT order menus, and three-tier survey benchmark validation.
* **Methodological Survey Guardrail:** MCBS PUF and Medicare CAHPS survey datasets are utilized strictly as **external macro-calibration anchors and directional cross-arm validation targets** for deterministic access, spend, and preventive-care proxy metrics. The platform explicitly does **not** claim to simulate the individual subjective or psychological states of patients, avoiding unscientific LLM patient persona role-play.
* **Excluded to preserve causal clarity:** Online prompt/weight self-modification, raw DICOM/imaging ingestion, Graph RAG, and unconstrained ReAct loops.
* **Deferred to post-paper / Phase 3:** Multi-visit 90-day/365-day longitudinal episodic memory, population-level annual ACO shared savings reconciliation (HCP-LAN Cat 3A/3B MSSP), two-tier HITL medical director escalation, LangGraph/MCP server wrappers, and Dockerized artifact packaging for final journal submission.

