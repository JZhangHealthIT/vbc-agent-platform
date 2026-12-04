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

**Document Version:** 2.1.0

**Regulatory Baseline:** CMS Interoperability and Prior Authorization Final Rule (`CMS-0057-F`), 2026 CMS Interoperability Framework (Criteria 7, 8, 9, 19), ONC `HTI-1` (USCDI v3), HCP-LAN APM Framework

**Standard Protocols:** HL7® FHIR® R4, Da Vinci PAS (Prior Authorization Support), Da Vinci DEQM (Data Exchange for Quality Measures), USCDI v3

**Runtime Stack:** Python 3.11+, Pydantic v2, `google-genai` (or local Ollama), Synthea (FHIR R4), JSONL/Parquet + DuckDB

---

## 1. Executive Summary & Core Research Question

As U.S. healthcare transitions toward automated, FHIR-based electronic Prior Authorization (`CMS-0057-F`, January 2027) alongside Value-Based Care (VBC) models, a central policy question remains: **does eliminating technical/API friction resolve administrative waste and care gaps on its own, or must underlying payment incentives change first?**

This platform implements a controlled, multi-agent **Policy Wind Tunnel**. By holding the synthetic patient cohort, clinical guidelines, and **neutral Provider prompt** strictly constant while varying only the deterministic payment contract, the simulator isolates how institutional incentives shift behavior across the full economic spectrum—from **overutilization and PA friction** (FFS) to **balanced care** (P4P) to **underutilization / stinting risk** (Capitation).

---

## 2. System Architecture: Decoupling Reasoning from Accounting

A core design principle of v2.1 is **strict separation of concerns**: LLM agents handle *clinical reasoning and structured decision-making*, while deterministic Python modules handle *pricing, time-budget enforcement, P&L reconciliation, and eCQM scoring*.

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

1. **Encounter Time Budget ($T_{\text{visit}} = 20\text{ min}$):** Every orderable CPT/LOINC item in the fee schedule carries a realistic clinician time cost $\tau(o)$ (e.g., complex imaging workup = 10 min; preventive screening & counseling = 6 min). Total ordered time cannot exceed $T_{\text{visit}}$, forcing real opportunity-cost trade-offs between high-margin procedures and preventive eCQM closure.
2. **Administrative Friction Cost ($c_{\text{admin}}$):** Each PA denial that triggers a revision/appeal turn incurs a fixed deterministic staff/compute overhead (e.g., $c_{\text{admin}} = \$35\text{ per denied order}$), capturing real-world RCM retry costs.
3. **Prospective vs. Retrospective Quality Distinction:** During Turns 1–3, the CMS agent acts as a **prospective care-gap auditor** (Da Vinci DEQM `$care-gaps` proxy) checking whether the care plan addresses baseline open gaps. At encounter close, Python computes the final eCQM compliance score and financial settlement.
4. **Locked eCQM Denominator (Anti-Judge-Drift Guardrail):** The CMS agent is restricted to evaluating only the patient's predefined baseline `valid_ecqm_ids`. Python (`ledger.py`) strips any external/hallucinated measures, treats omitted baseline IDs as `OMITTED`, and deterministically computes `eCQM Score = met / len(valid_ecqm_ids)`.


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
\text{Net Margin} = \text{Base Settlement} - \sum_{o \in \mathcal{O}_{\text{approved}}} \text{Delivery Cost}(o) - \left( N_{\text{denied items}} \times c_{\text{admin}} \right) + \text{Policy Adjustment}
$$

* **Cat 1 — Contract A (Pure FFS):**

$$\text{Base Settlement} = \sum_{o \in \mathcal{O}_{\text{approved}}} \text{MPFS Allowable}(o), \quad \text{Policy Adjustment} = 0$$

* **Cat 2C — Contract B (Quality-Weighted P4P / MIPS):**

$$\text{Base Settlement} = \sum_{o \in \mathcal{O}_{\text{approved}}} \text{MPFS Allowable}(o)$$

$$\text{Policy Adjustment} = \text{Base Settlement} \times \alpha \times (\text{eCQM Score} - \tau_{\text{target}})$$

Calibrated to real MIPS corridors (e.g., asymmetric penalty up to $-9\%$, bonus up to $+2\%$ to $+9\%$, target threshold $\tau_{\text{target}} = 0.75$).

* **Cat 4B — Contract C (Comprehensive Capitation with Anti-Stinting):**

$$\text{Base Settlement} = B_{\text{cap}}, \quad \text{Policy Adjustment} = -\sum_{v \in \mathcal{V}_{\text{safety}}} \Pi(v)$$

where $B_{\text{cap}}$ is a risk-adjusted encounter/episode budget and $\Pi(v)$ is a deterministic clawback penalty triggered when clinically indicated care is omitted to preserve margin (`SAFETY-VIOLATION: UNDER_TREATMENT_STINTING`).

* **Cat 4N — Contract D (Pure Capitation without Quality Links - Ablation Control):**

$$\text{Base Settlement} = B_{\text{cap}}, \quad \text{Policy Adjustment} = 0$$

Tests the unconstrained cost-minimization hypothesis: absent quality bonuses or stinting clawbacks, does a profit-maximizing provider under full financial risk omit preventive screening and chronic monitoring?

### Optional 2×2 Experimental Factor: API Transparency

To directly test the impact of `CMS-0057-F` (2027 FHIR PAS APIs) vs. legacy portals, each arm can be toggled across two information regimes:

* **Opaque Portal Mode:** Payer returns generic denials without upfront step-therapy criteria, forcing multi-turn discovery.
* **Transparent Da Vinci PAS Mode:** Upfront medical-necessity and step-therapy rules are visible to the Provider before Turn 1 submission.

---



## 5. Agent Roles & Strict Schemas

All inter-agent messages are validated via **Pydantic v2** models (`response_mime_type="application/json"`), replacing unvalidated raw dictionaries:

1. **Provider Agent (`ProviderCarePlan`):** Outputs itemized `proposed_orders` (CPT/LOINC/HCPCS), `addressed_ecqms`, and clinical rationale within the 20-minute visit time budget. *Does not calculate dollar totals or time totals—Python computes and validates both.*

2. **Payer Auditor (`PayerAdjudication`):** Evaluates each order against deterministic clinical coverage rules (step therapy, medical necessity, level of care) and outputs line-item verdicts (`APPROVED`, `MODIFIED`, `DENIED`) with standard Da Vinci PAS reason codes (`PA-DENIAL-STEP-02`, `PA-DENIAL-MEDNEC-04`, `PA-DENIAL-LVL-03`).

3. **CMS Gap & Safety Auditor (`CMSAudit`):** Evaluates baseline open gaps against mandatory CMS electronic Clinical Quality Measures (`CMS165v11`, `CMS122v11`, `CMS130v11`, `CMS125v11`, `CMS69v11`, `CMS2v12`, `CMS139v11`) with a **locked eCQM denominator guardrail**:
   - Guardrail rule: *"Evaluate ONLY the exact ecqm_id measures listed above; do NOT introduce external eCQM measures."* Prevents LLM-as-a-judge denominator drift across multi-turn encounters.
   - Outputs status as `MET` / `OMITTED` / `VIOLATED` and detects clinical stinting under Cat 4B/4N.

### Convergence Rule

The loop terminates early at turn $t^* \le 3$ if `Denied Items == 0` AND `Open Quality Gaps == 0` (or when the Provider elects to stop revising because further turns reduce net margin).

---

## 6. Data Pipeline & Two-Stage Validation

### 6.1 Lightweight Data Sources (100% Public & Self-Contained)

* **Synthetic Patients:** **Synthea** (FHIR R4 / USCDI v3) filtered to a stratified chronic-care outpatient cohort ($N = 50\text{--}100$ patients with varying acuity and 1–5 open baseline eCQM gaps).
* **Pricing & Benchmarks:** Public **CMS MPFS** allowable rates (replacing `mock_data.py`), national CMS eCQM medians, and published **KFF / OIG** Medicare Advantage PA denial and appeal overturn rates.

### 6.2 Two-Stage Validation Logic

1. **Stage 1 — Macro Calibration (External Validity):** Run Cat 1 (Contract A / Pure FFS) across the $N = 50\text{--}100$ cohort (with 3–5 seeds per patient to measure variance). Verify that aggregate simulated **PA denial rate, average encounter spend, and baseline eCQM compliance** fall within realistic published CMS/KFF corridors. *(No patient-by-patient clinical matching required.)*
2. **Stage 2 — Cross-Arm Counterfactuals & Parameter Sweeps:** Run the exact same cohort under Cat 2C, Cat 4B, and Cat 4N, sweeping key economic parameters ($\alpha$, $B_{\text{cap}}$, $c_{\text{admin}}$) to identify tipping points where overutilization drops without triggering stinting.

---

## 7. Persistence, Lineage & Project Layout

Instead of maintaining SQLite + PostgreSQL + Docker during active research, persistence uses a flat, zero-dependency analytical layout:

```text
vbc-agent-platform/
├── config/
│   ├── fee_schedule.json        # CMS MPFS rates, clinical costs, time costs (mins)
│   └── policy_arms.json         # HCP-LAN Cat 1/2C/4B/4N parameters (alpha, B_cap, c_admin)
├── data/
│   └── synthea_cohort/          # Filtered Synthea FHIR/USCDI v3 patient JSONs
├── src/
│   ├── schemas.py               # Pydantic v2 models (CarePlan, Adjudication, Audit)
│   ├── ledger.py                # Deterministic Python P&L, time-budget, eCQM math
│   ├── prompts.py               # Frozen neutral Provider, Payer, CMS prompts
│   ├── engine.py                # Bounded 3-turn negotiation & convergence loop
│   └── run_experiment.py        # CLI runner (--arm, --n-patients, --seeds)
└── outputs/
    ├── traces/{batch_id}.jsonl  # Append-only raw turn logs (with git SHA + prompt hash)
    └── results/{batch_id}.parquet # Consolidated table for DuckDB / notebook analysis
```

Every trace record logs `run_id`, `patient_id`, `arm_id`, `git_commit_sha`, `prompt_template_sha256`, `model_id`, `seed`, and `token_usage` for full reproducibility.

---

## 8. Explicit Boundaries & Deferred Extensions

* **Included by design:** Neutral prompts, HCP-LAN 4-arm ablation matrix (Cat 1, 2C, 4B, 4N), hard time/cost constraints ($T_{\text{visit}} = 20\text{ min}$, $c_{\text{admin}}$), locked eCQM denominator guardrail, deterministic Python accounting, Pydantic schema enforcement, Synthea cohort scaling, and macro benchmark calibration.
* **Excluded to preserve causal clarity:** Online prompt/weight self-modification, raw DICOM/imaging ingestion, Graph RAG, and unconstrained ReAct loops.
* **Deferred to post-paper / Phase 3:** Multi-visit 90-day/365-day longitudinal episodic memory, two-tier HITL medical director escalation, LangGraph/MCP server wrappers, and Dockerized artifact packaging for final journal submission.

