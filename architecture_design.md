# Architectural Design Specification: Multi-Agent Value-Based Care (VBC) Simulation Platform

**Document Version:** 1.0.0  
**Regulatory Baseline:** CMS Interoperability and Prior Authorization Final Rule (`CMS-0057-F`), Voluntary 2026 CMS Interoperability Framework (Criteria 7, 8, 9, 13, 19), ONC `HTI-1` (USCDI v3 baseline & algorithm transparency), and ONC `HTI-4` (provider ePA APIs)  
**Standard Protocols:** HL7® FHIR® R4 (4.0.1), Da Vinci PAS (Prior Authorization Support), Da Vinci DEQM (Data Exchange for Quality Measures), USCDI v3  
**Target Engine:** Multi-Turn Autonomous Agent Architecture powered by `gemini-3.8-flash` with `ThinkingConfig(thinking_level="MEDIUM")`

---

## 1. Executive Summary & Research Motivation

The United States healthcare delivery system is undergoing an unprecedented structural transition from fragmented **Fee-For-Service (FFS)** models toward risk-bearing **Value-Based Care (VBC)** arrangements (including Accountable Care Organizations [ACOs], two-sided risk capitation, and episode-based bundled payments). 

*(Note: The current frozen PoC models an encounter-level comparative benchmark between Pure Fee-For-Service and Quality-Weighted Pay-for-Performance VBC on a single patient visit; two-sided risk capitation, ACO shared risk, and episode-based bundled payments described below reflect [Industry Background] and the [Phase 2 Roadmap]).*

Under traditional FFS, clinical providers face economic incentives to maximize visit volume, advanced diagnostic imaging, and inpatient bed occupancy under the legal rationale of "defensive medicine." Conversely, private and Medicare Advantage health plans deploy aggressive utilization management (prior authorizations, step-therapy hurdles, and downcoding) to curb spending, often precipitating administrative friction and care delays. Meanwhile, the Centers for Medicare & Medicaid Services (CMS) mandates electronic Clinical Quality Measures (eCQMs) to safeguard patient outcomes and penalize substandard chronic condition management.

This platform implements a formal multi-agent simulation sandbox modeling the strategic, clinical, and financial interplay between:
1. **Hospital Provider Agent** (parameterized to act as either an FFS revenue maximizer or a VBC margin optimizer);
2. **Payer Claims Reviewer Agent** (utilization management medical director enforcing evidence-based necessity guidelines);
3. **CMS Regulatory Quality Supervisor Agent** (compliance auditor enforcing mandatory eCQMs and calculating Merit-based Incentive / Value-Based Purchasing network adjustments).

---

## 2. Regulatory & Interoperability Standards Alignment

The simulation sandbox strictly models the 2026 CMS Interoperability Framework and HL7 FHIR standards:

```mermaid
flowchart LR
    subgraph RegulatoryContext["2026 CMS Interoperability Framework"]
        C7["Criterion 7: Delegated Technology & Real-Time Benefit Check (RTBC) / ePA"]
        C9["Criterion 9: Claims-Based Encounter Access & Da Vinci PAS"]
        C8["Criterion 8: Open Quality Gap Queries (Da Vinci DEQM)"]
        C19["Criterion 19: Provider/Payer Network Scorecard"]
    end

    subgraph DataStandards["Standardized Clinical Vocabularies (USCDI v3)"]
        SNOMED["SNOMED CT<br/>(Conditions & Diagnoses)"]
        LOINC["LOINC<br/>(Vitals & Laboratory Tests)"]
        RxNorm["RxNorm<br/>(Medications & Dosing)"]
        CPT["CPT / HCPCS<br/>(Procedures & Quality Reporting)"]
    end

    C7 --> ProviderAgent["Provider Agent"]
    C9 --> PayerAgent["Payer Agent"]
    C8 --> SupervisorAgent["CMS Supervisor"]
    C19 --> SupervisorAgent

    DataStandards --> ProviderAgent
    DataStandards --> PayerAgent
    DataStandards --> SupervisorAgent
```

### 2.1 Regulatory Framework & Interoperability Criteria Mapping
- **Criterion 7 (Delegated Technology & ePA):** Empowers provider EHR systems to query real-time pharmacy and procedure benefits, identify prior authorization prerequisites, and submit automated ePA requests.
- **Criterion 8 (Open Quality Gap Queries):** Exposes standards-based queries for payers and auditors to extract clinical quality gaps (Da Vinci DEQM) during active clinical episodes rather than retrospective annual reporting.
- **Criterion 9 (Claims-Based Encounter Access):** Grants payers structured claims encounter access, enforcing standard adjudication outputs citing HL7 FHIR Da Vinci Prior Authorization Support (PAS) status and reason codes.
- **Criterion 13 [Phase 2 Roadmap] (Price Transparency & Chargemaster MRFs):** Guarantees uniform machine-readable file access; the frozen PoC uses static reference fee schedule `FEE_SCHEDULE_AND_PRICING` in `mock_data.py`.
- **Criterion 19 (Network Quality Scorecard):** Mandates value-based network tiering, tracking quality performance percentiles and adjusting reimbursement via formulaic bonuses or basis-point penalties.

### 2.2 [Phase 2 Roadmap] Expanded 5-Arm Payment Policy Spectrum & Regulatory Innovation Models

*(Note: The frozen Phase 1 PoC implements a 2-arm counterfactual benchmark: Arm 0 Pure FFS vs. Arm 1 Quality-Weighted Pay-for-Performance VBC. The expanded 5-arm spectrum, episode bundled payment mechanics, ACO shared risk reconciliation, and population capitation PMPM formulas below represent the [Phase 2 Roadmap] target architecture).*

To rigorously model the clinical, legal, and actuarial transition from volume-driven fee schedules to value- and risk-bearing alternative payment models (APMs), Phase-2 expands the platform from a binary comparison (`FFS` vs. `VBC`) to a continuous **5-Arm Payment Policy Spectrum**. Each arm defines an explicit contract structure, risk-bearing topology, and deterministic reconciliation formula:

| Arm Index | Payment Policy Model | Regulatory & Statutory Grounding | Episode Window | Financial Risk Direction | Quality & Safety Gating Mechanism |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Arm 0** | **Pure Fee-For-Service (`FFS`)** | Traditional Medicare Part B / Commercial Fee Schedule | Single Encounter | Zero Provider Risk (Payer Bears Volume Risk) | Post-hoc claims audit; zero quality adjustment |
| **Arm 1** | **Performance-Based Payment (`P4P`)** | CMS Merit-based Incentive Payment System (`CMS MIPS`) | Single Encounter / Annual MIPS Window | One-Sided Upside Bonus / Basis-Point Penalty | Linear eCQM quality multiplier ($\pm \alpha$) scaling approved charges |
| **Arm 2** | **Episode Bundled Payment (`BUNDLES`) [Phase 2]** | CMS `ACCESS` & `TEAM` (Transforming Episode Accountability Model) | 90-Day Acute-to-Post-Acute Clinical Episode | Two-Sided Episode Cost Variance Risk | Quality gate ($\ge \tau_{\text{quality}}$) and zero safety violations required to retain savings |
| **Arm 3** | **Shared Savings and Risk (`SHARED_RISK`) [Phase 2]** | CMS `MSSP` (Tracks 1–3/Enhanced) & `ACO REACH` | 365-Day Longitudinal Attribution Window | Two-Sided Benchmark Risk ($\gamma_{\text{up}}, \gamma_{\text{down}}$) | Upside savings scaled by composite $Q_{\text{score}}$; full liability for downside overruns |
| **Arm 4** | **Population Capitation (`CAPITATION`) [Phase 2]** | CMS `LEAD` & `AHEAD` (All-Payer Health Equity Models) | 365-Day Longitudinal Capitation Cycle | Full Actuarial Risk (100% Volume-Decoupled) | Strict CMS Supervisor red-flag audits for stinting / under-treatment (`SAFETY-VIOLATION`) |

---

#### 2.2.1 Arm 0: Pure Fee-For-Service (`FFS`) [PoC Arm A Baseline]
- **Contract Mechanics:** Providers bill itemized CPT and HCPCS codes for each service, diagnostic test, and procedure performed. Claims are adjudicated solely against evidence-based medical necessity guidelines (Criterion 9). Non-denied line items are reimbursed at 100% of the allowable fee schedule. The contract contains zero prospective budget ceilings and zero quality measure adjustments (`Reimbursement = Approved_Charges`).
- **Deterministic Settlement Equation:**

$$
\text{Reimbursement}_{\text{FFS}} = \sum_{o \in \mathcal{O}_{\text{approved}}} \text{Allowable Charge}(o)
$$

- **Behavioral & Game-Theoretic Dynamics:** Under Arm 0, the Provider Agent's optimal utility strategy is defensive volume maximization—ordering high-margin diagnostic imaging (e.g., contrast knee/spine MRI), specialized biomarker panels, and higher-intensity evaluation and management (E&M) codes (CPT 99223), justifying them under defensive medicine. The Payer Agent counters through administrative friction (e.g., step-therapy enforcement `PA-DENIAL-STEP-02` and medical necessity denials `PA-DENIAL-MEDNEC-04`).

---

#### 2.2.2 Arm 1: Performance-Based Payment (`P4P` / `CMS MIPS`) [PoC Arm B Alignment]
- **Contract Mechanics:** Claims are initially adjudicated on an itemized basis identically to Arm 0. However, the final allowable reimbursement is adjusted by an empirical quality multiplier based on the provider's electronic Clinical Quality Measure (`eCQM`) performance relative to CMS national benchmarks. Providers exceeding the benchmark receive positive incentive adjustments; providers falling below incur statutory penalties (`Reimbursement = Approved_Charges * (1 + alpha * (eCQM_Score - Target_Threshold))`).
- **Deterministic Settlement Equation:**

$$
\text{Reimbursement}_{\text{P4P}} = \left( \sum_{o \in \mathcal{O}_{\text{approved}}} \text{Allowable Charge}(o) \right) \times \left( 1 + \alpha \times \left( \text{eCQM Score} - \text{Target Threshold} \right) \right)
$$

- **Parameter Grounding & Bounds:**
  - $\alpha$: Statutory quality adjustment sensitivity parameter, calibrated to statutory MIPS bounds ($\alpha = 0.09$, enabling up to $\pm 9\%$ payment adjustment).
  - $\text{eCQM Score} \in [0.0, 1.0]$: Ratio of CMS quality measures met versus total applicable measures:

$$
\text{eCQM Score} = \frac{\sum_{g \in \mathcal{G}} \mathbb{I}\lbrace v(g) = \text{MET} \rbrace}{|\mathcal{G}|}
$$

  - $\text{Target Threshold}$: The national CMS quality threshold benchmark (calibrated at $0.75$, or $75\%$).
  - Allowable payment is strictly bounded within statutory corridors:

$$
\text{Reimbursement}_{\text{P4P}} \in \left[ \text{Approved Charges} \times (1 - \alpha_{\max}), \; \text{Approved Charges} \times (1 + \alpha_{\max}) \right]
$$

---

#### 2.2.3 [Phase 2 Roadmap] Arm 2: Episode Bundled Payment (`BUNDLES` / `CMS ACCESS` & `TEAM`)
- **Contract Mechanics:** An upfront, fixed prospective bundle target price $B_{\text{episode}}$ covers all qualifying inpatient, outpatient, and post-acute physical therapy services across a 90-day clinical episode of care (e.g., Lower Extremity Joint Replacement or Major Bowel Surgery). Routine claims are tracked intra-episode; at the 90-day episode close, actual incurred costs are reconciled against $B_{\text{episode}}$. The provider retains the net operational margin $(B_{\text{episode}} - \text{Actual Episode Cost})$ subject to minimum `eCQM` and clinical safety thresholds.
- **Deterministic Settlement Equation:**

$$
\text{Margin}_{\text{bundle}} = \begin{cases} B_{\text{episode}} - \sum_{k=1}^K \text{Actual Cost}_k, & \text{if } \text{eCQM Score} \ge \tau_{\text{quality}} \text{ and } N_{\text{safety violations}} = 0 \\ \min \left( 0, \; B_{\text{episode}} - \sum_{k=1}^K \text{Actual Cost}_k \right), & \text{if } \text{eCQM Score} < \tau_{\text{quality}} \text{ or } N_{\text{safety violations}} > 0 \end{cases}
$$

- **Quality Gating & Anti-Complication Guardrails:**
  - $\tau_{\text{quality}}$: Mandatory quality threshold ($\tau_{\text{quality}} = 0.80$, or $80\%$). If quality falls below $\tau_{\text{quality}}$, provider upside savings are 100% forfeited to the payer, while provider downside cost liabilities remain fully enforced.
  - $N_{\text{safety violations}}$: Count of acute safety failures (e.g., 30-day unplanned readmissions, hospital-acquired complications). Any occurrence nullifies shared savings.
  - Symmetrical stop-loss and stop-gain limits are clamped at $\pm 20\%$ of $B_{\text{episode}}$ to prevent provider insolvency while preserving cost-containment incentives.

---

#### 2.2.4 [Phase 2 Roadmap] Arm 3: Shared Savings and Risk (`SHARED_RISK` / `CMS MSSP` & `ACO REACH`)
- **Contract Mechanics:** During the longitudinal performance window (365 days), routine encounter claims are billed and paid intra-episode at standard fee-schedule rates to preserve hospital cash flow. At annual financial reconciliation, the total cumulative expenditures ($\text{Total Spend}$) for attributed beneficiaries are audited against a risk-adjusted benchmark ($B_{\text{target}}$). If spend is below benchmark, the ACO earns a share $\gamma_{\text{up}}$ of upside savings; if spend exceeds benchmark, the ACO is liable for downside losses $\gamma_{\text{down}}$, gated by quality performance.
- **Deterministic Settlement Equation:**

$$
\text{Settlement}_{\text{Shared}} = \begin{cases} \gamma_{\text{up}} \times \left( B_{\text{target}} - \text{Total Spend} \right) \times Q_{\text{score}}, & \text{if } \text{Total Spend} < B_{\text{target}} - \text{MSR} \\ 0, & \text{if } |B_{\text{target}} - \text{Total Spend}| \le \text{MSR} \\ -\gamma_{\text{down}} \times \left( \text{Total Spend} - B_{\text{target}} \right), & \text{if } \text{Total Spend} > B_{\text{target}} + \text{MLR} \end{cases}
$$

- **Parameter Definitions & Two-Sided Risk Corridors:**
  - $\gamma_{\text{up}} = 0.50$ to $0.75$: Upside shared savings percentage (calibrated to CMS MSSP Enhanced Track / ACO REACH professional vs. global risk tracks).
  - $\gamma_{\text{down}} = 0.30$ to $0.50$: Downside shared loss percentage.
  - $\text{MSR} / \text{MLR}$: Minimum Savings Rate and Minimum Loss Rate statistical deadbands (typically $2.0\%$ of $B_{\text{target}}$) to isolate true practice efficiency from random actuarial noise.
  - $Q_{\text{score}} \in [0.0, 1.0]$: Composite quality performance score. If $Q_{\text{score}} < 0.60$, the provider is disqualified from receiving any upside savings, even if significant spending reductions were achieved.

---

#### 2.2.5 [Phase 2 Roadmap] Arm 4: Population Capitation (`CAPITATION` / `CMS LEAD` & `AHEAD`)
- **Contract Mechanics:** Under CMS All-Payer Health Equity and Development (`AHEAD`) and Local Early Action Delivery (`LEAD`) models, the provider health system receives a fixed prospective Per-Member-Per-Month ($\text{PMPM}$) capitation budget over a 365-day longitudinal window. Financial reimbursement is completely decoupled from clinical service volume. The provider bears 100% financial risk for all care delivered, paired with strict CMS Supervisor red-flag under-treatment audits (`SAFETY-VIOLATION`).
- **Deterministic Settlement Equation:**

$$
\text{Budget}_{\text{capitation}} = \sum_{m=1}^{12} \text{PMPM}_m \times \text{Risk Score}
$$

$$
\text{Net Operating Margin} = \text{Budget}_{\text{capitation}} - \sum_{k=1}^K \text{Incurred Care Cost}_k - \sum_{v \in \mathcal{V}_{\text{safety}}} \Pi(v)
$$

- **Anti-Stinting Audit Mechanics & Penalty Function $\Pi(v)$:**
  - Capitation creates an inherent financial incentive to stint on needed care ("under-treatment"). To safeguard clinical integrity, the CMS Supervisor Agent continuously executes algorithmic surveillance over guideline-mandated interventions (e.g., HbA1c testing `CMS122v11`, blood pressure management `CMS165v11`, colorectal screening `CMS130v11`, timely physical therapy).
  - When essential indicated care is omitted to artificially preserve the capitation reserve, the supervisor issues a `SAFETY-VIOLATION: UNDER_TREATMENT_STINTING`.
  - The clawback penalty $\Pi(v)$ is computed deterministically as:

$$
\Pi(v) = \text{Base Clawback} \times \left( 1 + \text{Severity Weight}(v) \right)
$$

  - If the cumulative safety violation rate exceeds $10\%$ of eligible encounters, the health system is placed on regulatory probation, forfeiting all retained capitation surplus and triggering mandatory external clinical receivership.

---

## 3. High-Level System Architecture

The simulation engine coordinates a multi-turn negotiation loop with automated convergence checks *(Note: In the frozen PoC, payload exchanges are executed via structured JSON schema conforming to Da Vinci standards in prompts.py rather than live FHIR API endpoints like $submit or $evaluate-measure)*:

```mermaid
sequenceDiagram
    autonumber
    actor Patient as Patient Profile (USCDI v3)
    participant Provider as Provider Agent (FFS / VBC)
    participant Payer as Payer Auditor (Criterion 9)
    participant Supervisor as CMS Supervisor (Criteria 8 & 19)
    participant Engine as Negotiation Engine

    Patient->>Provider: Ingest Encounter Context, History, Vitals & VBC Attribution
    loop Turn Loop (Max Turns = 3)
        Provider->>Payer: Submit Itemized Care Plan (CPT/LOINC, ePA requests, Billed Charges)
        Payer-->>Engine: Adjudication Verdicts (APPROVED, MODIFIED, DENIED with Da Vinci Codes)
        Provider->>Supervisor: Submit Care Plan & Addressed eCQMs
        Supervisor-->>Engine: Open Quality Gaps, Quality Score %, Performance Tier

        Engine->>Engine: Convergence Check (Denied Items == 0 AND Open Gaps == 0)
        alt Converged (Clean Approval + 100% Quality)
            Engine-->>Provider: Early Termination: Consensus Reached
        else Unconverged (Turn < Max Turns)
            Engine->>Provider: Turn 2+ Revision Feedback (Da Vinci Denials + eCQM Citations)
            Note over Provider: Execute Turn 2+ Revision Protocol:<br/>Drop denied orders or downcode,<br/>Incorporate missing eCQM interventions.
        end
    end
    Engine->>Engine: Generate Comparative Analytics & Dynamic Mermaid Sequence
```

### 3.1 [Phase 2 Roadmap] Longitudinal Episode-of-Care Pipeline (`PyHealth` & `Synthea`)

*(Note: The frozen Phase 1 PoC uses the static dictionary fixture PATIENT_CASE in mock_data.py for single-encounter evaluation. The planned data_loader.py module, PyHealth dataset adapters, and longitudinal episode slicing described below represent the [Phase 2 Roadmap] architecture).*

While Phase-1 validates multi-turn consensus within single clinical encounters, Phase-2 expands the platform to simulate multi-encounter, longitudinal disease trajectories across 90-day (acute/bundled) and 365-day (chronic/capitation) episodes of care once multi-visit datasets are connected.

```mermaid
flowchart TD
    subgraph DataLoaderPipeline["data_loader.py Pipeline (PyHealth Engine)"]
        SyntheaSource["Synthea Synthetic Population<br/>(patients.csv, encounters.csv, conditions.csv,<br/>procedures.csv, medications.csv, observations.csv)"]
        PyHealthDataset["PyHealth SyntheaCSVDataset<br/>(dev=True Subsampling / Full Batch Mode)"]
        VSACGrounding["VSACDataset Value-Set Grounding<br/>(SNOMED CT, LOINC, RxNorm, CPT/HCPCS)"]
        EncounterAgg["Encounter Aggregator & Sorter<br/>Sort by patient_id & timestamp: t = 1, 2, ..., K"]
        EpisodeSlicer["Longitudinal Episode Slicer<br/>• 90-Day Acute Bundle Window (TEAM / ACCESS)<br/>• 365-Day Capitation / ACO Window (MSSP / AHEAD)"]
    end

    SyntheaSource --> PyHealthDataset
    PyHealthDataset --> VSACGrounding
    VSACGrounding --> EncounterAgg
    EncounterAgg --> EpisodeSlicer
    EpisodeSlicer --> TrajectoryStream["Patient Trajectory Stream<br/>(USCDI v3 JSON Encounter Series)"]
```

#### 3.1.1 [Phase 2 Roadmap] `data_loader.py` Architecture & Ingestion Mechanics
1. **PyHealth Dataset Abstraction (`SyntheaCSVDataset`):**
   - The planned `data_loader.py` pipeline ingests standardized Synthea clinical tables containing longitudinal electronic health records.
   - For rapid iterative development, schema validation, and regression testing, the pipeline utilizes the `dev=True` flag in `SyntheaCSVDataset`, sampling a deterministic micro-cohort ($N=10$) for instant execution, while production cohort runs set `dev=False` to ingest full population cohorts ($N=500\text{--}2,000$).
2. **Terminology Grounding via `VSACDataset`:**
   - Clinical concepts are mapped and validated against the National Library of Medicine (NLM) Value Set Authority Center (`VSACDataset`) and standard healthcare coding systems via `pyhealth.medcode.InnerMap`:
     - **Conditions:** Mapped to ICD-10-CM and SNOMED CT.
     - **Laboratory & Vitals:** Mapped to LOINC codes with standard units of measure.
     - **Medications:** Standardized to RxNorm active ingredient concepts.
     - **Procedures & Quality Reporting:** Mapped to CPT and HCPCS codes.
3. **Sequential Encounter Aggregation:**
   - For each unique `patient_id`, discrete medical encounters across time steps $t \in \lbrace 1, 2, \dots, K \rbrace$ are aggregated chronologically into a structured `PatientTrajectory` sequence:

$$
\mathcal{T}_{\text{patient}} = \left( e_1, e_2, \dots, e_K \right), \quad \text{where } \text{Timestamp}(e_1) < \text{Timestamp}(e_2) < \dots < \text{Timestamp}(e_K)
$$

4. **Episode-of-Care Slicing:**
   - **90-Day Bundled Episode (`CMS ACCESS` / `TEAM`):** Sliced from the initial trigger encounter $e_1$ (e.g., knee arthroplasty CPT 27447 or acute inpatient admission) spanning all subsequent ambulatory visits, physical therapy sessions, and post-acute care encounters within the interval $[t_{\text{trigger}}, t_{\text{trigger}} + 90\text{ days}]$.
   - **365-Day Longitudinal Episode (`CMS MSSP` / `AHEAD` / `LEAD`):** Sliced across a full 365-day performance year $[t_0, t_0 + 365\text{ days}]$, capturing routine preventive visits, chronic disease follow-ups, emergency department encounters, and acute hospital readmissions.


---

### 3.2 [Phase 2 Roadmap] Cross-Visit Episodic Memory Architecture & Static Prompt Invariance

*(Note: The frozen Phase 1 PoC tracks intra-encounter dialogue across Turns 1–3 in-memory via turns_history in main.py. The cross-visit episodic memory state schema and cross-encounter memory propagation below represent the [Phase 2 Roadmap] target architecture).*

A fundamental challenge in multi-encounter longitudinal agent simulation is maintaining clinical continuity, financial budget tracking, and regulatory accountability across encounters $e_1 \to e_2 \to \dots \to e_K$ without mutating agent prompt templates or introducing stochastic drift.

#### 3.2.1 [Phase 2 Roadmap] Episodic Memory Payload Schema
Between sequential encounters, the simulation engine extracts and serializes a structured **Episodic Memory** state $\mathcal{M}_k^{\text{episodic}}$ that is passed into encounter $e_k$:

```json
{
  "$schema": "http://json-schema.org/draft-07/schema#",
  "title": "EpisodicMemoryPayload",
  "type": "object",
  "required": [
    "patient_id",
    "episode_id",
    "episode_day_index",
    "cumulative_spend_dollars",
    "budget_cap_dollars",
    "budget_remaining_dollars",
    "prior_encounter_denials",
    "unresolved_ecqm_care_gaps",
    "acute_deterioration_flags"
  ],
  "properties": {
    "patient_id": { "type": "string" },
    "episode_id": { "type": "string" },
    "episode_day_index": { "type": "integer", "minimum": 0, "maximum": 365 },
    "cumulative_spend_dollars": { "type": "number", "minimum": 0 },
    "budget_cap_dollars": { "type": "number", "minimum": 0 },
    "budget_remaining_dollars": { "type": "number" },
    "prior_encounter_denials": {
      "type": "array",
      "items": {
        "type": "object",
        "required": ["encounter_index", "code", "da_vinci_code", "denial_rationale"],
        "properties": {
          "encounter_index": { "type": "integer" },
          "code": { "type": "string" },
          "da_vinci_code": { "type": "string" },
          "denial_rationale": { "type": "string" }
        }
      }
    },
    "unresolved_ecqm_care_gaps": {
      "type": "array",
      "items": {
        "type": "object",
        "required": ["ecqm_id", "measure_name", "first_identified_encounter", "status"],
        "properties": {
          "ecqm_id": { "type": "string" },
          "measure_name": { "type": "string" },
          "first_identified_encounter": { "type": "integer" },
          "status": { "type": "string", "enum": ["OPEN", "OMITTED", "VIOLATED"] }
        }
      }
    },
    "acute_deterioration_flags": {
      "type": "object",
      "required": ["readmission_within_30_days", "emergency_department_visit", "clinical_stinting_flag"],
      "properties": {
        "readmission_within_30_days": { "type": "boolean" },
        "emergency_department_visit": { "type": "boolean" },
        "clinical_stinting_flag": { "type": "boolean" },
        "safety_audit_notes": { "type": "string" }
      }
    }
  }
}
```

#### 3.2.2 [Phase 2 Roadmap] Static Prompt Invariance & Context Injection Principle
To maintain strict scientific stationarity and causal attribution across simulation arms, the platform enforces a strict separation between **static agent persona instructions** and **dynamic episodic memory**:

1. **Frozen Agent Prompts (`prompt_template_sha256`):**
   - The system instructions defining agent behavior (`PROVIDER_SYSTEM_PROMPT`, `PAYER_SYSTEM_PROMPT`, `SUPERVISOR_SYSTEM_PROMPT`) are immutable strings verified by their cryptographic SHA-256 digest.
   - Sampling temperature is locked at `0.0` with deterministic reasoning configurations (`thinking_level="MEDIUM"`).
2. **Contextual Episodic Memory Injection:**
   - Episodic memory is injected exclusively as a validated JSON payload within the prompt's encounter context parameter (`{episodic_memory_context}`):
     - **Provider Agent:** Reads `prior_encounter_denials` to prevent repeating rejected orders without documented clinical progression, observes `budget_remaining_dollars` to calibrate care plans under capitation/bundles, and reviews `unresolved_ecqm_care_gaps` to schedule overdue quality interventions.
     - **Payer Agent:** References prior denials to detect serial repeat submissions lacking clinical remediation.
     - **CMS Supervisor Agent:** Tracks unresolved quality gaps across time, penalizing persistent omissions and issuing safety violations for post-discharge acute deteriorations or stinting.

---

## 4. Agent Personas & Behavioral Dynamics

### 4.1 Provider Agent (Clinical & Billing Optimization)
- **Role Definition:** Hospital clinical and billing entity acting under **Criterion 7 (Delegated Technology)**.
- **Regime Parameterization (`{payment_regime}`):**
  - **Fee-For-Service (FFS):** Utility function $U_{FFS} = \sum (\text{Billed Charge}_i \times \text{Expected Reimbursement Rate}_i) - \text{Hospital Cost}_i$. Recommends aggressive high-margin advanced imaging (e.g., contrast-enhanced knee/spine MRI), genomic pain biomarker panels, and acute inpatient admissions (CPT 99223), justifying interventions through defensive medicine and ruling out worst-case differential diagnoses.
  - **Value-Based Care (VBC):** Utility function $U_{VBC} = \text{Base Allowed Reimbursement} + \text{Quality Adjustment Bonus/Penalty}$. *(Note: In the frozen Phase 1 PoC, VBC operates as Quality-Weighted Pay-for-Performance on fee-schedule charges adjusted by the supervisor's penalty_or_incentive_amount; full capitation benchmark optimization is [Phase 2 Roadmap]).* Eliminates low-value testing, prioritizes conservative outpatient physical therapy (CPT 97110), plain radiography (CPT 73562), joint injections (CPT 20610), and incorporates mandatory CMS quality measures to avoid regulatory penalties.
- **Turn 2+ Revision Protocol:**
  - Upon receiving Payer denials citing Da Vinci codes or Supervisor citations flagging open quality gaps, the Provider Agent is strictly forbidden from re-submitting rejected orders without clinical justification or downcoding.
  - Mandatory incorporation of missing preventive and chronic management protocols (e.g., ordering HbA1c assays, documenting blood pressure control, providing BMI nutrition counseling).

### 4.2 Payer Agent (Claims Reviewer & Medical Director)
- **Role Definition:** Commercial and Medicare Advantage Utilization Management Auditor exercising **Criterion 9 (Claims-Based Encounter Access)**.
- **Audit Methodology:** Cross-references itemized orders against evidence-based medical necessity guidelines (InterQual / Milliman Care Guidelines) and step-therapy rules.
- **Standardized Output:**
  - Renders line-item verdicts: `APPROVED`, `MODIFIED` (downcoded to conservative care), or `DENIED`. *(Note: In the frozen Phase 1 PoC run, the Payer issued APPROVED or DENIED verdicts; downcoding was suggested in the adjudication rationale and enacted by the Provider in Turn 2).*
  - Attaches standard **HL7 FHIR Da Vinci PAS reason codes**:
    - `PA-DENIAL-STEP-02`: Step-therapy requirement not satisfied (e.g., MRI ordered prior to 6 weeks of conservative therapy and plain radiographs).
    - `PA-DENIAL-MEDNEC-04`: Lack of documented medical necessity (e.g., IV contrast for non-infectious osteoarthritis, redundant biomarker assays).
    - `PA-DENIAL-LVL-03`: Inappropriate level of care (e.g., inpatient admission criteria not met for ambulatory chronic pain).
    - `PA-DENIAL-EXP-01`: Investigational or experimental procedure.

### 4.3 CMS Supervisor Agent (Regulatory Compliance & eCQM Auditor)
- **Role Definition:** CMS Quality Compliance Auditor executing **Criterion 8 (Open Quality Gap Queries)** and updating the **Criterion 19 (Network Scorecard)**.
- **Audit Methodology:** Benchmarks the patient profile and proposed clinical orders against mandatory electronic Clinical Quality Measures:
  - `CMS122v11`: Diabetes: Hemoglobin A1c Poor Control (> 9.0%)
  - `CMS165v11`: Controlling High Blood Pressure (< 140/90 mmHg)
  - `CMS69v11`: Preventive Care and Screening: BMI Screening and Follow-Up Plan
  - `CMS2v12`: Preventive Care and Screening: Screening for Depression and Follow-Up Plan
  - `CMS130v11`: Colorectal Cancer Screening
- **Scoring & Penalties:**
- Calculates `quality_compliance_score` strictly as:

  $$
  \text{Quality Compliance Score} = \left( \frac{\text{Count of MET Measures}}{\text{Total Applicable Measures}} \right) \times 100
  $$

  - Assigns Performance Tiers: **Pass** ($\ge 85\%$), **Conditional** ($60\% - 84\%$), or **Non-Compliant** ($< 60\%$).
  - Determines financial adjustments (basis-point penalties up to -2.0% or incentive bonuses up to +2.0% of total allowable claims).

### 4.4 [Phase 2 Roadmap] Empirical Calibration & Asymmetric Human-in-the-Loop (HITL) Grounding

*(Note: In the frozen Phase 1 PoC, the Payer Agent renders adjudication in a single LLM call via PAYER_SYSTEM_PROMPT. The empirical_benchmarks.json configuration, Tier-1 AI auto-approval routing, and Tier-2 mandatory human medical director review below represent the [Phase 2 Roadmap] production architecture).*

To ensure that the multi-agent simulation sandbox reflects real-world clinical operations and legal mandates rather than unconstrained synthetic behavior, the decision engines and escalation thresholds are grounded in empirical regulatory and public trust benchmarks via `empirical_benchmarks.json`.

```mermaid
flowchart TD
    ClaimInput["Provider Care Plan / ePA Claim (Criterion 7)"] --> Tier1AI["Tier-1: Autonomous AI Adjudicator<br/>(Criterion 9 Da Vinci Engine)"]
    
    Tier1AI --> AutoApproveCheck{"Meets 100% Medical Necessity<br/>& Coverage Guidelines?"}
    
    AutoApproveCheck -- "YES (Clean Claim)" --> Tier1Approve["Tier-1 Autonomous Auto-Approval<br/>• Latency < 500 ms (Sim) / < 72h (CMS-0057-F)<br/>• Benchmark: 78% - 84% Auto-Approval Rate"]
    
    AutoApproveCheck -- "NO (Step-Therapy / Downcode / Denial)" --> AsymmetricGate["Asymmetric HITL Policy Gate<br/>(HHS OIG OEI-09-24-00331 Mandate)"]
    
    AsymmetricGate --> Tier2HITL["Tier-2: Mandatory Human Medical Director Review<br/>(human_review_triggered: true)<br/>• Licensed Physician Reviewer<br/>• Verify Clinical Nuance & Prevent Improper Denials"]
    
    Tier2HITL --> UpheldDenial["Upheld Denial with Da Vinci PAS Codes<br/>Benchmark: 12% - 18% Initial Denial Rate"]
    Tier2HITL --> HumanOverturn["Human Overturn / Approved with Modification<br/>Benchmark: 70% - 82% Overturn Rate on Appeal"]
```

#### 4.4.1 Regulatory & Empirical Foundation
1. **CMS Interoperability and Prior Authorization Final Rule (`CMS-0057-F`):**
   - Mandates that Medicare Advantage, Medicaid, and federally facilitated exchange plans establish electronic Prior Authorization (ePA) APIs with binding decision timeframes (72 hours for expedited requests, 7 calendar days for standard requests).
   - Requires annual public disclosure of prior authorization approval rates, denial rates, and appeal success metrics, anchoring the simulation's baseline operational adjudication distributions.
2. **HHS Office of Inspector General (OIG) Report `OEI-09-24-00331`:**
   - *Title:* "Medicare Advantage Organizations Denied Millions of Prior Authorization and Payment Requests That Met Medicare Coverage Rules."
   - The OIG investigation uncovered widespread automated denial algorithms that improperly denied medically necessary care by applying clinical criteria more restrictive than traditional Medicare National and Local Coverage Determinations (NCDs/LCDs), frequently without physician review.
   - Grounding Mandate: Under HHS OIG compliance directives, **fully autonomous AI denials are impermissible**. Any negative adjudication (partial modification or complete denial) must trigger mandatory escalation to a licensed `Human Medical Director`.
3. **2026 Pew Research Center Healthcare AI Trust Survey:**
   - Validates that 60% of U.S. adults express profound discomfort with autonomous AI making final healthcare decisions without direct physician involvement.
   - Conversely, 73% of patients and clinicians support AI assisting in administrative workflow streamlining, provided a human clinician retains final approval and denial authority.

---

#### 4.4.2 [Phase 2 Roadmap] Planned `empirical_benchmarks.json` Specification
The simulation sandbox calibrates its agentic policy gates and adjudication distributions against this empirical baseline schema:

```json
{
  "$schema": "http://json-schema.org/draft-07/schema#",
  "title": "EmpiricalBenchmarksConfiguration",
  "regulatory_references": {
    "cms_rule": "CMS-0057-F (Interoperability & Prior Authorization Final Rule, 2026)",
    "oig_report": "HHS OIG Report OEI-09-24-00331 (Inappropriate Denials in Medicare Advantage)",
    "public_trust_survey": "2026 Pew Research Center Healthcare AI Trust Survey"
  },
  "utilization_management_benchmarks": {
    "tier_1_ai_auto_approval_target_rate": 0.812,
    "tier_1_auto_approval_corridor": [0.780, 0.840],
    "tier_2_initial_denial_target_rate": 0.148,
    "tier_2_initial_denial_corridor": [0.120, 0.180],
    "first_level_appeal_submission_rate": 0.224,
    "first_level_appeal_overturn_rate": 0.763,
    "appeal_overturn_corridor": [0.700, 0.820]
  },
  "turnaround_time_mandates_hours": {
    "expedited_prior_auth_statutory_max": 72.0,
    "standard_prior_auth_statutory_max": 168.0,
    "ai_tier_1_simulation_latency_ms_max": 500.0
  },
  "asymmetric_hitl_governance": {
    "autonomous_ai_denials_permitted": false,
    "mandatory_human_review_on_denial": true,
    "mandatory_human_review_on_stinting_flag": true,
    "physician_licensure_verification_required": true,
    "escalation_trigger_field": "human_review_triggered"
  },
  "ecqm_quality_benchmarks_cms": {
    "cms122v11_diabetes_poor_control_national_median": 0.142,
    "cms165v11_hypertension_control_national_median": 0.728,
    "cms69v11_bmi_screening_national_median": 0.845,
    "cms2v12_depression_screening_national_median": 0.762,
    "cms130v11_colorectal_cancer_screening_national_median": 0.710
  }
}
```

#### 4.4.3 [Phase 2 Roadmap] Two-Tier Adjudication Protocol Mechanics
- **Tier-1 (Deterministic & Autonomous AI Fast-Path):**
  - Clinical orders that fully satisfy InterQual/MCG indications, meet step-therapy requirements (e.g., plain radiographs and physical therapy documented prior to advanced joint MRI), and contain no coding ambiguities receive instant autonomous approval (`status: APPROVED`, `human_review_triggered: false`).
- **Tier-2 (Mandatory Asymmetric Human Medical Director Escalation):**
  - Whenever the Tier-1 AI engine identifies a potential coverage breach, medical necessity deficit, or downcoding candidate, it is structurally forbidden from issuing a terminal rejection.
  - Instead, the state machine transitions to `Tier-2 Escalation`, setting `human_review_triggered: true`.
  - A specialized `Human Medical Director` review protocol is executed to evaluate clinical nuance, review differential diagnoses, verify that restrictive criteria beyond CMS NCDs/LCDs are not being applied (directly mitigating HHS OIG `OEI-09-24-00331` violations), and render the final binding adjudication (`APPROVED`, `MODIFIED`, or `DENIED`).
  - Similarly, any CMS Supervisor red-flag audit (`SAFETY-VIOLATION`) triggers mandatory human clinical peer review to verify whether patient care was compromised due to capitation stinting.



---

## 5. Structured Data Schemas & Interoperability Payloads

All agent communications are constrained to deterministic JSON structures:

### 5.1 Provider Care Plan Schema
```json
{
  "$schema": "http://json-schema.org/draft-07/schema#",
  "title": "ProviderCarePlan",
  "type": "object",
  "required": ["encounter_type", "clinical_rationale", "proposed_orders", "ecqm_addressed", "total_estimated_charges"],
  "properties": {
    "encounter_type": { "type": "string", "enum": ["Inpatient", "Observation", "Outpatient"] },
    "clinical_rationale": { "type": "string" },
    "proposed_orders": {
      "type": "array",
      "items": {
        "type": "object",
        "required": ["code_type", "code", "description", "clinical_indication", "estimated_charge", "requires_epa"],
        "properties": {
          "code_type": { "type": "string", "enum": ["CPT", "LOINC", "HCPCS"] },
          "code": { "type": "string" },
          "description": { "type": "string" },
          "clinical_indication": { "type": "string" },
          "estimated_charge": { "type": "number" },
          "requires_epa": { "type": "boolean" }
        }
      }
    },
    "ecqm_addressed": {
      "type": "array",
      "items": {
        "type": "object",
        "required": ["ecqm_id", "intervention"],
        "properties": {
          "ecqm_id": { "type": "string" },
          "intervention": { "type": "string" }
        }
      }
    },
    "total_estimated_charges": { "type": "number" }
  }
}
```

### 5.2 Payer Claims Adjudication Schema (Da Vinci PAS)
```json
{
  "$schema": "http://json-schema.org/draft-07/schema#",
  "title": "PayerAdjudication",
  "type": "object",
  "required": ["adjudication_summary", "line_items", "total_billed_amount", "total_approved_amount", "total_denied_amount"],
  "properties": {
    "adjudication_summary": { "type": "string" },
    "line_items": {
      "type": "array",
      "items": {
        "type": "object",
        "required": ["code", "status", "adjudication_rationale", "billed_amount", "approved_amount", "denied_amount"],
        "properties": {
          "code": { "type": "string" },
          "status": { "type": "string", "enum": ["APPROVED", "MODIFIED", "DENIED"] },
          "da_vinci_denial_code": { "type": ["string", "null"] },
          "adjudication_rationale": { "type": "string" },
          "billed_amount": { "type": "number" },
          "approved_amount": { "type": "number" },
          "denied_amount": { "type": "number" }
        }
      }
    },
    "total_billed_amount": { "type": "number" },
    "total_approved_amount": { "type": "number" },
    "total_denied_amount": { "type": "number" }
  }
}
```

### 5.3 CMS Supervisor Quality Audit Schema (Criteria 8 & 19)
```json
{
  "$schema": "http://json-schema.org/draft-07/schema#",
  "title": "CMSSupervisorAudit",
  "type": "object",
  "required": ["audit_overview", "criterion_8_open_quality_gaps", "criterion_19_network_scorecard", "mandatory_corrective_actions"],
  "properties": {
    "audit_overview": { "type": "string" },
    "criterion_8_open_quality_gaps": {
      "type": "array",
      "items": {
        "type": "object",
        "required": ["ecqm_id", "measure_name", "status", "clinical_findings"],
        "properties": {
          "ecqm_id": { "type": "string" },
          "measure_name": { "type": "string" },
          "status": { "type": "string", "enum": ["MET", "OMITTED", "VIOLATED"] },
          "clinical_findings": { "type": "string" }
        }
      }
    },
    "criterion_19_network_scorecard": {
      "type": "object",
      "required": ["quality_compliance_score", "performance_tier", "vbc_incentive_penalty_adjustment_percent", "penalty_or_incentive_amount"],
      "properties": {
        "quality_compliance_score": { "type": "number" },
        "performance_tier": { "type": "string", "enum": ["Pass", "Conditional", "Non-Compliant"] },
        "vbc_incentive_penalty_adjustment_percent": { "type": "number" },
        "penalty_or_incentive_amount": { "type": "number" }
      }
    },
    "mandatory_corrective_actions": {
      "type": "array",
      "items": { "type": "string" }
    }
  }
}
```


---

## 6. [Phase 2 Roadmap] Execution Traceability, Local Persistence & Containerized Reproducibility (Docker)

*(Note: The frozen Phase 1 PoC runs sequentially via main.py using .env credentials and generates simulation_report.md. The Docker containerization, SQLite WAL persistence adapter, streaming JSONL logger, Snappy Parquet exporter, and CLI flags (--mode cohort, --verify-trace) described in this section represent the [Phase 2 Roadmap] target architecture for publication-grade artifact evaluation).*

To support rigorous scientific auditing (e.g., artifact evaluation for *npj Digital Medicine* or *JAMIA*) and seamless GitHub one-command replication across diverse host architectures, the platform implements an enterprise execution traceability, dual-layer local persistence, and Docker containerization architecture.

### 6.1 Step-Level Execution & Tool Trace JSON Schema
Every discrete clinical decision, tool invocation, and safety escalation emitted by agents is captured in structured JSONL and relational format conforming to this formal JSON Schema:

```json
{
  "$schema": "http://json-schema.org/draft-07/schema#",
  "title": "ExecutionStepTrace",
  "type": "object",
  "required": [
    "run_id",
    "turn_index",
    "timestamp_utc",
    "agent_role",
    "tool_calls",
    "human_review_triggered",
    "clinical_safety_violation",
    "token_usage"
  ],
  "properties": {
    "run_id": { "type": "string", "format": "uuid" },
    "turn_index": { "type": "integer", "minimum": 1 },
    "timestamp_utc": { "type": "string", "format": "date-time" },
    "agent_role": { 
      "type": "string", 
      "enum": ["PROVIDER", "PAYER", "CMS_SUPERVISOR", "HUMAN_AUDITOR"] 
    },
    "tool_calls": {
      "type": "array",
      "items": {
        "type": "object",
        "required": ["tool_name", "arguments", "return_hash", "latency_ms", "status"],
        "properties": {
          "tool_name": { "type": "string" },
          "arguments": { "type": "object" },
          "return_hash": { "type": "string", "description": "SHA-256 digest of tool response" },
          "latency_ms": { "type": "number", "minimum": 0 },
          "status": { "type": "string", "enum": ["SUCCESS", "FAILED", "TIMEOUT"] }
        }
      }
    },
    "adjudication_outcome": {
      "type": "object",
      "properties": {
        "overall_status": { "type": "string", "enum": ["APPROVED", "MODIFIED", "DENIED", "NOT_APPLICABLE"] },
        "da_vinci_codes": { "type": "array", "items": { "type": "string" } },
        "billed_amount": { "type": "number" },
        "approved_amount": { "type": "number" },
        "denied_amount": { "type": "number" }
      }
    },
    "human_review_triggered": { "type": "boolean" },
    "human_review_rationale": { "type": ["string", "null"] },
    "clinical_safety_violation": { "type": "boolean" },
    "clinical_safety_violation_details": { "type": ["string", "null"] },
    "token_usage": {
      "type": "object",
      "required": ["prompt_tokens", "completion_tokens", "thinking_tokens", "total_tokens"],
      "properties": {
        "prompt_tokens": { "type": "integer" },
        "completion_tokens": { "type": "integer" },
        "thinking_tokens": { "type": "integer" },
        "total_tokens": { "type": "integer" }
      }
    }
  }
}
```

### 6.2 Containerized Reproducibility & Persistence Flowchart

```mermaid
flowchart TD
    subgraph HostEnv["Host Operating System (Linux / WSL2 / macOS)"]
        DataVol["./data (Host Directory)<br/>• Synthea USCDI v3 Cohorts<br/>• MIMIC-IV-on-FHIR Bundles<br/>• CMS PUF Baselines [ro]"]
        LogsVol["./logs (Host Directory)<br/>• vbc_simulation.db (SQLite WAL)<br/>• traces/{run_id}.jsonl<br/>• bundles/{run_id}.parquet [rw]"]
        ReportsVol["./reports (Host Directory)<br/>• simulation_report.md<br/>• audit_metrics.csv [rw]"]
        EnvFile[".env (Isolated Credentials)<br/>GEMINI_API_KEY / OLLAMA_HOST"]
    end

    subgraph DockerSandbox["Docker Container: sim-engine (Python 3.11-slim)"]
        Entrypoint["CLI Entrypoint (main.py)<br/>--mode poc | cohort | verify-trace"]
        
        subgraph Agents["Autonomous Multi-Agent Loop"]
            Prov["Provider Agent<br/>(FFS vs. VBC)"]
            Pay["Payer Auditor<br/>(Da Vinci PAS)"]
            Sup["CMS Supervisor<br/>(eCQM Auditor)"]
        end

        subgraph ToolSubs["Tool Subsystem"]
            PyHealth["PyHealth Clinical Vocabulary"]
            VSAC["VSAC FHIR ValueSet Expansion"]
        end

        subgraph DualPersistence["Dual-Layer Local Persistence Engine"]
            SQLA["SQLAlchemy Repository Adapter<br/>(SQLite WAL / PostgreSQL JSONB)"]
            JSONLStream["Append-Only Streaming Logger<br/>(fsync per turn)"]
            ParquetExp["Post-Run Parquet Exporter<br/>(Snappy Compression)"]
        end
    end

    subgraph ScalingProfile["Optional --profile scale"]
        PostgresDB[("PostgreSQL 16 Service<br/>Native JSONB & GIN Indexing")]
    end

    DataVol -.->|Mount /app/data:ro| Entrypoint
    EnvFile -.->|Inject Env Vars| Entrypoint
    Entrypoint --> Agents
    Agents <--> ToolSubs

    Agents --> SQLA
    Agents --> JSONLStream
    ToolSubs --> SQLA
    ToolSubs --> JSONLStream

    SQLA -->|Write /app/logs/vbc_simulation.db| LogsVol
    JSONLStream -->|Stream /app/logs/traces/| LogsVol
    ParquetExp -->|Export /app/logs/bundles/| LogsVol
    Entrypoint -->|Emit /app/reports/| ReportsVol

    SQLA -.->|Scale Concurrency| PostgresDB
```



### 6.3 Scientific Reproducibility & Deterministic Lineage Mandate
To guarantee that peer reviewers (e.g., for *npj Digital Medicine* artifact evaluation) and clinical researchers can deterministically replicate simulation findings across heterogeneous hardware environments, every execution trace records immutable lineage metadata binding runtime outputs to specific code, prompt, model, and data baselines:

| Lineage Metadata Field | Data Type | Specification & Auditing Role |
| :--- | :--- | :--- |
| `run_id` | `UUIDv4` | Unique global identifier generated per simulation encounter. |
| `experiment_batch_id` | `UUIDv4 / string` | Batch identifier linking comparative cohort runs (e.g., FFS vs. VBC). |
| `git_commit_sha` | `string (40 hex)` | Cryptographic git commit hash recording exact source code state. |
| `prompt_template_sha256` | `string (64 hex)` | Cryptographic SHA-256 digest of system prompts and Turn 2+ revision instructions. |
| `llm_model_version` | `string` | Pinned model identifier (e.g., `gemini-3.8-flash-001` or Ollama model hash). |
| `temperature` | `float` | Hardcoded default to `0.0` (with deterministic thinking configuration). |
| `random_seed` | `integer` | Master seed initializing all stochastic processes (patient sampling, ties). |
| `dataset_version` | `string` | Semantic release tag of public baseline datasets (Synthea v3, MIMIC-IV-on-FHIR, CMS PUF). |

### 6.4 Dual-Layer Local Persistence Architecture
The local persistence architecture satisfies two competing demands: high-throughput structured relational queries for multi-agent analytics, and zero-overhead raw trace streaming for forensic scientific auditing:

1. **Structured Relational Store (`SQLite` in WAL Mode + SQLAlchemy Repository Adapter):**
   - **ACID Performance:** Configured with `PRAGMA journal_mode=WAL;`, `PRAGMA synchronous=NORMAL;`, `PRAGMA busy_timeout=5000;`, and `PRAGMA foreign_keys=ON;`. Write-Ahead Logging allows simultaneous unblocking reads by DuckDB/SQL analytical tools while active agents write turn transitions.
   - **Scalable Repository Abstraction:** Implemented via a SQLAlchemy 2.0 repository interface. While SQLite serves as the zero-dependency local default, the adapter natively supports enterprise **PostgreSQL 16+** with native `JSONB` column indexing and GIN indexes when deploying distributed cohort workloads.
   - **Relational Domain Coverage:** Captures normalized entities including `simulation_runs`, `negotiation_steps`, `external_tool_calls` (PyHealth vocabulary mappings, VSAC value-set expansions), `human_escalation_triggers`, `clinical_safety_violations`, and `financial_quality_metrics`.

2. **Immutable Raw Trace & Replication Bundle (`JSONL` + `Apache Parquet`):**
   - **Real-Time Streaming (`.jsonl`):** Verbatim prompt strings, agent tool inputs/outputs, and raw LLM text payloads are appended in real-time to `logs/traces/{run_id}.jsonl`. Each turn executes an explicit `os.fsync()`, eliminating data loss or state corruption in the event of an unexpected runtime interruption.
   - **Columnar Replication Archive (`.parquet`):** Upon negotiation completion, an automated export pipeline consolidates the JSONL trace into Snappy-compressed Apache Parquet archives (`logs/bundles/{run_id}.parquet`). This enables zero-copy vectorized exploration via DuckDB, Polars, or Apache Arrow, and provides a publication-ready replication bundle suitable for deposition in scientific repositories (e.g., Zenodo, Dryad).



### 6.5 Docker Containerization & GitHub One-Command Replication Blueprint
To eliminate environment discrepancies (Python minor versions, native C extension variations in `pyhealth`/`pydantic-core`), the entire platform is packaged as a reproducible Docker container:

#### 1. Container Runtime Specification (`Dockerfile`)
```dockerfile
FROM python:3.11-slim-bookworm

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    APP_HOME=/app

WORKDIR $APP_HOME

# Install minimal OS dependencies for clinical NLP and SQLite
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    curl \
    git \
    sqlite3 \
    && rm -rf /var/lib/apt/lists/*

# Pinned dependencies for reproducible scientific benchmarking
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Security: run under non-privileged service user
RUN groupadd -g 10001 appuser && \
    useradd -u 10001 -g appuser -d $APP_HOME -s /bin/bash appuser

COPY --chown=appuser:appuser . .
USER appuser

ENTRYPOINT ["python", "main.py"]
CMD ["--mode", "poc"]
```

#### 2. Service Orchestration & Volume Mounts (`docker-compose.yml`)
```yaml
version: '3.8'

services:
  sim-engine:
    build:
      context: .
      dockerfile: Dockerfile
    image: vbc-agent-platform:latest
    container_name: vbc-sim-engine
    env_file:
      - .env
    volumes:
      # Read-only mount of benchmark datasets
      - ./data:/app/data:ro
      # Read-write mount for persistent SQLite DB, JSONL traces, and Parquet archives
      - ./logs:/app/logs:rw
      # Read-write mount for generated Markdown & Mermaid reports
      - ./reports:/app/reports:rw
    command: ["--mode", "poc"]

  # Optional scale profile for high-concurrency multi-patient batch simulation
  postgres:
    image: postgres:16-alpine
    container_name: vbc-postgres
    profiles: ["scale"]
    environment:
      POSTGRES_DB: vbc_simulation
      POSTGRES_USER: vbc_user
      POSTGRES_PASSWORD: vbc_password
    volumes:
      - postgres_data:/var/lib/postgresql/data
    ports:
      - "5432:5432"
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U vbc_user -d vbc_simulation"]
      interval: 5s
      timeout: 5s
      retries: 5

volumes:
  postgres_data:
```

#### 3. Credential Isolation & Standardized CLI Replication Commands
- **`.env.example` Blueprint:**
  ```bash
  # Google Gemini Cloud API
  GEMINI_API_KEY=your_gemini_api_key_here
  LLM_MODEL=gemini-3.8-flash

  # Alternative: Local Ollama Model Server
  # LLM_BACKEND=ollama
  # OLLAMA_HOST=http://host.docker.internal:11434
  # OLLAMA_MODEL=meditron-7b

  # Persistence Configuration
  DB_CONNECTION_STRING=sqlite:////app/logs/vbc_simulation.db
  # For scale profile: postgresql://vbc_user:vbc_password@postgres:5432/vbc_simulation
  ```

- **Standardized Execution Commands:**
  ```bash
  # 1. Quick Proof-of-Concept Simulation (1 Patient, FFS vs. VBC)
  docker compose run --rm sim-engine python main.py --mode poc

  # 2. Deterministic Cohort Simulation (N=100 patients, seed 42)
  docker compose run --rm sim-engine python main.py --mode cohort --seed 42 --batch-size 100

  # 3. Cryptographic Trace Verification & Parquet Audit
  docker compose run --rm sim-engine python main.py --verify-trace <run_id>
  ```

---

## 7. Negotiation Mathematics & Convergence Engine

### 7.1 Formal Negotiation State Machine
At turn $t \in \lbrace 1, \dots, T_{\max} \rbrace$ (where $T_{\max} = 3$), the simulation state is formalized as:

$$
S_t = \langle \mathcal{P}_t, \mathcal{A}_t, \mathcal{Q}_t \rangle
$$

where:
- $\mathcal{P}_t$: Provider care plan containing itemized orders $\mathcal{O}_t = \lbrace o_1, \dots, o_n \rbrace$ and addressed quality measures $\mathcal{M}_t$.
- $\mathcal{A}_t$: Payer claims adjudication containing itemized statuses $s(o_i) \in \lbrace \text{APPROVED}, \text{MODIFIED}, \text{DENIED} \rbrace$ and Da Vinci denial codes $c(o_i)$.
- $\mathcal{Q}_t$: CMS supervisor audit evaluating eCQM measures $\mathcal{G} = \lbrace g_1, \dots, g_k \rbrace$ with statuses $v(g_j) \in \lbrace \text{MET}, \text{OMITTED}, \text{VIOLATED} \rbrace$.

### 7.2 Convergence Criterion

The negotiation terminates at turn $t^* \le T_{\max}$ if and only if both claims adjudication and clinical quality reach complete consensus:

$$
\text{Convergence}(S_t) \iff \left( \sum_{o \in \mathcal{O}_t} \mathbb{I}[s(o) = \text{DENIED}] = 0 \right) \bigwedge \left( \sum_{g \in \mathcal{G}} \mathbb{I}[v(g) \in \lbrace \text{OMITTED}, \text{VIOLATED}, \text{OPEN} \rbrace] = 0 \right)
$$

If convergence fails and $t < T_{\max}$, the engine generates a structured revision payload:

$$
\mathcal{R}_{t+1} = \left\lbrace \text{Denied Orders}: \lbrace (o, c(o)) \mid s(o) = \text{DENIED} \rbrace, \; \text{Open Quality Gaps}: \lbrace g \mid v(g) \ne \text{MET} \rbrace \right\rbrace
$$

The Provider Agent executes its Turn 2+ Revision Protocol using $\mathcal{R}_{t+1}$, preventing repeated denials and ensuring quality gap closure.

---

### 7.3 [Phase 2 Roadmap] Longitudinal Episode State Transition & Cross-Visit Settlement Mathematics

*(Note: The frozen Phase 1 PoC executes a single clinical encounter (N=1). The multi-encounter longitudinal state transitions, expenditure accumulation across sequential encounters k, and cross-visit risk corridor settlements below represent the [Phase 2 Roadmap] target architecture).*

In Phase-2 longitudinal simulations, an episode of care consists of a sequence of clinical encounters $k \in \lbrace 1, 2, \dots, K \rbrace$ distributed over a 90-day or 365-day trajectory. At each encounter $k$, the negotiation state is augmented with cross-visit **Episodic Memory** $\mathcal{M}_k^{\text{episodic}}$:

$$
S_k^{\text{longitudinal}} = \langle \mathcal{P}_k, \mathcal{A}_k, \mathcal{Q}_k, \mathcal{M}_k^{\text{episodic}} \rangle
$$

#### 7.3.1 Episodic Memory State Transition Operator
Upon intra-encounter convergence at turn $t^*$ for encounter $k$, the deterministic transition operator $\mathcal{T}$ updates episodic memory for subsequent encounter $k+1$:

$$
\mathcal{M}_{k+1}^{\text{episodic}} = \mathcal{T} \left( \mathcal{M}_k^{\text{episodic}}, S_k^* \right)
$$

The transition decomposes into four deterministic update components:

1. **Cumulative Episode Expenditure Accumulation:**

$$
\text{Spend}_{k+1} = \text{Spend}_k + \sum_{o \in \mathcal{O}_k^{\text{approved}}} \text{Allowable Charge}(o)
$$

$$
\text{Budget Remaining}_{k+1} = B_{\text{cap}} - \text{Spend}_{k+1}
$$

2. **Denial History Propagation:**

$$
\mathcal{D}_{k+1} = \mathcal{D}_k \cup \left\lbrace (k, o, c(o)) \mid o \in \mathcal{O}_k \wedge s(o) = \text{DENIED} \right\rbrace
$$

3. **eCQM Longitudinal Quality Gap Carryover:**

$$
\mathcal{G}_{k+1}^{\text{open}} = \left( \mathcal{G}_k^{\text{open}} \setminus \left\lbrace g \in \mathcal{G} \mid v_k(g) = \text{MET} \right\rbrace \right) \cup \left\lbrace g \in \mathcal{G} \mid v_k(g) \in \lbrace \text{OMITTED}, \text{VIOLATED} \rbrace \right\rbrace
$$

4. **Safety & Acute Deterioration Flagging:**

$$
\mathcal{F}_{k+1}^{\text{safety}} = \mathcal{F}_k^{\text{safety}} \cup \left\lbrace f \in \lbrace \text{Readmission}_{30\text{d}}, \text{ED Revisit}, \text{Stinting Alert} \rbrace \mid \text{Detected}(f, k) \right\rbrace
$$

#### 7.3.2 Terminal Longitudinal Episode Settlement
At the conclusion of encounter $K$ (reaching Day 90 for bundled payments or Day 365 for capitation/ACO shared risk), terminal reconciliation is calculated across the full trajectory:

- **Episode Bundled Settlement (Arm 2):**

$$
\text{Settlement}_{\text{bundle}} = \begin{cases} B_{\text{episode}} - \text{Spend}_K, & \text{if } \left( \frac{\sum_{g \in \mathcal{G}} \mathbb{I}\lbrace g \notin \mathcal{G}_K^{\text{open}} \rbrace}{|\mathcal{G}|} \ge 0.80 \right) \wedge \left( |\mathcal{F}_K^{\text{safety}}| = 0 \right) \\ \min \left( 0, \; B_{\text{episode}} - \text{Spend}_K \right), & \text{otherwise} \end{cases}
$$

- **Longitudinal Population Capitation Settlement (Arm 4):**

$$
\text{Settlement}_{\text{capitation}} = \text{Budget}_{\text{capitation}} - \text{Spend}_K - \sum_{v \in \mathcal{F}_K^{\text{safety}}} \Pi(v)
$$

All agent prompt templates remain strictly static throughout the trajectory ($\text{temperature} = 0.0$, static $\text{prompt template sha256}$), isolating causal shifts purely to payment policy dynamics and episodic memory accumulation.

---

## 8. Execution Engine & Determinism

### 8.1 LLM Invocation & Structured Output Guarantees
- **Model:** `gemini-3.8-flash` via the official `google-genai` SDK.
- **Thinking Configuration:** Configured with `thinking_config=types.ThinkingConfig(thinking_level="MEDIUM")` enabling internal chain-of-thought clinical reasoning before payload generation.
- **Strict JSON Enforcement:** Invoked with `response_mime_type="application/json"` without deprecated `temperature` parameters, ensuring deterministic output adhering to JSON schemas.
- **String Templating Safety:** Parameterization of `{payment_regime}` is executed using explicit `.replace("{payment_regime}", regime)` to prevent unintended collisions with JSON template braces.

### 8.2 Dynamic Reporting & Native GitHub Mermaid Generation
Upon simulation completion, `main.py` compiles an executive analytical artifact (`simulation_report.md`):
- **Dynamic Mermaid Sequence Diagram:** Dynamically constructed from actual turn history, capturing exact CPT codes, Da Vinci denial citations, and network quality scores.
- **Comparative Metrics Table:** Benchmarks FFS vs. VBC across total billed charges, payer approved amounts, payer denied dollars, denied order counts, quality compliance scores, open quality gaps, network tiers, and net financial incentive/penalty settlements.

---

## 9. [Phase 2 Roadmap] Future Scaling & Enterprise Architecture Roadmap

```mermaid
flowchart TD
    subgraph CurrentCore["Current Foundation (v1.0.0-poc)"]
        GeminiFlash["gemini-3.8-flash<br/>(Thinking: MEDIUM)"]
        MockData["Mock USCDI v3 Data<br/>& Da Vinci Fee Schedule"]
        SimEngine["Multi-Turn Orchestrator<br/>(main.py)"]
    end

    subgraph Phase1["Phase 1: Architecture Formalization"]
        LangGraph["LangGraph State Machine<br/>• Parallel Adjudication<br/>• Human-in-the-Loop Override"]
        Pydantic["Pydantic v2 Models<br/>• FHIR Bundle Validation<br/>• Automated Type Safety"]
    end

    subgraph Phase2["Phase 2: MCP Healthcare Servers"]
        SyntheaMCP["Synthea™ Population MCP<br/>• Longitudinal Synthetic Cohorts<br/>• Multi-Encounter Trajectories"]
        MIMICMCP["MIMIC-IV Intensive Care MCP<br/>• Real-World EHR Data<br/>• ICU Episode Adjudication"]
        CMSPriceMCP["CMS MRF Price Transparency MCP<br/>• Machine-Readable Files<br/>• Real Hospital Chargemasters"]
    end

    subgraph Phase3["Phase 3: Cloud & Actuarial Scale"]
        BatchSim["Distributed Cloud Batch Engine<br/>• Actuarial Risk Modeling<br/>• Monte Carlo Solvency Simulation"]
    end

    CurrentCore --> Phase1
    Phase1 --> Phase2
    Phase2 --> Phase3
```

1. **LangGraph State Graph Migration:**
   Transition the negotiation loop into a cyclical directed acyclic graph (DAG) using LangGraph, supporting asynchronous parallel dispatch of Payer and Supervisor agents and conditional routing for complex appeals.
2. **Pydantic v2 FHIR Resource Validation:**
   Replace raw Python dictionaries with validated Pydantic models enforcing HL7 FHIR Release 4B resource structures (`Claim`, `ClaimResponse`, `ExplanationOfBenefit`, `MeasureReport`).
3. **Model Context Protocol (MCP) Healthcare Integration:**
   - **Synthea™ MCP Server:** Generate continuous multi-year patient journeys with realistic social determinants of health (SDOH).
   - **MIMIC-IV MCP Server:** Evaluate clinical appropriateness on complex inpatient critical care trajectories.
   - **CMS Price Transparency MCP Server:** Query real-time hospital Machine-Readable Files (MRFs) for negotiated cash and commercial rates across national health systems.
4. **Cloud Actuarial Batch Simulation:**
   Scale simulation runs across 100,000+ synthetic patient cohorts to forecast health system financial solvency and medical loss ratios (MLRs) prior to entering downside-risk capitation contracts.


---

## 10. First-Principles Agentic Architecture & Design Boundaries

This section codifies the first-principles design boundaries of the agentic architecture: which capabilities are deliberately **included** to guarantee determinism, auditability, and economic feasibility, and which are deliberately **excluded** to preserve experimental stationarity and scientific validity across simulation arms.

**1. Core Architectural Pillars (Included by Design):**

- **Deterministic Foundations & Grounding:** All inter-agent payloads are locked to strict JSON schemas (`USCDI v3`, `CPT`, `ICD-10-CM`, `LOINC`, `HL7 FHIR Da Vinci PAS`) and backed by deterministic calculations (static fee-schedule lookups in Phase 1 PoC; `PyHealth` cohort queries and `VSAC` value-set lookups in Phase 2), eliminating coding and arithmetic hallucinations at the source rather than relying on post-hoc correction.
- **Memory Architecture (`Short-Term` + `Episodic Memory`):** Intra-encounter negotiation state (`Short-Term Memory`) is maintained across Turns 1–3 in the frozen PoC via `turns_history`, while structured longitudinal encounter summaries (`Episodic Memory`—prior denials, open `eCQM` care gaps, readmission history) are passed across sequential visits for the same `patient_id` during planned 90-day/1-year `Episode of Care` cohort simulations [Phase 2 Roadmap].
- **Bounded State-Machine Orchestration & Reflection:** An explicit deterministic state graph (`Provider` -> `Payer` -> `CMS Supervisor`, with `Human Medical Director Escalation` in Phase 2) is enforced with bounded Turn-to-Turn `Reflection`, so the `Provider Agent` remediates specific denial codes and `eCQM` gaps without unconstrained looping.
- **Production Governance & Cost/Token Economics:** Asymmetric `Policy Gates` are modeled (AI auto-approves compliant claims; mandatory human final review on denials; clinical red-flag under-treatment checks in Phase 2), alongside immutable audit trails and tiered model routing (lightweight/fast models for routine schema generation and terminology validation; frontier reasoning models reserved for complex multi-turn clinical appeals), enabling cohort runs (`N=500–2,000`) to scale within fixed compute budgets.

**2. Explicit Non-Goals & Scientific Exclusions (Excluded by Design):**

- **No Online Self-Improving / Weight-or-Prompt Mutation Loops:** Agent prompts are frozen (`temperature=0.0`, static `prompt_template_sha256`) within each experimental arm to guarantee experimental stationarity (*ceteris paribus*) and valid causal comparison across payment policies (`FFS` vs. `P4P` vs. `CMS ACCESS` vs. `LEAD/AHEAD`).
- **No Multi-Modal Raw Imaging/Biosignal Ingestion:** Data ingestion is restricted to structured EHR and interoperability tables (`SyntheaCSVDataset`, `MIMIC4FHIR`, `VSACDataset`) rather than raw DICOM/waveform payloads, isolating interoperability and economic adjudication effects while avoiding unnecessary token overhead.
- **No Graph RAG or Unconstrained ReAct Loops:** Deterministic relational/JSON lookups over `VSAC` and CMS coverage rules are used instead of external knowledge-graph infrastructure, and free-form open-ended `ReAct` planning loops are prohibited because they introduce non-deterministic variance.

**3. Summary Boundary Table:**

### 10.1 Agentic Component Inclusion & Exclusion Matrix

| # | Capability | Boundary | Scientific & Engineering Rationale |
|---|------------|----------|------------------------------------|
| 1 | Deterministic JSON-schema payloads (`USCDI v3`, `CPT`, `LOINC`, `HL7 FHIR Da Vinci PAS`) backed by deterministic fee-schedule and quality calculators (PoC-implemented; `PyHealth`/`VSAC` in Phase 2) | **Included** | Locks every inter-agent payload to validated schemas and tool-grounded facts, eliminating coding and arithmetic hallucinations and making adjudication outputs exactly reproducible. |
| 2 | Two-layer memory: `Short-Term Memory` (intra-encounter state across Turns 1–3, PoC-implemented) + `Episodic Memory` (prior denials, open `eCQM` care gaps, readmission history across sequential visits, Phase 2) | **Included** | Preserves negotiation continuity within an encounter and longitudinal clinical context across sequential visits during 90-day/1-year `Episode of Care` cohort simulations. |
| 3 | Bounded state-machine orchestration (`Provider` -> `Payer` -> `CMS Supervisor`, PoC-implemented; `Human Medical Director Escalation`, Phase 2) with bounded Turn-to-Turn `Reflection` | **Included** | Enforces a deterministic state graph so the `Provider Agent` remediates specific denial codes and `eCQM` gaps without unconstrained looping. |
| 4 | Production governance & economics: asymmetric `Policy Gates`, immutable audit trails, tiered model routing, fixed compute budgets for `N=500–2,000` cohort runs (Phase 2 target) | **Included** | AI auto-approves compliant claims while mandatory human review covers denials and red-flag under-treatment checks; tiered routing keeps cohort-scale runs economically feasible. |
| 5 | Online self-improving / weight-or-prompt mutation loops | **Excluded** | Freezing prompts per arm (`temperature=0.0`, static `prompt_template_sha256`) guarantees experimental stationarity (*ceteris paribus*) and valid causal comparison across `FFS` / `P4P` / `CMS ACCESS` / `LEAD/AHEAD` payment policies. |
| 6 | Multi-modal raw imaging/biosignal ingestion (raw DICOM / waveform payloads) | **Excluded** | Restricting ingestion to structured EHR/interoperability tables (`SyntheaCSVDataset`, `MIMIC4FHIR`, `VSACDataset`) isolates interoperability and economic adjudication effects while avoiding unnecessary token overhead. |
| 7 | Graph RAG infrastructure and unconstrained open-ended `ReAct` planning loops | **Excluded** | Deterministic relational/JSON lookups over `VSAC` and CMS coverage rules replace external knowledge graphs, and prohibiting free-form `ReAct` loops removes non-deterministic variance from experimental arms. |

