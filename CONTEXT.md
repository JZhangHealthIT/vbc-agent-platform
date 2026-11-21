# System Context: Frozen PoC Baseline (v1.0.0-poc)

**Target Document:** System Architecture Context & Lineage Reference  
**PoC Codebase Status:** Frozen for Manual Audit (Do Not Modify `.py`/`.ipynb`)  
**Regulatory Baseline:** 2026 CMS Interoperability Framework (Criteria 7, 8, 9, 19) | HL7® FHIR® Da Vinci (PAS / DEQM) | USCDI v3  

---

## 1. Project Overview & Experimental Design

The platform evaluates how payment reform alters clinical decision-making, payer friction, and regulatory quality compliance. It executes a **controlled counterfactual experiment** running a single synthetic Medicare Advantage patient encounter (**Eleanor Vance**, `PT-VBC-84920`) across two distinct financial reimbursement regimes:

- **Arm A: Pure Fee-For-Service (FFS):** Provider incentives favor volume maximization, acute inpatient admissions, and defensive advanced imaging.
- **Arm B: Value-Based Care (VBC / Pay-for-Performance):** Provider incentives favor margin optimization, low-value care elimination, conservative first-line pathways, and mandatory eCQM gap closure.

The experiment isolates the causal impact of financial structures on: (1) provider order composition, (2) payer prior authorization (ePA) approval/denial velocity under Da Vinci PAS, and (3) net financial settlement after CMS quality penalties/bonuses.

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

