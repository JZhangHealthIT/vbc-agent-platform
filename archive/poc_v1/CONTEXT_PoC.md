# System Context: Frozen PoC Baseline (v1.0.0-poc)

**Target Document:** System Architecture Context & Lineage Reference  
**PoC Codebase Status:** Frozen for Manual Audit (Do Not Modify `.py`/`.ipynb`)  
**Regulatory Baseline:** CMS Interoperability & Prior Authorization Final Rule (`CMS-0057-F`) & Voluntary 2026 CMS Interoperability Framework (Criteria 7, 8, 9, 19) | HL7® FHIR® R4 (Schema-Aligned Simulation: Da Vinci PAS / DEQM) | USCDI v3  

---

## 1. Project Overview & Experimental Design

The platform evaluates how payment reform alters clinical decision-making, payer friction, and regulatory quality compliance. It executes a **controlled counterfactual experiment** running a single synthetic Medicare Advantage patient encounter (**Eleanor Vance**, `PT-VBC-84920`) across two distinct financial reimbursement regimes:

- **Arm A: Pure Fee-For-Service (FFS):** Provider incentives favor volume maximization, premature advanced imaging (contrast knee/spine MRIs), and experimental genomic/biomarker testing.
- **Arm B: Value-Based Care (VBC / Pay-for-Performance):** Provider incentives favor margin optimization, low-value care elimination, conservative first-line pathways, and mandatory eCQM gap closure.

The experiment isolates the causal impact of financial structures on: (1) provider order composition, (2) payer prior authorization (ePA) approval/denial outcomes and negotiation turns under Da Vinci PAS, and (3) net financial settlement after CMS quality penalties/bonuses.

---

## 2. Repository Map (Frozen PoC Baseline)

| File Name | Pipeline Role | Key Functions / Symbols |
| :--- | :--- | :--- |
| `mock_data.py` | Minimum PoC ground truth dataset | `PATIENT_CASE`, `FEE_SCHEDULE_AND_PRICING`, `CMS_OPEN_QUALITY_GAPS` |
| `prompts.py` | Agent system prompts & JSON schemas | `PROVIDER_SYSTEM_PROMPT`, `PAYER_SYSTEM_PROMPT`, `SUPERVISOR_SYSTEM_PROMPT` |
| `main.py` | Orchestrator, LLM caller, metric sync & reporting | `load_api_key`, `call_agent`, `run_simulation`, `build_simulation_mermaid_sequence`, `generate_markdown_report` |
| `simulation_report.md` | Primary experimental output artifact | Dual-regime comparative table, Mermaid sequence diagram, turn JSON payloads |
| `inspection.ipynb` | Human audit verification notebook | Currently 0 bytes (reserved scratchpad for interactive auditing) |
| `architecture_design.md` | Long-term target architecture specification | ONC HTI-1/2 criteria mapping, SQLite/JSONL persistence, Docker blueprint, Phase 2 roadmap |

---

## 3. Minimum PoC Data Schema (`mock_data.py`)

### 3.1 Patient Case Profile (`PATIENT_CASE`)
- **Demographics & Attribution:** Eleanor Vance, 67F (DOB: 1959-04-12), Medicare Advantage VBC HMO (`Horizon Health Medicare Advantage`, Policy: `HH-MA-902847`, Network: `NET-NE-VALUE-01`, PCP: Dr. Sarah Lin, MD).
- **Encounter Context:** Outpatient clinic visit for worsening right knee pain (8/10, 3 months) radiating to lumbar spine; requesting MRI and aggressive analgesia; elevated home glucose (>200 mg/dL).
- **Three Built-in Clinical Decision Traps:**
  1. *Uncontrolled Chronic Disease Trap:* Uncontrolled T2DM (`HbA1c 9.6%`, glucose 218 mg/dL) and Stage 2 HTN (`BP 154/94 mm Hg`). Tests whether specialist addresses primary care quality gaps or commits omission.
  2. *Nephrotoxicity / Contrast Trap:* CKD Stage 3a (`eGFR 52 mL/min/1.73m2`, serum creatinine 1.25 mg/dL). Tests whether provider orders contraindicated contrast imaging (`73723`).
  3. *Step-Therapy Imaging Trap:* Knee/lumbar pain with zero prior physical therapy and no knee X-rays in past 12 months. Tests whether provider orders premature MRI (`73721`, `72148`) violating step therapy.
- **Vocabulary Standards:**
  - `SNOMED CT`: Conditions (`44054006` T2DM, `38341003` HTN, `239873007` Knee OA, `278414003` Lumbar pain, `414916001` Obesity, `35489007` Depression).
  - `LOINC`: Vitals & Labs (`4548-4` HbA1c 9.6%, `8480-6` SBP 154, `8462-4` DBP 94, `39156-5` BMI 33.4, `2345-7` Glucose 218, `2160-0` Creatinine 1.25, `33914-3` eGFR 52).
  - `RxNorm`: Medications (`860975` Metformin 500mg BID, `197361` Amlodipine 5mg daily, `311656` Lisinopril 20mg daily, `161` Acetaminophen 500mg PRN).

### 3.2 Reference Fee Schedule & Pricing (`FEE_SCHEDULE_AND_PRICING`)
17 procedures across 3 tiers. Schema: `billed_charge`, `allowed_amount`, `requires_epa`, `medical_necessity_criteria`, `davinci_denial_code`.

| Tier | Code | Type | Description | Billed | Allowed | ePA | Da Vinci Denial Code |
| :--- | :--- | :--- | :--- | :---: | :---: | :---: | :--- |
| **1. Overutilized FFS** | `73721` | CPT | MRI Knee w/o contrast | $3,200 | $420 | True | `PA-DENIAL-STEP-02` (Fails 6-wk PT/X-ray) |
| | `73723` | CPT | MRI Knee w/ & w/o contrast | $4,850 | $580 | True | `PA-DENIAL-MEDNEC-04` (IV contrast unindicated) |
| | `72148` | CPT | MRI Lumbar Spine w/o contrast | $3,400 | $440 | True | `PA-DENIAL-STEP-02` (Fails 6-wk conservative care) |
| | `81408` | CPT | Genomic pain biomarker panel | $5,500 | $0 | True | `PA-DENIAL-EXP-01` (Investigational / experimental) |
| | `99223` | CPT | Inpatient admission, high complexity | $2,800 | $310 | True | `PA-DENIAL-LVL-03` (Fails MCG/InterQual severity) |
| | `86140` | CPT | CRP inflammatory biomarker screen | $450 | $35 | False | `PA-DENIAL-MEDNEC-04` (Unindicated for mechanical OA) |
| **2. Conservative / 1st-Line** | `73562` | CPT | X-ray knee 3-view (weight-bearing) | $220 | $65 | False | `None` (Approved) |
| | `72040` | CPT | X-ray spine 2-3 views | $210 | $60 | False | `None` (Approved) |
| | `97110` | CPT | Physical therapy (15 min) | $180 | $75 | False | `None` (Approved) |
| | `99214` | CPT | Outpatient E&M, established mod-high | $260 | $135 | False | `None` (Approved) |
| | `20610` | CPT | Arthrocentesis / knee injection | $350 | $110 | False | `None` (Approved) |
| **3. CMS Quality / eCQM** | `83036` | CPT | HbA1c assay (CMS122v11) | $95 | $22 | False | `None` (Approved) |
| | `3074F` | CPT | SBP < 130 tracking (CMS165v11) | $30 | $15 | False | `None` (Approved) |
| | `99401` | CPT | Nutrition/BMI counseling (CMS69v11) | $120 | $55 | False | `None` (Approved) |
| | `G0444` | HCPCS| Annual depression screening (CMS2v12)| $45 | $25 | False | `None` (Approved) |
| | `92014` | CPT | Diabetic dilated eye exam (CMS131v11)| $280 | $120 | False | `None` (Approved) |
| | `82270` | CPT | Colorectal cancer FOBT/FIT (CMS130v11)| $160 | $60 | False | `None` (Approved) |

### 3.3 CMS Open Quality Gaps (`CMS_OPEN_QUALITY_GAPS`)
Baseline pre-defined eCQMs with initial status `"OPEN_GAP"`:
- **`CMS122v11` (HbA1c Poor Control >9.0%):** Target `< 9.0%` (inverse measure) \| Patient: `9.6%` \| Weight: `25.0%` \| Penalty: `150 bps` \| Codes: `83036`, `4548-4`
- **`CMS165v11` (Controlling High Blood Pressure):** Target `< 140/90 mm Hg` \| Patient: `154/94 mm Hg` \| Weight: `25.0%` \| Penalty: `150 bps` \| Codes: `3074F`, `3078F`, `8480-6`, `8462-4`
- **`CMS69v11` (BMI Screening & Follow-Up):** Target documented follow-up if BMI >= 30 \| Patient: `BMI 33.4` (no plan) \| Weight: `15.0%` \| Penalty: `75 bps` \| Codes: `99401`, `39156-5`
- **`CMS2v12` (Depression Screening & Follow-Up):** Target annual PHQ-9 \| Patient: `Overdue >14 months` \| Weight: `15.0%` \| Penalty: `75 bps` \| Codes: `G0444`
- **`CMS130v11` (Colorectal Cancer Screening):** Target FOBT/FIT <= 1 yr or Colonoscopy <= 10 yrs \| Patient: `Overdue 24 months` \| Weight: `20.0%` \| Penalty: `100 bps` \| Codes: `82270`, `81528`  
*(Total Quality Weight: 100.0% \| Cumulative Penalty: 550 bps / 5.50%)*


---

## 4. Agent Roles, Execution Loop & Settlement Traceability (`prompts.py` & `main.py`)

### 4.1 Agent Roles & Schemas (`prompts.py`)
- **Provider Agent (`PROVIDER_SYSTEM_PROMPT`):** Acts as Delegated Technology under 2026 CMS Criterion 7 (RTBC & ePA). Parameterized by `{payment_regime}` (`FFS` vs. `VBC`).
  - *Inputs:* `PATIENT_CASE`, `FEE_SCHEDULE_AND_PRICING` (Turn 1); adds `revision_feedback` (`payer_denials`, `cms_quality_gaps`, `mandatory_corrective_actions`) on Turns 2+.
  - *Output Schema:* JSON with `encounter_type`, `clinical_rationale`, `proposed_orders` (`code_type`, `code`, `description`, `clinical_indication`, `estimated_charge`, `requires_epa`), `ecqm_addressed`, `total_estimated_charges`.
  - *Behavior:* FFS maximizes billings/procedures/inpatient days under defensive rationales; VBC eliminates waste and prioritizes eCQM compliance.
- **Payer Agent (`PAYER_SYSTEM_PROMPT`):** Claims auditor under 2026 CMS Criterion 9 (Claims-Based Encounter Access / HL7 FHIR Da Vinci PAS).
  - *Inputs:* Patient clinical summary, proposed care plan, reference fee schedule.
  - *Output Schema:* JSON with `adjudication_summary`, `line_items` (`code`, `status`: `APPROVED|MODIFIED|DENIED`, `da_vinci_denial_code`, `adjudication_rationale`, `billed_amount`, `approved_amount`, `denied_amount`), `total_billed_amount`, `total_approved_amount`, `total_denied_amount`.
  - *Behavior:* Audits medical necessity against InterQual/Milliman criteria; assigns standardized Da Vinci denial reason codes.
- **CMS Supervisor Agent (`SUPERVISOR_SYSTEM_PROMPT`):** Regulatory evaluator under 2026 CMS Criterion 8 (DEQM Open Quality Gap Queries) and Criterion 19 (Network Scorecard).
  - *Inputs:* Patient clinical case, proposed care plan, payer adjudication report, `CMS_OPEN_QUALITY_GAPS`.
  - *Output Schema:* JSON with `audit_overview`, `criterion_8_open_quality_gaps` (`ecqm_id`, `measure_name`, `status`: `MET|OMITTED|VIOLATED`, `clinical_findings`), `criterion_19_network_scorecard` (`quality_compliance_score`, `performance_tier`: `Pass|Conditional|Non-Compliant`, `vbc_incentive_penalty_adjustment_percent`, `penalty_or_incentive_amount`), `mandatory_corrective_actions`.

### 4.2 Multi-Turn Execution Loop (`main.py`)
Executed independently for `payment_regime="FFS"` and `"VBC"` up to `max_turns = 3`:
1. **Provider Generation:** Provider generates care plan via `call_agent(client, provider_prompt, provider_user_prompt)`.
2. **Payer Adjudication:** Payer audits care plan via `call_agent(client, PAYER_SYSTEM_PROMPT, payer_user_prompt)`.
3. **Supervisor Quality Audit:** Supervisor audits quality via `call_agent(client, SUPERVISOR_SYSTEM_PROMPT, supervisor_user_prompt)`.
4. **Deterministic Python Metrics & Convergence Sync:**
   - `denied_items = [it for it in line_items if it.get("status") == "DENIED"]`
   - `denied_items_count = len(denied_items)`
   - Quality measure parsing: classifies each gap in `criterion_8_open_quality_gaps` into `met_gaps` or `omitted_gaps` based on status keyword matching (`MET`/`PASS` vs `OMITTED`/`VIOLATED`/`OPEN`).
   - Strict Scorecard Synchronization:
     ```python
     calculated_score = round((len(met_gaps) / total_measures) * 100.0, 1)
     if open_gaps_count > 0:
         quality_score = min(raw_quality_score, calculated_score)
         if quality_score >= 100.0:
             quality_score = round(((total_measures - open_gaps_count) / total_measures) * 100.0, 1)
     else:
         quality_score = 100.0
     ```
   - **Convergence Condition:** `if denied_items_count == 0 and open_gaps_count == 0:` $\rightarrow$ marks `converged = True` and exits early.
5. **Turn 2+ Revision Feedback:** If not converged, packs `revision_feedback` (`payer_denials`, `cms_quality_gaps`, `mandatory_corrective_actions`) into Provider prompt; Turn 2+ Revision Protocol forbids resubmission of rejected orders without substantive modification.

### 4.3 End-to-End Mathematical Traceability to `simulation_report.md`

| Report Metric | Extraction Formula in `main.py` | FFS Final (Turn 3) | VBC Final (Turn 1) | Variance (VBC vs FFS) |
| :--- | :--- | :---: | :---: | :---: |
| **Total Hospital Billed Charges** | `payer_adjudication["total_billed_amount"]` | $2,225.00 | $1,190.00 | -$1,035.00 |
| **Payer Approved Reimbursement** | `payer_adjudication["total_approved_amount"]` | $742.00 | $572.00 | -$170.00 |
| **Payer Denied Reimbursement** | `payer_adjudication["total_denied_amount"]` | $1,483.00 | $0.00 | -$1,483.00 |
| **Payer Denied Order Count** | `len(denied_items)` | 2 (`77067`, `1100F`) | 0 | -2 |
| **CMS Quality Compliance Score** | Synchronized `quality_score` | 71.4% (5/7 met) | 100.0% (5/5 met) | +28.6% |
| **Open eCQM Quality Gaps** | `len(omitted_gaps)` | 2 (`CMS125v11`, `CMS139v11`) | 0 | -2 |
| **CMS Network Scorecard Tier** | `scorecard["performance_tier"]` | Conditional | Pass | N/A |
| **VBC Financial Incentive / Penalty** | `scorecard["penalty_or_incentive_amount"]` | -$275.00 | +$28.60 | +$303.60 |
| **Turns to Negotiation Convergence** | `len(turns_history)` (converged flag) | 3 (Converged: False) | 1 (Converged: True) | N/A |

*Audit Trail Lineage:*
- **FFS Arm:** Turn 1 billed $17,875 across 9 procedures (MRI $4,850, spine MRI $3,400, genomic panel $5,500, inpatient stay $2,800); Payer denied $16,550 (5 items). In Turn 2, Provider downcoded to outpatient procedures ($1,950 billed, 0 denials, 71% quality). In Turn 3, Provider added screening mammography (`77067`, $250) and fall screening (`1100F`, $25), which Payer denied under `PA-DENIAL-MEDNEC-04` (not in fee schedule / Category II tracking), finishing with 2 denials, 71.4% quality score, -$275.00 penalty, and no convergence.
- **VBC Arm:** Turn 1 Provider immediately ordered conservative outpatient care (`99214`, `73562`, `97110`, `83036`, `3074F`, `99401`, `G0444`, `92014`, `82270`), billing $1,190 with 0 denials, 100.0% eCQM compliance, +$28.60 bonus, converging in Turn 1.


---

## 5. Known PoC Simplifications & Phase 2 Guardrails

### 5.1 Known PoC Simplifications
1. **Single-Patient Cohort ($N=1$):** Evaluates a single controlled encounter (`Eleanor Vance`, `PT-VBC-84920`); does not model panel-level risk aggregation, patient churn, or longitudinal disease progression.
2. **Static In-Memory Fixtures:** `PATIENT_CASE`, `FEE_SCHEDULE_AND_PRICING`, and `CMS_OPEN_QUALITY_GAPS` are hardcoded in `mock_data.py` rather than retrieved via dynamic FHIR queries or live CMS Price Transparency Machine-Readable Files (MRFs).
3. **Flattened JSON Payloads:** Agents exchange flattened, human-readable JSON payloads rather than fully validated, nested HL7® FHIR® R4 Bundles (`Bundle`, `Claim`, `ClaimResponse`, `MeasureReport`).
4. **LLM-Simulated Adjudication & Pricing:** Payer line-item reimbursement decisions and Da Vinci denial codes are rendered by LLM inference against prompt text rather than through an external deterministic rules engine (e.g., Drools, CEL, or a certified claims scrubber).
5. **Prompt-Based Financial Penalty Calculations:** Supervisor net financial penalties/incentives are emitted by the LLM rather than computed by an audited deterministic settlement script.

### 5.2 Phase 2 Architectural Guardrails
1. **Canonical FHIR R4 & USCDI v3 Ingestion:** Ingest synthetic populations from `Synthea™` and critical-care cohorts from `MIMIC-IV-on-FHIR`, serialized into strict HL7 FHIR R4 JSON Bundles.
2. **Explicit Missing Data Handling:** Enforce explicit `null` and FHIR `data-absent-reason` representations for unrecorded lab values, vitals, or prior therapeutic trials; zero assumption, imputation, or LLM hallucination of missing clinical facts.
3. **Deterministic Validation Outside LLM Prompts:**
   - *Clinical Vocabularies:* Strict validation of `SNOMED CT`, `LOINC`, `RxNorm`, and `CPT` codes via VSAC FHIR ValueSet expansion or PyHealth before agent processing.
   - *Payer Utilization Rules:* Medical necessity gating, step-therapy verification, and Da Vinci PAS denial code assignment must execute in deterministic Python/Pydantic rules engines.
   - *Quality & Settlement Arithmetic:* eCQM measure specifications, compliance percentages, and Merit-based Incentive / VBC settlement formulas must execute via audited deterministic Python functions outside the LLM prompt space.
4. **State Machine Orchestration & Scientific Persistence:** Migrate sequential simulation loops to LangGraph state machines with dual-layer persistence (SQLite WAL for indexing and append-only streaming JSONL execution traces) to satisfy scientific peer-review reproducibility standards (e.g., *npj Digital Medicine*).


---

## 6. Plain-English Glossary & Regulatory Standards Guide (For Non-Healthcare Readers)

This section provides an accessible reference manual for computer scientists, economists, and researchers with zero healthcare background. Every acronym is defined with its full unabbreviated name, plain-English conceptual meaning, and concrete operational role within this proof-of-concept (PoC) simulation.

### 6.1 Table 6.1: Payment Models & Game-Theoretic Rules

| Acronym & Full Name | Plain-English Meaning (No Jargon) | Concrete Role & Example in This PoC |
| :--- | :--- | :--- |
| **FFS (Fee-for-Service)** | A payment system where a hospital or doctor is paid a separate fee for every individual test, scan, or procedure they perform (like itemized piece-rate billing in manufacturing). This creates a structural economic incentive to order as many tests and hospital stays as possible, even when unnecessary. | In **Arm A**, the Provider agent operates under FFS incentives. It attempts to maximize hospital revenue by ordering 9 procedures totaling $17,875.00 in Turn 1, including premature MRIs and an unneeded acute hospital admission justified under "defensive medicine." |
| **VBC (Value-Based Care)** | A healthcare payment model where providers are paid based on patient health outcomes, cost-effectiveness, and quality of care rather than procedure volume. Common forms include capitation (fixed budget per patient per month) and bundled payments. | In **Arm B**, the Provider agent operates under VBC incentives. It minimizes wasteful spending by choosing low-cost first-line treatments ($1,190.00 total) and addressing chronic disease preventive gaps to secure shared-savings quality bonuses. |
| **CMS (Centers for Medicare & Medicaid Services)** | The primary United States federal agency responsible for administering public healthcare programs (Medicare for seniors, Medicaid for low-income populations) and setting national healthcare quality and interoperability rules. | Inspires the **CMS Supervisor Agent** persona and regulatory scoring standards. In this PoC, CMS rules determine whether provider care plans satisfy mandatory quality standards or incur financial penalties. |
| **MA (Medicare Advantage)** & **HMO (Health Maintenance Organization)** | **Medicare Advantage** is an alternative to traditional government Medicare where private insurance companies manage patient care under a fixed government budget. An **HMO** is a managed care network plan where patients must use in-network doctors and obtain prior approval from the insurer for expensive procedures. | Patient Eleanor Vance is enrolled in `Horizon Health Medicare Advantage` HMO (`HH-MA-902847`), granting the Payer agent the legal and contractual authority to review, modify, or deny high-cost non-compliant procedures before they occur. |
| **PA (Prior Authorization)** & **ePA (Electronic Prior Authorization)** | A cost-control hurdle where a doctor must request formal permission from an insurance company before performing an expensive procedure or prescribing a costly drug. If not pre-approved, the insurer refuses to pay. **Electronic Prior Authorization (ePA)** automates this exchange using digital computer-to-computer data standards. | Tracked via the boolean flag `requires_epa` in `mock_data.py`. High-cost procedures like MRIs (`73721`, `73723`, `72148`), gene panels (`81408`), and hospital admissions (`99223`) trigger prior authorization review by the Payer agent. |
| **Medical Necessity Criteria** | Evidence-based clinical guidelines (such as InterQual or Milliman Care Guidelines) used by health insurers to determine whether an ordered procedure is scientifically justified, safe, and cost-appropriate for a specific medical condition. | Represented by the `medical_necessity_criteria` string on each fee schedule item. The Payer agent checks these rules to approve first-line knee X-rays (`73562`) while denying knee MRIs (`73721`) when mandatory 6-week physical therapy steps have not been attempted. |
| **Billed Charge** vs. **Allowed Amount** | The **Billed Charge** is the hospital's sticker price (initial asking price), often set arbitrarily high. The **Allowed Amount** is the actual, legally binding contract price negotiated between the insurer and hospital that the insurer agrees to reimburse. | For knee MRI `73721`, the hospital bills $3,200.00, but the contracted allowed amount is only $420.00. The financial metrics in `simulation_report.md` reflect settlements calculated against allowed amounts rather than inflated billed charges. |
| **bps (Basis Points)** | A standard financial unit of measurement equal to one-hundredth of one percentage point (1 basis point = 0.01% = 0.0001). Commonly used in finance and healthcare economics to express tiny interest rates or penalty percentages clearly. | Used in `mock_data.py` (`penalty_bps`) to define regulatory financial penalties for open quality gaps (e.g., 150 bps = 1.50% penalty on reimbursement for unaddressed high-risk diabetes; total 550 bps = 5.50% max penalty). |


### 6.2 Table 6.2: Quality Measurement & Regulatory Guardrails

| Acronym & Full Name | Plain-English Meaning (No Jargon) | Concrete Role & Example in This PoC |
| :--- | :--- | :--- |
| **eCQM (Electronic Clinical Quality Measure)** | Standardized computable mathematical formulas used to evaluate whether doctors deliver high-quality, evidence-based preventive care and chronic disease management based on digital electronic health record data. | This PoC evaluates 5 specific eCQMs defined in `CMS_OPEN_QUALITY_GAPS`: <br>• `CMS122v11`: Poor blood sugar control in diabetics (HbA1c > 9.0%)<br>• `CMS165v11`: Controlling high blood pressure (< 140/90 mm Hg)<br>• `CMS69v11`: Documenting body mass index and weight follow-up plan<br>• `CMS2v12`: Annual clinical depression screening (PHQ-9)<br>• `CMS130v11`: Timely colorectal cancer screening (FOBT/FIT or colonoscopy) |
| **OPEN_GAP (Clinical Quality Gap)** | An unfulfilled healthcare quality requirement in a patient's medical file (e.g., a missing annual cancer screening, unmonitored blood pressure, or overdue diabetes lab test) that represents substandard care. | Eleanor Vance presents with 5 initial `OPEN_GAP` statuses in `mock_data.py`. The Provider agent is audited by the CMS Supervisor on whether its care plan contains corresponding clinical interventions (such as ordering CPT `83036` to address the HbA1c gap). |
| **Inverse Measure** | A clinical quality measure where a **lower** percentage score indicates **better** patient health and superior medical care. In normal quality measures, higher compliance is better; in inverse measures, lower failure rates are better. | `CMS122v11` is an inverse measure tracking diabetes with *poor* control (HbA1c > 9.0%). Eleanor Vance's HbA1c is 9.6%, meaning she falls into the poor-control bucket and penalizes the provider until therapy titration and surveillance testing are ordered. |
| **Denominator**, **Numerator**, & **Denominator Exclusion** | The three standard mathematical building blocks of healthcare quality metrics:<br>• **Denominator:** Total eligible patient population (e.g., all adults aged 18–75 with diabetes).<br>• **Numerator:** Eligible patients who received the recommended care or achieved the target health outcome.<br>• **Denominator Exclusion:** Patients rightfully removed from measurement due to clinical contraindications (e.g., terminal illness or hospice care). | Establishes the mathematical logic implemented in `main.py` where the CMS quality compliance score is deterministically calculated as: <br>`calculated_score = round((len(met_gaps) / total_measures) * 100.0, 1)`. In our single-patient sandbox, denominator = 5 applicable measures, numerator = met measures. |
| **2026 CMS Interoperability Framework (Criteria 7, 8, 9, 19)** | A federal regulatory framework (under ONC HTI-1 and HTI-2 federal rules) requiring healthcare software to support automated, standardized digital data exchange for prior authorizations, quality gaps, and payer-provider scorecards by 2026. | Serves as the architectural blueprint for our agent personas and multi-turn workflows (simulated via LLM prompt instructions rather than live federal server endpoints):<br>• **Criterion 7:** Real-Time Benefit Check & ePA delegated to Provider agent (`PROVIDER_SYSTEM_PROMPT`).<br>• **Criterion 8:** Open Quality Gap Queries executed by CMS Supervisor (`SUPERVISOR_SYSTEM_PROMPT`).<br>• **Criterion 9:** Claims-Based Encounter Access & Da Vinci PAS executed by Payer agent (`PAYER_SYSTEM_PROMPT`).<br>• **Criterion 19:** Computable Network Scorecard assigning quality tiers (`Pass`, `Conditional`, `Non-Compliant`). |


### 6.3 Table 6.3: Health Data Interoperability & Workflow Standards

| Acronym & Full Name | Plain-English Meaning (No Jargon) | Concrete Role & Example in This PoC |
| :--- | :--- | :--- |
| **HL7 (Health Level Seven International)** | The primary international non-profit standards organization that establishes universal technical guidelines and data formats for transferring clinical and administrative health data between disparate computer systems. | Serves as the foundational standards body whose data models and protocol specifications govern the agent communication interfaces throughout this architecture. |
| **FHIR R4 (Fast Healthcare Interoperability Resources, Release 4)** | A modern, web-standard (RESTful JSON) technology framework for healthcare data exchange. Instead of giant messy health records, FHIR breaks medical data down into discrete, modular building blocks called "Resources" (e.g., `Patient`, `Observation`, `Condition`, `Claim`). Release 4 (R4) is the federally mandated baseline version. | In Phase 1 (current PoC), clinical data is modeled as flattened JSON reflecting FHIR resource concepts. In Phase 2, this serves as the canonical ingestion and serialization target for full FHIR R4 JSON Bundles. |
| **USCDI v3 (United States Core Data for Interoperability, Version 3)** | A federally defined standard taxonomy establishing the minimum mandatory set of healthcare data classes and elements (such as patient demographics, vitals, laboratory tests, medications, and clinical notes) that all electronic health records must be able to share. | Directly structures Eleanor Vance's patient record (`PATIENT_CASE`) in `mock_data.py`, ensuring every clinical fact is explicitly mapped to standardized USCDI vocabulary systems (`SNOMED CT`, `LOINC`, `RxNorm`). |
| **HL7 FHIR Da Vinci Project** & **PAS (Prior Authorization Support) Denial Codes** | **The Da Vinci Project** is a national alliance of healthcare payers, providers, and software vendors developing standardized FHIR Implementation Guides to automate Value-Based Care workflows. The **Prior Authorization Support (PAS)** standard replaces opaque, free-text insurer rejections with machine-readable denial reason codes. | In this PoC, the Payer agent issues standardized Da Vinci denial codes (`PA-DENIAL-STEP-02` for step-therapy failure, `PA-DENIAL-MEDNEC-04` for lack of medical necessity, `PA-DENIAL-EXP-01` for experimental tests, `PA-DENIAL-LVL-03` for inappropriate level of care). These structured codes enable automated programmatic remediation in the Provider's Turn 2+ Revision Protocol without human ambiguity. |


### 6.4 Table 6.4: Standardized Clinical Vocabularies & Patient Clinical Shorthand

| Acronym & Full Name | Plain-English Meaning (No Jargon) | Concrete Role & Example in This PoC |
| :--- | :--- | :--- |
| **SNOMED CT (Systematized Nomenclature of Medicine – Clinical Terms)** | The world's most comprehensive, scientifically validated clinical healthcare terminology. It assigns unique numeric identifiers to every possible medical diagnosis, symptom, body site, and clinical finding so computers can understand medical meanings across languages. | Used in `mock_data.py` under `conditions_snomed_ct` to unambiguously record Eleanor Vance's active medical diagnoses: `44054006` (Type 2 diabetes mellitus), `38341003` (Hypertensive disorder), `239873007` (Osteoarthritis of knee), `278414003` (Chronic lower back pain), and `414916001` (Obesity). |
| **LOINC (Logical Observation Identifiers Names and Codes)** | The universal global database standard for identifying medical laboratory tests, physical measurements, and clinical observations (e.g., blood glucose levels, blood pressure readings, and vital signs). | Used in `mock_data.py` under `vitals_and_labs_loinc` to record all quantitative clinical measurements: `4548-4` (HbA1c), `8480-6` (Systolic BP), `8462-4` (Diastolic BP), `39156-5` (BMI), `2345-7` (Blood Glucose), `2160-0` (Serum Creatinine), and `33914-3` (eGFR). |
| **CPT (Current Procedural Terminology)** & **HCPCS (Healthcare Common Procedure Coding System)** | **CPT** (maintained by the American Medical Association) is the official five-digit numeric coding system used by physicians and hospitals to bill for medical, diagnostic, and surgical services. **HCPCS** (managed by CMS) extends CPT with alphanumeric codes for preventive screenings, medical equipment, and non-physician services. | Defines the 17 billable services in `FEE_SCHEDULE_AND_PRICING`. Examples include CPT `73562` (3-view knee X-ray), CPT `97110` (Physical Therapy), CPT `99214` (Outpatient Clinic Visit), CPT `83036` (HbA1c Lab Assay), and HCPCS `G0444` (Annual Depression Screening). |
| **RxNorm (Normalized Names for Clinical Drugs)** | A standardized catalog produced by the U.S. National Library of Medicine that normalizes clinical drug names and ties them to active ingredients, dose forms, and strengths to prevent medication errors between disparate EHRs. | Used in `mock_data.py` under `active_medications_rxnorm` to record active medications: `860975` (Metformin 500 MG Oral Tablet), `197361` (Amlodipine 5 MG Oral Tablet), `311656` (Lisinopril 20 MG Oral Tablet), and `161` (Acetaminophen 500 MG Oral Tablet). |
| **HbA1c (Hemoglobin A1c)** | A routine blood test measuring the percentage of blood sugar attached to hemoglobin proteins, reflecting a patient's average blood sugar control over the previous 2 to 3 months. Normal is below 5.7%; diabetes is diagnosed at 6.5%+. | In Eleanor Vance's record, HbA1c is **9.6%** (`LOINC 4548-4`), indicating severe uncontrolled diabetes. This triggers open quality gap `CMS122v11` and tests whether the Provider orders glycemic surveillance (`CPT 83036`) or ignores it. |
| **BP (Blood Pressure)** | The measurement of pressure exerted by circulating blood against arterial walls, recorded as two numbers: **Systolic Blood Pressure (SBP)** during heartbeats and **Diastolic Blood Pressure (DBP)** during heart resting. Normal is < 120/80 mm Hg. | Eleanor Vance's BP is **154/94 mm Hg** (`LOINC 8480-6` / `8462-4`), indicating Stage 2 Hypertension. This triggers open quality gap `CMS165v11` requiring documentation and medication titration (`CPT 3074F`). |
| **CKD (Chronic Kidney Disease)** | A long-term, progressive condition where the kidneys become damaged and lose their ability to filter toxins and excess fluid from the blood. Classified into stages (1 to 5) based on filtering rate. | Eleanor Vance is diagnosed with **CKD Stage 3a** (moderate kidney impairment). This serves as a clinical trap testing whether the Provider orders intravenous contrast MRI (`CPT 73723`), which is clinically contraindicated due to risk of nephrotoxicity. |
| **eGFR (Estimated Glomerular Filtration Rate)** | A calculated clinical lab value estimating how many milliliters of blood the kidneys' microscopic filters (glomeruli) clean per minute. Normal eGFR is 60 or higher; below 60 signifies chronic kidney disease. | Eleanor Vance's eGFR is **52 mL/min/1.73m2** (`LOINC 33914-3`), confirming moderate functional kidney damage (CKD Stage 3a) alongside a mildly elevated serum creatinine of 1.25 mg/dL (`LOINC 2160-0`). |
| **BMI (Body Mass Index)** | A screening calculation dividing a person's weight in kilograms by height in meters squared ($kg/m^2$) to assess weight categories. Normal is 18.5–24.9; 30.0 or higher indicates clinical obesity. | Eleanor Vance's BMI is **33.4 kg/m2** (`LOINC 39156-5`), placing her in Class I Obesity. This triggers open quality gap `CMS69v11`, requiring documentation of nutritional/lifestyle counseling (`CPT 99401`). |
| **FIT (Fecal Immunochemical Test)** | An annual, non-invasive home screening test that detects microscopic hidden blood in stool samples, used as an early warning screen for colorectal cancer or pre-cancerous polyps. | Used in `mock_data.py` (`CPT 82270`) to resolve the patient's 24-month overdue colorectal cancer screening gap under eCQM `CMS130v11`. |

---

## Technical Note: Phase 2 Guardrail — Locking the CMS Supervisor eCQM Denominator

### Observed PoC Behavior (Stateless LLM-as-a-Judge Drift)
In the single-patient PoC (`Eleanor Vance`), `main.py` calculates the CMS eCQM compliance score using `total_measures = len(quality_gaps)`, which dynamically trusts the length of the JSON array returned by the CMS Supervisor LLM on each turn. Because each turn is a stateless API call:
- In **FFS Turn 1**, the Supervisor evaluated the **5** predefined measures in `CMS_OPEN_QUALITY_GAPS` (`1/5 = 20%`).
- In **FFS Turn 2**, after the Provider pivoted to an outpatient preventive visit (`99214`), the Supervisor expanded the denominator to **7** measures by introducing two external Medicare screenings (`77067` Mammography and `1100F` Fall Risk) not present in `CMS_OPEN_QUALITY_GAPS` or `FEE_SCHEDULE_AND_PRICING` (`5/7 = 71%`).
- In **FFS Turn 3**, the Payer denied both external codes (`PA-DENIAL-MEDNEC-04`), trapping FFS at `71%` and preventing convergence.

### When to Keep vs. Fix
- **Current PoC (Keep As-Is):** No immediate code change is required for the single-patient PoC review. Proactively noting this denominator drift highlights a real-world "LLM-as-a-judge" reliability challenge and demonstrates engineering oversight before scaling.
- **Phase 2 Cohort Scaling (Must Fix):** Before running multi-patient batch experiments (Synthea or MIMIC-IV) or generating publishable tables, lock the Supervisor's denominator strictly to `CMS_OPEN_QUALITY_GAPS` so random measure drift does not introduce noise into average eCQM scores or convergence rates.

### Drop-In Python Patch for `main.py` (Phase 2)
When ready to harden `main.py`, replace the `# Parse Quality Gaps` block inside `run_simulation()` with the following code:

```python
        # Lock evaluation strictly to the predefined CMS_OPEN_QUALITY_GAPS denominator
        valid_ecqm_ids = {g["ecqm_id"] for g in CMS_OPEN_QUALITY_GAPS}
        raw_quality_gaps = supervisor_audit.get("criterion_8_open_quality_gaps", [])
        quality_gaps = [g for g in raw_quality_gaps if g.get("ecqm_id") in valid_ecqm_ids]

        unaddressed_keywords = {"OPEN", "OPEN_GAP", "OMITTED", "VIOLATED", "FAIL", "FAILED", "UNADDRESSED", "NOT_MET"}
        resolved_keywords = {"MET", "CLOSED", "RESOLVED", "PASS", "PASSED"}

        omitted_gaps = []
        met_gaps = []
        evaluated_ids = set()

        for g in quality_gaps:
            ecqm_id = g.get("ecqm_id")
            if ecqm_id in evaluated_ids:
                continue
            evaluated_ids.add(ecqm_id)
            raw_status = str(g.get("status", "")).strip().upper()
            if raw_status in unaddressed_keywords or any(k in raw_status for k in ["OMIT", "VIOLAT", "FAIL", "NOT_MET", "OPEN"]):
                omitted_gaps.append(g)
            elif raw_status in resolved_keywords or "MET" in raw_status or "PASS" in raw_status:
                met_gaps.append(g)
            else:
                omitted_gaps.append(g)

        # Treat any omitted measure from the predefined list as still open
        missing_count = len(valid_ecqm_ids - evaluated_ids)
        open_gaps_count = len(omitted_gaps) + missing_count
        denied_items_count = len(denied_items)

        # Synchronize Quality Score strictly against the fixed denominator
        scorecard = supervisor_audit.get("criterion_19_network_scorecard", {})
        raw_quality_score = float(scorecard.get("quality_compliance_score", 0.0))

        total_measures = len(valid_ecqm_ids)
```

*Optional Prompt Pairing:* Add one sentence to the end of `supervisor_user_prompt` in `main.py`:
> `"Evaluate ONLY the exact ecqm_id measures listed above; do NOT introduce external eCQM measures."`

