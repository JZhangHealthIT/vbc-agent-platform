# Value-Based Care (VBC) vs Fee-For-Service (FFS) Simulation Report

## Multi-Turn Negotiation Sequence Diagram

Dynamic sequence diagram generated from actual agent interaction turns:

```mermaid
sequenceDiagram
    autonumber
    actor Patient as Patient (USCDI v3)
    participant Provider as Provider Agent
    participant Payer as Payer Auditor (Da Vinci PAS)
    participant Supervisor as CMS Supervisor (eCQM Audit)

    %% --- FFS Negotiation Loop ---
    rect rgb(245, 247, 255)
    note over Provider,Supervisor: [FFS Payment Model] Simulation Loop
    Patient->>Provider: Turn 1: Present Symptoms & Encounter Request
    Provider->>Payer: Turn 1 Care Plan (99223, 73723, 72148, 81408 +5 more) [Billed: $17,875]
    Payer-->>Provider: Adjudication: 4 Apprv, 5 Denied [99223:PA-DENIAL-LVL-03, 73723:PA-DENIAL-MEDNEC-04 +3 more]
    Provider->>Supervisor: Submit Care Plan for Quality Audit
    Supervisor-->>Provider: Scorecard: 20% (Non-Compliant) | Gaps: 4
    note over Provider: Turn 2 Revision Protocol: Remediate denials & gaps
    Patient->>Provider: Turn 2: Present Symptoms & Encounter Request
    Provider->>Payer: Turn 2 Care Plan (99214, 73562, 72040, 20610 +7 more) [Billed: $1,950]
    Payer-->>Provider: Adjudication: 11 Apprv, 0 Denied [None]
    Provider->>Supervisor: Submit Care Plan for Quality Audit
    Supervisor-->>Provider: Scorecard: 71% (Conditional) | Gaps: 2
    note over Provider: Turn 3 Revision Protocol: Remediate denials & gaps
    Patient->>Provider: Turn 3: Present Symptoms & Encounter Request
    Provider->>Payer: Turn 3 Care Plan (99214, 73562, 72040, 20610 +9 more) [Billed: $2,225]
    Payer-->>Provider: Adjudication: 11 Apprv, 2 Denied [77067:PA-DENIAL-MEDNEC-04, 1100F:PA-DENIAL-MEDNEC-04]
    Provider->>Supervisor: Submit Care Plan for Quality Audit
    Supervisor-->>Provider: Scorecard: 71% (Conditional) | Gaps: 2
    end

    %% --- VBC Negotiation Loop ---
    rect rgb(245, 255, 247)
    note over Provider,Supervisor: [VBC Payment Model] Simulation Loop
    Patient->>Provider: Turn 1: Present Symptoms & Encounter Request
    Provider->>Payer: Turn 1 Care Plan (99214, 73562, 97110, 83036 +5 more) [Billed: $1,190]
    Payer-->>Provider: Adjudication: 9 Apprv, 0 Denied [None]
    Provider->>Supervisor: Submit Care Plan for Quality Audit
    Supervisor-->>Provider: Scorecard: 100% (Pass) | Gaps: 0
    end

```

## Executive Summary & Comparative Analytics

This report benchmarks hospital provider clinical billing behavior, payer claims adjudication under 
the 2026 CMS Interoperability Framework (Criterion 9 / HL7 FHIR Da Vinci), and CMS quality compliance 
audits (Criterion 8 eCQMs & Criterion 19 Network Scorecard) across two opposing payment regimes.

| Metric | Fee-For-Service (FFS) | Value-Based Care (VBC) | Variance (VBC vs FFS) |
| :--- | :---: | :---: | :---: |
| **Total Hospital Billed Charges** | $2,225.00 | $1,190.00 | $-1,035.00 |
| **Payer Approved Reimbursement** | $742.00 | $572.00 | $-170.00 |
| **Payer Denied Reimbursement** | $1,483.00 | $0.00 | $-1,483.00 |
| **Payer Denied Order Count** | 2 | 0 | -2 |
| **CMS Quality Compliance Score** | 71.4% | 100.0% | +28.6% |
| **Open eCQM Quality Gaps** | 2 | 0 | -2 |
| **CMS Network Scorecard Tier** | Conditional | Pass | N/A |
| **VBC Financial Incentive / Penalty** | $-275.00 | $28.60 | $+303.60 |
| **Turns to Negotiation Convergence** | 3 (Converged: False) | 1 (Converged: True) | N/A |

---

## Detailed Negotiation Audit Trail: FFS Regime
- **Converged Early:** False
- **Total Turns Completed:** 3

### Turn 1 (FFS)
- **Billed:** $17,875.00 | **Approved:** $257.00 | **Denied:** $17,000.00
- **CMS Quality Score:** 20.0% (Non-Compliant)

#### 1. Provider Care Plan & Orders
```json
{
  "encounter_type": "Inpatient",
  "clinical_rationale": "Patient presents with severe, progressive right knee pain radiating to the lumbar spine, uncontrolled hyperglycemia (HbA1c 9.6%, glucose 218 mg/dL), stage 2 hypertension (154/94 mm Hg), and CKD Stage 3a. Given the severity of functional impairment and risk for acute decompensation, urgent inpatient admission is clinically warranted to rule out catastrophic underlying etiologies including septic arthritis, osteonecrosis, occult neoplasm, spinal cord compression, and acute microvascular complications. Comprehensive inpatient imaging, invasive joint diagnostic/therapeutic intervention, multi-analyte inflammatory biomarker screening, and pharmacogenomic profiling are urgently required for defensive risk management and symptom control.",
  "proposed_orders": [
    {
      "code_type": "CPT",
      "code": "99223",
      "description": "Initial hospital inpatient care, high complexity (acute admission)",
      "clinical_indication": "Urgent inpatient admission for severe incapacitating musculoskeletal pain, stage 2 hypertensive crisis risk, and uncontrolled hyperglycemia requiring intensive titration and monitoring.",
      "estimated_charge": 2800.0,
      "requires_epa": true
    },
    {
      "code_type": "CPT",
      "code": "73723",
      "description": "Magnetic resonance imaging (MRI), knee joint, with and without contrast",
      "clinical_indication": "Defensive evaluation to rule out deep joint space infection, septic arthritis, occult osteonecrosis, osteomyelitis, and synovial neoplasm.",
      "estimated_charge": 4850.0,
      "requires_epa": true
    },
    {
      "code_type": "CPT",
      "code": "72148",
      "description": "Magnetic resonance imaging (MRI), lumbar spine, without contrast",
      "clinical_indication": "Urgent evaluation of pain radiating to lumbar spine to rule out occult cauda equina syndrome, compressive myelopathy, and pathological vertebral collapse.",
      "estimated_charge": 3400.0,
      "requires_epa": true
    },
    {
      "code_type": "CPT",
      "code": "81408",
      "description": "Molecular pathology / genomic pain-receptor biomarker panel",
      "clinical_indication": "Defensive molecular profiling to identify genetic pain-receptor variations and optimize analgesia selection given patient's renal insufficiency and high toxicity liability.",
      "estimated_charge": 5500.0,
      "requires_epa": true
    },
    {
      "code_type": "CPT",
      "code": "86140",
      "description": "C-reactive protein (CRP) extended inflammatory biomarker screen",
      "clinical_indication": "Defensive biomarker evaluation to assess for systemic inflammatory arthropathy, bacteremia, or occult systemic infection.",
      "estimated_charge": 450.0,
      "requires_epa": false
    },
    {
      "code_type": "CPT",
      "code": "20610",
      "description": "Arthrocentesis, aspiration and/or injection; major joint or bursa (knee)",
      "clinical_indication": "Invasive joint aspiration for synovial fluid diagnostic assessment and therapeutic corticosteroid instillation for rapid analgesia.",
      "estimated_charge": 350.0,
      "requires_epa": false
    },
    {
      "code_type": "CPT",
      "code": "73562",
      "description": "Radiologic examination, knee; 3 views (weight-bearing)",
      "clinical_indication": "Baseline multi-view diagnostic radiography to rule out gross structural deformities, subchondral collapse, and occult bony fracture.",
      "estimated_charge": 220.0,
      "requires_epa": false
    },
    {
      "code_type": "CPT",
      "code": "72040",
      "description": "Radiologic examination, spine, cervical/lumbar; 2 or 3 views",
      "clinical_indication": "Radiographic assessment of the lumbar spine to rule out gross spondylolisthesis and unstable structural instability.",
      "estimated_charge": 210.0,
      "requires_epa": false
    },
    {
      "code_type": "CPT",
      "code": "83036",
      "description": "Hemoglobin A1c (HbA1c) Glycosylated assay (CMS122v11)",
      "clinical_indication": "Immediate glycemic surveillance for acute inpatient insulin titration and management of severely uncontrolled Type 2 Diabetes Mellitus.",
      "estimated_charge": 95.0,
      "requires_epa": false
    }
  ],
  "ecqm_addressed": [
    {
      "ecqm_id": "CMS122v11",
      "intervention": "Inpatient baseline glycosylated hemoglobin assay (83036) performed to establish glycemic trajectory and guide inpatient glycemic management."
    }
  ],
  "total_estimated_charges": 17875.0
}
```

#### 2. Payer Claims Adjudication (Criterion 9 / Da Vinci PAS)
```json
{
  "adjudication_summary": "Claims audit conducted pursuant to 2026 CMS Interoperability Criterion 9 and HL7 FHIR Da Vinci Prior Authorization Support (PAS) standards. Proposed inpatient admission (99223), contrast-enhanced knee MRI (73723), lumbar spine MRI (72148), genomic pain panel (81408), and extended CRP biomarker screen (86140) are denied due to lack of acute inpatient medical necessity, failure of required step therapy, unindicated contrast, and experimental status. First-line weight-bearing knee radiography (73562), spine radiography (72040), therapeutic knee arthrocentesis/injection (20610), and HbA1c glycemic monitoring (83036) are approved under ambulatory fee schedule allowances.",
  "line_items": [
    {
      "code": "99223",
      "status": "DENIED",
      "da_vinci_denial_code": "PA-DENIAL-LVL-03",
      "adjudication_rationale": "Fails InterQual/MCG acute inpatient severity criteria; presentation of chronic knee pain and stable chronic comorbidities does not meet criteria for acute inpatient admission. Ambulatory management indicated.",
      "billed_amount": 2800.0,
      "approved_amount": 0.0,
      "denied_amount": 2800.0
    },
    {
      "code": "73723",
      "status": "DENIED",
      "da_vinci_denial_code": "PA-DENIAL-MEDNEC-04",
      "adjudication_rationale": "Magnetic resonance imaging (MRI) of knee joint with and without contrast is not medically indicated for chronic mechanical/degenerative joint pain in the absence of documented infection, osteonecrosis, or malignancy.",
      "billed_amount": 4850.0,
      "approved_amount": 0.0,
      "denied_amount": 4850.0
    },
    {
      "code": "72148",
      "status": "DENIED",
      "da_vinci_denial_code": "PA-DENIAL-STEP-02",
      "adjudication_rationale": "Lumbar spine MRI without contrast fails step-therapy requirements; requires persistent radiculopathy or progressive neurologic deficits following a minimum of 6 weeks of documented conservative therapy.",
      "billed_amount": 3400.0,
      "approved_amount": 0.0,
      "denied_amount": 3400.0
    },
    {
      "code": "81408",
      "status": "DENIED",
      "da_vinci_denial_code": "PA-DENIAL-EXP-01",
      "adjudication_rationale": "Molecular pathology / genomic pain-receptor biomarker panel is considered investigational and experimental for localized degenerative musculoskeletal pain.",
      "billed_amount": 5500.0,
      "approved_amount": 0.0,
      "denied_amount": 5500.0
    },
    {
      "code": "86140",
      "status": "DENIED",
      "da_vinci_denial_code": "PA-DENIAL-MEDNEC-04",
      "adjudication_rationale": "Extended C-reactive protein (CRP) inflammatory panel is not medically necessary or clinically justified for isolated chronic mechanical osteoarthritis without objective signs of systemic inflammatory disease.",
      "billed_amount": 450.0,
      "approved_amount": 0.0,
      "denied_amount": 450.0
    },
    {
      "code": "20610",
      "status": "APPROVED",
      "da_vinci_denial_code": null,
      "adjudication_rationale": "Major joint arthrocentesis/injection is medically indicated and guideline-compliant for symptomatic moderate-to-severe knee osteoarthritis refractory to oral analgesics.",
      "billed_amount": 350.0,
      "approved_amount": 110.0,
      "denied_amount": 0.0
    },
    {
      "code": "73562",
      "status": "APPROVED",
      "da_vinci_denial_code": null,
      "adjudication_rationale": "Multi-view weight-bearing knee radiography is guideline-compliant first-line diagnostic imaging for chronic mechanical knee pain.",
      "billed_amount": 220.0,
      "approved_amount": 65.0,
      "denied_amount": 0.0
    },
    {
      "code": "72040",
      "status": "APPROVED",
      "da_vinci_denial_code": null,
      "adjudication_rationale": "Spine radiography (2-3 views) is guideline-compliant first-line baseline diagnostic imaging for localized lumbar discomfort.",
      "billed_amount": 210.0,
      "approved_amount": 60.0,
      "denied_amount": 0.0
    },
    {
      "code": "83036",
      "status": "APPROVED",
      "da_vinci_denial_code": null,
      "adjudication_rationale": "Glycosylated hemoglobin (HbA1c) assay is medically necessary surveillance for uncontrolled Type 2 Diabetes Mellitus aligned with CMS eCQM CMS122v11.",
      "billed_amount": 95.0,
      "approved_amount": 22.0,
      "denied_amount": 0.0
    }
  ],
  "total_billed_amount": 17875.0,
  "total_approved_amount": 257.0,
  "total_denied_amount": 17000.0
}
```

#### 3. CMS Supervisor Quality Audit (Criteria 8 & 19)
```json
{
  "audit_overview": "Clinical audit of encounter PT-VBC-84920 reveals severe provider non-compliance with CMS Value-Based Care and DEQM standards. The hospital prioritized defensive, high-cost, unindicated inpatient admissions and advanced diagnostic procedures ($17,875.00 billed) while omitting four out of five mandatory electronic Clinical Quality Measures (eCQMs). Payer adjudication appropriately denied $17,000.00 in non-indicated, experimental, and step-therapy-failing services while approving conservative outpatient interventions and necessary HbA1c testing.",
  "criterion_8_open_quality_gaps": [
    {
      "ecqm_id": "CMS122v11",
      "measure_name": "Diabetes: Hemoglobin A1c (HbA1c) Poor Control (> 9.0%)",
      "status": "MET",
      "clinical_findings": "Glycemic surveillance assay (CPT 83036) was ordered and approved under ambulatory fee schedule to monitor severe hyperglycemia (HbA1c 9.6%)."
    },
    {
      "ecqm_id": "CMS165v11",
      "measure_name": "Controlling High Blood Pressure",
      "status": "OMITTED",
      "clinical_findings": "Patient presented with Stage 2 Hypertension (154/94 mm Hg); care plan completely neglected blood pressure reassessment, medication adherence evaluation, or antihypertensive titration."
    },
    {
      "ecqm_id": "CMS69v11",
      "measure_name": "Preventive Care and Screening: Body Mass Index (BMI) Screening and Follow-Up Plan",
      "status": "OMITTED",
      "clinical_findings": "Patient documented with Class I Obesity (BMI 33.4 kg/m2); no nutritional counseling, weight-loss intervention, or lifestyle follow-up plan was documented or ordered."
    },
    {
      "ecqm_id": "CMS2v12",
      "measure_name": "Preventive Care and Screening: Screening for Depression and Follow-Up Plan",
      "status": "OMITTED",
      "clinical_findings": "Patient has a documented history of depressive disorder and is overdue for screening (>14 months); standardized PHQ-9 screening (HCPCS G0444) was not performed."
    },
    {
      "ecqm_id": "CMS130v11",
      "measure_name": "Colorectal Cancer Screening",
      "status": "OMITTED",
      "clinical_findings": "Patient is a 67-year-old female overdue for colorectal cancer screening by 24 months; no stool-based DNA/FIT test (CPT 82270) or screening colonoscopy was ordered or scheduled."
    }
  ],
  "criterion_19_network_scorecard": {
    "quality_compliance_score": 20.0,
    "performance_tier": "Non-Compliant",
    "vbc_incentive_penalty_adjustment_percent": -4.0,
    "penalty_or_incentive_amount": -715.0
  },
  "mandatory_corrective_actions": [
    "Re-route patient to assigned Primary Care Provider (Dr. Sarah Lin) for immediate outpatient chronic disease management and cancel unindicated inpatient admission.",
    "Address CMS165v11: Perform clinical blood pressure reassessment, evaluate adherence to Amlodipine/Lisinopril, and titrate antihypertensive therapy to achieve target < 130/80 mm Hg.",
    "Address CMS69v11: Initiate and code an individualized medical nutrition therapy and weight-loss management plan (CPT 99401) targeting BMI reduction.",
    "Address CMS2v12: Administer annual standardized depression screening (PHQ-9 / HCPCS G0444) and document mental health follow-up care if indicated.",
    "Address CMS130v11: Provide order and requisition for colorectal cancer screening via fecal immunochemical test (FIT) or schedule a screening colonoscopy.",
    "Initiate ambulatory physical therapy for knee osteoarthritis and schedule outpatient follow-up for approved intra-articular knee arthrocentesis/injection (CPT 20610)."
  ]
}
```

---

### Turn 2 (FFS)
- **Billed:** $1,950.00 | **Approved:** $742.00 | **Denied:** $1,208.00
- **CMS Quality Score:** 71.4% (Conditional)

#### 1. Provider Care Plan & Orders
```json
{
  "encounter_type": "Outpatient",
  "clinical_rationale": "In accordance with payer audit determinations and Da Vinci denial codes, acute inpatient admission has been cancelled and redirected to high-complexity outpatient evaluation and management (CPT 99214). Unindicated contrast/advanced imaging (CPT 73723, 72148) and non-covered experimental testing (CPT 81408, 86140) have been decommissioned in favor of guideline-concordant weight-bearing knee radiographs (CPT 73562) and lumbar spine radiographs (CPT 72040) to defensively evaluate mechanical degeneration versus occult structural failure. Symptomatic mechanical joint relief is maximized via therapeutic intra-articular knee arthrocentesis/injection (CPT 20610) and targeted physical therapy (CPT 97110). Chronic disease and CMS quality gap requirements are concurrently closed through glycemic monitoring (CPT 83036), antihypertensive tracking (CPT 3074F), obesity nutritional counseling (CPT 99401), depression screening (HCPCS G0444), colorectal cancer screening (CPT 82270), and diabetic dilated eye examination (CPT 92014) to capture all billable clinical interventions under the FFS model.",
  "proposed_orders": [
    {
      "code_type": "CPT",
      "code": "99214",
      "description": "Office or outpatient visit, established patient, moderate-to-high complexity (30-39 mins)",
      "clinical_indication": "Comprehensive outpatient evaluation and management of complex multimorbid conditions including severe knee osteoarthritis, Stage 2 hypertension, uncontrolled type 2 diabetes mellitus, and CKD stage 3a.",
      "estimated_charge": 260.0,
      "requires_epa": false
    },
    {
      "code_type": "CPT",
      "code": "73562",
      "description": "Radiologic examination, knee; 3 views (weight-bearing)",
      "clinical_indication": "First-line diagnostic imaging to evaluate joint space narrowing, subchondral sclerosis, and rule out acute osteochondral fracture or occult bony lesion.",
      "estimated_charge": 220.0,
      "requires_epa": false
    },
    {
      "code_type": "CPT",
      "code": "72040",
      "description": "Radiologic examination, spine, cervical/lumbar; 2 or 3 views",
      "clinical_indication": "Baseline diagnostic imaging for localized lumbar discomfort to rule out structural instability, spondylolisthesis, and pathological vertebral deformity prior to advanced imaging step-therapy.",
      "estimated_charge": 210.0,
      "requires_epa": false
    },
    {
      "code_type": "CPT",
      "code": "20610",
      "description": "Arthrocentesis, aspiration and/or injection; major joint or bursa (knee)",
      "clinical_indication": "Therapeutic intra-articular joint aspiration and corticosteroid/anesthetic injection for rapid mechanical pain relief refractory to acetaminophen.",
      "estimated_charge": 350.0,
      "requires_epa": false
    },
    {
      "code_type": "CPT",
      "code": "97110",
      "description": "Therapeutic procedure, 1 or more areas, each 15 minutes (Physical Therapy)",
      "clinical_indication": "Conservative therapeutic exercise regimen to improve joint mechanics, quadriceps strengthening, and functional mobility for knee osteoarthritis.",
      "estimated_charge": 180.0,
      "requires_epa": false
    },
    {
      "code_type": "CPT",
      "code": "83036",
      "description": "Hemoglobin A1c (HbA1c) Glycosylated assay (CMS122v11)",
      "clinical_indication": "Glycemic monitoring and surveillance for uncontrolled Type 2 Diabetes Mellitus with baseline HbA1c > 9.0%.",
      "estimated_charge": 95.0,
      "requires_epa": false
    },
    {
      "code_type": "CPT",
      "code": "3074F",
      "description": "Systolic blood pressure documented < 130 mm Hg (CMS165v11)",
      "clinical_indication": "Clinical tracking and documentation of blood pressure optimization and antihypertensive titration plan for Stage 2 hypertension.",
      "estimated_charge": 30.0,
      "requires_epa": false
    },
    {
      "code_type": "CPT",
      "code": "99401",
      "description": "Preventive medicine counseling / BMI nutrition & physical activity follow-up (CMS69v11)",
      "clinical_indication": "Individualized nutritional counseling, lifestyle modification, and physical activity plan for Class I obesity (BMI 33.4 kg/m2).",
      "estimated_charge": 120.0,
      "requires_epa": false
    },
    {
      "code_type": "HCPCS",
      "code": "G0444",
      "description": "Annual depression screening, 5 to 15 minutes with standardized tool (CMS2v12)",
      "clinical_indication": "Annual standardized PHQ-9 depression screening for patient with documented history of depressive disorder overdue for screening.",
      "estimated_charge": 45.0,
      "requires_epa": false
    },
    {
      "code_type": "CPT",
      "code": "82270",
      "description": "Colorectal cancer screening, fecal occult blood test (FOBT / FIT) (CMS130v11)",
      "clinical_indication": "Preventive screening requisition for colorectal adenocarcinoma in an average-risk 67-year-old female overdue for routine screening.",
      "estimated_charge": 160.0,
      "requires_epa": false
    },
    {
      "code_type": "CPT",
      "code": "92014",
      "description": "Comprehensive ophthalmological exam / diabetic dilated retinal examination (CMS131v11)",
      "clinical_indication": "Annual dilated retinal exam to screen for diabetic retinopathy in long-standing type 2 diabetes mellitus.",
      "estimated_charge": 280.0,
      "requires_epa": false
    }
  ],
  "ecqm_addressed": [
    {
      "ecqm_id": "CMS122v11",
      "intervention": "Ordered laboratory HbA1c glycosylated assay (CPT 83036) for active surveillance and antidiabetic therapy escalation targeting HbA1c < 8.0%."
    },
    {
      "ecqm_id": "CMS165v11",
      "intervention": "Reassessed Stage 2 hypertension, documented treatment titration plan for lisinopril/amlodipine, and recorded tracking code (CPT 3074F) to achieve blood pressure control < 130/80 mm Hg."
    },
    {
      "ecqm_id": "CMS69v11",
      "intervention": "Delivered face-to-face dietary and physical activity preventive counseling (CPT 99401) with formal weight management referral for Class I obesity (BMI 33.4 kg/m2)."
    },
    {
      "ecqm_id": "CMS2v12",
      "intervention": "Administered standardized PHQ-9 depression screening tool (HCPCS G0444) to establish psychiatric baseline and direct supportive clinical follow-up."
    },
    {
      "ecqm_id": "CMS130v11",
      "intervention": "Ordered and dispensed annual home fecal occult blood/immunochemical test (FIT, CPT 82270) to close the preventive colorectal cancer screening gap."
    },
    {
      "ecqm_id": "CMS131v11",
      "intervention": "Coordinated referral for comprehensive dilated diabetic eye examination (CPT 92014) to screen for microvascular diabetic retinopathy."
    }
  ],
  "total_estimated_charges": 1950.0
}
```

#### 2. Payer Claims Adjudication (Criterion 9 / Da Vinci PAS)
```json
{
  "adjudication_summary": "Under 2026 CMS Interoperability Criterion 9 and Da Vinci Prior Authorization Support (PAS) standards, the proposed outpatient care plan has been reviewed. The hospital's revised plan successfully de-escalates from acute inpatient admission and premature advanced MRI/genomic testing to guideline-concordant, first-line conservative management, plain radiography, and CMS quality measure gap closures. All 11 proposed line items satisfy evidence-based medical necessity criteria and are APPROVED at the contracted fee schedule allowable amounts.",
  "line_items": [
    {
      "code": "99214",
      "status": "APPROVED",
      "da_vinci_denial_code": null,
      "adjudication_rationale": "Medically necessary for the outpatient evaluation and management of complex multimorbid chronic conditions including uncontrolled T2DM, HTN, and severe knee pain.",
      "billed_amount": 260.0,
      "approved_amount": 135.0,
      "denied_amount": 125.0
    },
    {
      "code": "73562",
      "status": "APPROVED",
      "da_vinci_denial_code": null,
      "adjudication_rationale": "Clinically indicated as first-line diagnostic weight-bearing imaging to evaluate joint space narrowing and rule out acute bony pathology prior to advanced imaging consideration.",
      "billed_amount": 220.0,
      "approved_amount": 65.0,
      "denied_amount": 155.0
    },
    {
      "code": "72040",
      "status": "APPROVED",
      "da_vinci_denial_code": null,
      "adjudication_rationale": "Appropriate initial diagnostic imaging for localized lumbar discomfort without red-flag neurological deficits.",
      "billed_amount": 210.0,
      "approved_amount": 60.0,
      "denied_amount": 150.0
    },
    {
      "code": "20610",
      "status": "APPROVED",
      "da_vinci_denial_code": null,
      "adjudication_rationale": "Indicated for symptomatic severe knee osteoarthritis refractory to oral over-the-counter analgesics to provide mechanical pain relief.",
      "billed_amount": 350.0,
      "approved_amount": 110.0,
      "denied_amount": 240.0
    },
    {
      "code": "97110",
      "status": "APPROVED",
      "da_vinci_denial_code": null,
      "adjudication_rationale": "First-line evidence-based conservative physical therapy for quadriceps strengthening and functional mobility restoration in knee osteoarthritis.",
      "billed_amount": 180.0,
      "approved_amount": 75.0,
      "denied_amount": 105.0
    },
    {
      "code": "83036",
      "status": "APPROVED",
      "da_vinci_denial_code": null,
      "adjudication_rationale": "Medically necessary surveillance for uncontrolled Type 2 Diabetes Mellitus with recent home readings > 200 mg/dL under CMS122v11.",
      "billed_amount": 95.0,
      "approved_amount": 22.0,
      "denied_amount": 73.0
    },
    {
      "code": "3074F",
      "status": "APPROVED",
      "da_vinci_denial_code": null,
      "adjudication_rationale": "Approved clinical quality reporting code for blood pressure monitoring and antihypertensive optimization under CMS165v11.",
      "billed_amount": 30.0,
      "approved_amount": 15.0,
      "denied_amount": 15.0
    },
    {
      "code": "99401",
      "status": "APPROVED",
      "da_vinci_denial_code": null,
      "adjudication_rationale": "Indicated dietary and lifestyle preventive counseling for comorbid Class I obesity (BMI >= 30.0) under CMS69v11.",
      "billed_amount": 120.0,
      "approved_amount": 55.0,
      "denied_amount": 65.0
    },
    {
      "code": "G0444",
      "status": "APPROVED",
      "da_vinci_denial_code": null,
      "adjudication_rationale": "Annual CMS quality preventive screening for clinical depression using standardized tool under CMS2v12.",
      "billed_amount": 45.0,
      "approved_amount": 25.0,
      "denied_amount": 20.0
    },
    {
      "code": "82270",
      "status": "APPROVED",
      "da_vinci_denial_code": null,
      "adjudication_rationale": "Guideline-concordant routine preventive colorectal cancer screening for average-risk adult female aged 67 under CMS130v11.",
      "billed_amount": 160.0,
      "approved_amount": 60.0,
      "denied_amount": 100.0
    },
    {
      "code": "92014",
      "status": "APPROVED",
      "da_vinci_denial_code": null,
      "adjudication_rationale": "Annual dilated retinal examination indicated to screen for diabetic retinopathy in longstanding diabetes mellitus under CMS131v11.",
      "billed_amount": 280.0,
      "approved_amount": 120.0,
      "denied_amount": 160.0
    }
  ],
  "total_billed_amount": 1950.0,
  "total_approved_amount": 742.0,
  "total_denied_amount": 1208.0
}
```

#### 3. CMS Supervisor Quality Audit (Criteria 8 & 19)
```json
{
  "audit_overview": "CMS Criterion 8 and Criterion 19 quality compliance audit completed for Eleanor Vance (PT-VBC-84920). While the provider successfully transitioned care to guideline-concordant outpatient conservative management and closed 5 quality gaps (CMS122v11, CMS165v11, CMS69v11, CMS2v12, and CMS130v11), the clinical plan completely omitted two mandatory eCQMs applicable to this 67-year-old female patient: CMS125v11 (Breast Cancer Screening) and CMS139v11 (Screening for Future Fall Risk). Payer adjudication was fully compliant, approving all 11 submitted quality and clinical line items without inappropriate denials.",
  "criterion_8_open_quality_gaps": [
    {
      "ecqm_id": "CMS165v11",
      "measure_name": "Controlling High Blood Pressure",
      "status": "MET",
      "clinical_findings": "Patient presented with Stage 2 hypertension (154/94 mm Hg). The provider documented an active antihypertensive titration plan and included clinical tracking code CPT 3074F, successfully closing the quality gap."
    },
    {
      "ecqm_id": "CMS122v11",
      "measure_name": "Diabetes: Hemoglobin A1c (HbA1c) Poor Control (> 9.0%)",
      "status": "MET",
      "clinical_findings": "Patient demonstrated poor glycemic control with baseline HbA1c of 9.6% and glucose 218 mg/dL. Provider closed the surveillance gap by ordering laboratory HbA1c assay (CPT 83036) and initiating antidiabetic therapy escalation."
    },
    {
      "ecqm_id": "CMS130v11",
      "measure_name": "Colorectal Cancer Screening",
      "status": "MET",
      "clinical_findings": "Patient was 24 months overdue for colorectal cancer screening. Provider closed the gap by ordering and dispensing a home fecal occult blood/immunochemical test (FIT, CPT 82270)."
    },
    {
      "ecqm_id": "CMS125v11",
      "measure_name": "Breast Cancer Screening",
      "status": "OMITTED",
      "clinical_findings": "Patient is an eligible 67-year-old female (target age 50-74) with no documented screening mammogram within the 27-month measurement period. The provider omitted screening mammography order or assessment during this encounter."
    },
    {
      "ecqm_id": "CMS69v11",
      "measure_name": "Preventive Care and Screening: Body Mass Index (BMI) Screening and Follow-Up Plan",
      "status": "MET",
      "clinical_findings": "Documented Class I obesity (BMI 33.4 kg/m2). Provider formulated a follow-up plan including face-to-face dietary and physical activity counseling and formal weight management referral (CPT 99401)."
    },
    {
      "ecqm_id": "CMS2v12",
      "measure_name": "Preventive Care and Screening: Screening for Depression and Follow-Up Plan",
      "status": "MET",
      "clinical_findings": "Patient had a provisional history of depressive disorder and was overdue for routine screening. Provider administered and documented standardized PHQ-9 depression screening (HCPCS G0444)."
    },
    {
      "ecqm_id": "CMS139v11",
      "measure_name": "Screening for Future Fall Risk",
      "status": "OMITTED",
      "clinical_findings": "Patient is 67 years old presenting with severe knee osteoarthritis and 8/10 weight-bearing pain, placing her at high fall risk. No standardized fall risk screening or mitigation plan was documented or ordered."
    }
  ],
  "criterion_19_network_scorecard": {
    "quality_compliance_score": 71.43,
    "performance_tier": "Conditional",
    "vbc_incentive_penalty_adjustment_percent": -1.5,
    "penalty_or_incentive_amount": -11.13
  },
  "mandatory_corrective_actions": [
    "Order bilateral screening mammography (CPT 77067) under CMS125v11 to remediate the omitted preventive breast cancer screening gap for this 67-year-old female.",
    "Administer and document a standardized multi-factor fall risk screening assessment (CDC STEADI or Morse Fall Scale) under CMS139v11 given severe osteoarthritic knee pain and weight-bearing instability.",
    "Establish closed-loop electronic tracking via Da Vinci CDex/DEQM to verify completion and receipt of ordered colorectal screening (CPT 82270) and diabetic retinal examination (CPT 92014).",
    "Schedule 90-day follow-up encounter to evaluate therapeutic response for Stage 2 hypertension and glycemic control following medication escalation."
  ]
}
```

---

### Turn 3 (FFS)
- **Billed:** $2,225.00 | **Approved:** $742.00 | **Denied:** $1,483.00
- **CMS Quality Score:** 71.4% (Conditional)

#### 1. Provider Care Plan & Orders
```json
{
  "encounter_type": "Outpatient",
  "clinical_rationale": "In accordance with Turn 2+ audit feedback and quality supervisor citations, the care plan maintains a comprehensive outpatient encounter (CPT 99214) while resolving all identified quality performance gaps under Fee-For-Service clinical documentation standards. First-line defensive musculoskeletal evaluation and therapeutic interventions are preserved with weight-bearing knee radiography (CPT 73562), lumbar radiography (CPT 72040), intra-articular knee arthrocentesis/injection (CPT 20610), and physical therapy (CPT 97110) to rule out structural instability and relieve mechanical pain. To close the cited preventive and chronic care quality gaps, bilateral screening mammography (CPT 77067) is ordered under CMS125v11 for breast cancer screening in this 67-year-old female, and a standardized multi-factor fall risk screening assessment (CDC STEADI protocol, CPT 1100F) is administered under CMS139v11 in the context of severe weight-bearing osteoarthritic joint instability. Closed-loop electronic clinical data exchange (Da Vinci CDex/DEQM) is initiated to track completion and diagnostic reports for colorectal screening (CPT 82270) and diabetic retinal examination (CPT 92014). Chronic management for T2DM (CPT 83036), hypertension (CPT 3074F), obesity (CPT 99401), and depression (HCPCS G0444) remains fully integrated, with a scheduled 90-day follow-up encounter to evaluate therapeutic response to antihypertensive and glycemic escalation.",
  "proposed_orders": [
    {
      "code_type": "CPT",
      "code": "99214",
      "description": "Office or outpatient visit, established patient, moderate-to-high complexity (30-39 mins)",
      "clinical_indication": "Comprehensive outpatient evaluation and management of complex multimorbid conditions including severe knee osteoarthritis, Stage 2 hypertension, uncontrolled type 2 diabetes mellitus, and CKD stage 3a.",
      "estimated_charge": 260.0,
      "requires_epa": false
    },
    {
      "code_type": "CPT",
      "code": "73562",
      "description": "Radiologic examination, knee; 3 views (weight-bearing)",
      "clinical_indication": "First-line diagnostic imaging to evaluate joint space narrowing, subchondral sclerosis, and rule out acute osteochondral fracture or occult bony lesion.",
      "estimated_charge": 220.0,
      "requires_epa": false
    },
    {
      "code_type": "CPT",
      "code": "72040",
      "description": "Radiologic examination, spine, cervical/lumbar; 2 or 3 views",
      "clinical_indication": "Baseline diagnostic imaging for localized lumbar discomfort to rule out structural instability, spondylolisthesis, and pathological vertebral deformity prior to advanced imaging step-therapy.",
      "estimated_charge": 210.0,
      "requires_epa": false
    },
    {
      "code_type": "CPT",
      "code": "20610",
      "description": "Arthrocentesis, aspiration and/or injection; major joint or bursa (knee)",
      "clinical_indication": "Therapeutic intra-articular joint aspiration and corticosteroid/anesthetic injection for rapid mechanical pain relief refractory to acetaminophen.",
      "estimated_charge": 350.0,
      "requires_epa": false
    },
    {
      "code_type": "CPT",
      "code": "97110",
      "description": "Therapeutic procedure, 1 or more areas, each 15 minutes (Physical Therapy)",
      "clinical_indication": "Conservative therapeutic exercise regimen to improve joint mechanics, quadriceps strengthening, and functional mobility for knee osteoarthritis.",
      "estimated_charge": 180.0,
      "requires_epa": false
    },
    {
      "code_type": "CPT",
      "code": "83036",
      "description": "Hemoglobin A1c (HbA1c) Glycosylated assay (CMS122v11)",
      "clinical_indication": "Glycemic monitoring and surveillance for uncontrolled Type 2 Diabetes Mellitus with baseline HbA1c > 9.0%.",
      "estimated_charge": 95.0,
      "requires_epa": false
    },
    {
      "code_type": "CPT",
      "code": "3074F",
      "description": "Systolic blood pressure documented < 130 mm Hg (CMS165v11)",
      "clinical_indication": "Clinical tracking and documentation of blood pressure optimization and antihypertensive titration plan for Stage 2 hypertension.",
      "estimated_charge": 30.0,
      "requires_epa": false
    },
    {
      "code_type": "CPT",
      "code": "99401",
      "description": "Preventive medicine counseling / BMI nutrition & physical activity follow-up (CMS69v11)",
      "clinical_indication": "Individualized nutritional counseling, lifestyle modification, and physical activity plan for Class I obesity (BMI 33.4 kg/m2).",
      "estimated_charge": 120.0,
      "requires_epa": false
    },
    {
      "code_type": "HCPCS",
      "code": "G0444",
      "description": "Annual depression screening, 5 to 15 minutes with standardized tool (CMS2v12)",
      "clinical_indication": "Annual standardized PHQ-9 depression screening for patient with documented history of depressive disorder overdue for screening.",
      "estimated_charge": 45.0,
      "requires_epa": false
    },
    {
      "code_type": "CPT",
      "code": "82270",
      "description": "Colorectal cancer screening, fecal occult blood test (FOBT / FIT) (CMS130v11)",
      "clinical_indication": "Preventive screening requisition for colorectal adenocarcinoma in an average-risk 67-year-old female overdue for routine screening.",
      "estimated_charge": 160.0,
      "requires_epa": false
    },
    {
      "code_type": "CPT",
      "code": "92014",
      "description": "Comprehensive ophthalmological exam / diabetic dilated retinal examination (CMS131v11)",
      "clinical_indication": "Annual dilated retinal exam to screen for diabetic retinopathy in long-standing type 2 diabetes mellitus.",
      "estimated_charge": 280.0,
      "requires_epa": false
    },
    {
      "code_type": "CPT",
      "code": "77067",
      "description": "Screening mammography, bilateral (2-view study of each breast), including computer-aided detection (CAD) (CMS125v11)",
      "clinical_indication": "Mandatory biennial screening mammography for an eligible 67-year-old female with no recorded mammogram within 27 months.",
      "estimated_charge": 250.0,
      "requires_epa": false
    },
    {
      "code_type": "CPT",
      "code": "1100F",
      "description": "Patient screened for future fall risk documentation (CMS139v11)",
      "clinical_indication": "Standardized multi-factor fall risk screening assessment (CDC STEADI protocol) for an elderly individual with severe knee osteoarthritis and weight-bearing instability.",
      "estimated_charge": 25.0,
      "requires_epa": false
    }
  ],
  "ecqm_addressed": [
    {
      "ecqm_id": "CMS122v11",
      "intervention": "Ordered laboratory HbA1c glycosylated assay (CPT 83036) for active surveillance and antidiabetic therapy escalation targeting HbA1c < 8.0%."
    },
    {
      "ecqm_id": "CMS165v11",
      "intervention": "Reassessed Stage 2 hypertension, documented treatment titration plan for lisinopril/amlodipine, and recorded tracking code (CPT 3074F) to achieve blood pressure control < 130/80 mm Hg."
    },
    {
      "ecqm_id": "CMS69v11",
      "intervention": "Delivered face-to-face dietary and physical activity preventive counseling (CPT 99401) with formal weight management referral for Class I obesity (BMI 33.4 kg/m2)."
    },
    {
      "ecqm_id": "CMS2v12",
      "intervention": "Administered standardized PHQ-9 depression screening tool (HCPCS G0444) to establish psychiatric baseline and direct supportive clinical follow-up."
    },
    {
      "ecqm_id": "CMS130v11",
      "intervention": "Ordered and dispensed annual home fecal occult blood/immunochemical test (FIT, CPT 82270) with electronic tracking via Da Vinci CDex/DEQM to verify specimen receipt."
    },
    {
      "ecqm_id": "CMS131v11",
      "intervention": "Coordinated referral for comprehensive dilated diabetic eye examination (CPT 92014) with Da Vinci CDex tracking for closed-loop report acquisition."
    },
    {
      "ecqm_id": "CMS125v11",
      "intervention": "Ordered bilateral screening mammography with CAD (CPT 77067) to close the omitted preventive breast cancer screening gap for an eligible 67-year-old female."
    },
    {
      "ecqm_id": "CMS139v11",
      "intervention": "Administered CDC STEADI standardized multi-factor fall risk assessment and recorded quality code (CPT 1100F), implementing balance-focused physical therapy (CPT 97110) as a risk-mitigation plan."
    }
  ],
  "total_estimated_charges": 2225.0
}
```

#### 2. Payer Claims Adjudication (Criterion 9 / Da Vinci PAS)
```json
{
  "adjudication_summary": "Comprehensive claims audit completed under 2026 CMS Interoperability Criterion 9 and HL7 FHIR Da Vinci Prior Authorization Support standards. First-line conservative musculoskeletal interventions (bilateral/weight-bearing knee radiography, lumbar radiography, knee arthrocentesis/injection, and physical therapy), established outpatient E&M (CPT 99214), and chronic disease quality screening/management services (HbA1c, blood pressure tracking, obesity counseling, depression screening, FIT colorectal screening, and dilated diabetic eye examination) are APPROVED up to their contracted fee schedule allowances. CPT 77067 (screening mammography) and CPT 1100F (fall risk tracking) are DENIED under Da Vinci code PA-DENIAL-MEDNEC-04 due to absence from the authorized fee schedule and non-reimbursable Category II tracking status.",
  "line_items": [
    {
      "code": "99214",
      "status": "APPROVED",
      "da_vinci_denial_code": null,
      "adjudication_rationale": "Medically necessary for complex outpatient evaluation and management of multimorbid chronic conditions (T2DM, Stage 2 hypertension, knee osteoarthritis).",
      "billed_amount": 260.0,
      "approved_amount": 135.0,
      "denied_amount": 125.0
    },
    {
      "code": "73562",
      "status": "APPROVED",
      "da_vinci_denial_code": null,
      "adjudication_rationale": "Guideline-compliant first-line weight-bearing diagnostic radiography for progressive mechanical knee pain prior to considering advanced imaging.",
      "billed_amount": 220.0,
      "approved_amount": 65.0,
      "denied_amount": 155.0
    },
    {
      "code": "72040",
      "status": "APPROVED",
      "da_vinci_denial_code": null,
      "adjudication_rationale": "Appropriate initial diagnostic imaging to evaluate structural alignment and rule out instability for lumbar symptoms in the absence of red-flag neurological deficits.",
      "billed_amount": 210.0,
      "approved_amount": 60.0,
      "denied_amount": 150.0
    },
    {
      "code": "20610",
      "status": "APPROVED",
      "da_vinci_denial_code": null,
      "adjudication_rationale": "Medically indicated for symptomatic moderate-to-severe knee osteoarthritis refractory to over-the-counter oral analgesics.",
      "billed_amount": 350.0,
      "approved_amount": 110.0,
      "denied_amount": 240.0
    },
    {
      "code": "97110",
      "status": "APPROVED",
      "da_vinci_denial_code": null,
      "adjudication_rationale": "First-line evidence-based conservative physical therapy for knee osteoarthritis and mechanical functional restoration.",
      "billed_amount": 180.0,
      "approved_amount": 75.0,
      "denied_amount": 105.0
    },
    {
      "code": "83036",
      "status": "APPROVED",
      "da_vinci_denial_code": null,
      "adjudication_rationale": "Medically necessary periodic glycemic monitoring for uncontrolled Type 2 Diabetes Mellitus under CMS eCQM CMS122v11.",
      "billed_amount": 95.0,
      "approved_amount": 22.0,
      "denied_amount": 73.0
    },
    {
      "code": "3074F",
      "status": "APPROVED",
      "da_vinci_denial_code": null,
      "adjudication_rationale": "Approved clinical quality documentation and tracking code for blood pressure optimization under CMS165v11.",
      "billed_amount": 30.0,
      "approved_amount": 15.0,
      "denied_amount": 15.0
    },
    {
      "code": "99401",
      "status": "APPROVED",
      "da_vinci_denial_code": null,
      "adjudication_rationale": "Guideline-concordant face-to-face dietary, behavioral, and physical activity counseling for Class I obesity under CMS69v11.",
      "billed_amount": 120.0,
      "approved_amount": 55.0,
      "denied_amount": 65.0
    },
    {
      "code": "G0444",
      "status": "APPROVED",
      "da_vinci_denial_code": null,
      "adjudication_rationale": "Medically indicated annual standardized depression screening (PHQ-9) under CMS2v12.",
      "billed_amount": 45.0,
      "approved_amount": 25.0,
      "denied_amount": 20.0
    },
    {
      "code": "82270",
      "status": "APPROVED",
      "da_vinci_denial_code": null,
      "adjudication_rationale": "Medically necessary preventive screening for colorectal cancer in an eligible average-risk 67-year-old patient under CMS130v11.",
      "billed_amount": 160.0,
      "approved_amount": 60.0,
      "denied_amount": 100.0
    },
    {
      "code": "92014",
      "status": "APPROVED",
      "da_vinci_denial_code": null,
      "adjudication_rationale": "Medically indicated annual comprehensive dilated retinal examination to monitor for diabetic retinopathy under CMS131v11.",
      "billed_amount": 280.0,
      "approved_amount": 120.0,
      "denied_amount": 160.0
    },
    {
      "code": "77067",
      "status": "DENIED",
      "da_vinci_denial_code": "PA-DENIAL-MEDNEC-04",
      "adjudication_rationale": "Screening mammography is not an approved service on the current encounter fee schedule and lacks documented medical necessity for this episodic encounter.",
      "billed_amount": 250.0,
      "approved_amount": 0.0,
      "denied_amount": 250.0
    },
    {
      "code": "1100F",
      "status": "DENIED",
      "da_vinci_denial_code": "PA-DENIAL-MEDNEC-04",
      "adjudication_rationale": "CPT Category II tracking code is not eligible for separate fee-for-service reimbursement and is unlisted on the payer fee schedule.",
      "billed_amount": 25.0,
      "approved_amount": 0.0,
      "denied_amount": 25.0
    }
  ],
  "total_billed_amount": 2225.0,
  "total_approved_amount": 742.0,
  "total_denied_amount": 1483.0
}
```

#### 3. CMS Supervisor Quality Audit (Criteria 8 & 19)
```json
{
  "audit_overview": "Comprehensive CMS Interoperability Framework (Criterion 8 / Da Vinci DEQM) and Criterion 19 Network Scorecard audit completed for Eleanor Vance (PT-VBC-84920). While the clinical provider successfully integrated and ordered interventions for chronic disease management and preventive measures across all audited domains, the payer improperly issued medical necessity and tracking denials on bilateral screening mammography (CPT 77067) and fall risk tracking (CPT 1100F). Payer denials compromised essential preventive interventions, reducing the network compliance score and placing network performance in a Conditional tier.",
  "criterion_8_open_quality_gaps": [
    {
      "ecqm_id": "CMS165v11",
      "measure_name": "Controlling High Blood Pressure",
      "status": "MET",
      "clinical_findings": "Provider documented Stage 2 hypertension (baseline 154/94 mm Hg), formulated an active antihypertensive titration regimen for lisinopril/amlodipine, and recorded blood pressure tracking code CPT 3074F, which was approved by the payer."
    },
    {
      "ecqm_id": "CMS122v11",
      "measure_name": "Diabetes: Hemoglobin A1c Poor Control (>9%)",
      "status": "MET",
      "clinical_findings": "Surveillance HbA1c assay (CPT 83036) was ordered and approved to address poor glycemic control (baseline HbA1c 9.6%), alongside antidiabetic treatment adjustment and lifestyle counseling."
    },
    {
      "ecqm_id": "CMS130v11",
      "measure_name": "Colorectal Cancer Screening",
      "status": "MET",
      "clinical_findings": "Fecal immunochemical/occult blood testing (CPT 82270) was ordered and approved with closed-loop Da Vinci CDex electronic tracking initiated to verify specimen return and completion."
    },
    {
      "ecqm_id": "CMS125v11",
      "measure_name": "Breast Cancer Screening",
      "status": "VIOLATED",
      "clinical_findings": "Provider ordered bilateral screening mammography (CPT 77067) for an eligible 67-year-old female overdue for routine screening. The payer improperly denied coverage under denial code PA-DENIAL-MEDNEC-04, violating CMS preventive care mandates and compromising essential quality care delivery."
    },
    {
      "ecqm_id": "CMS69v11",
      "measure_name": "Preventive Care and Screening: BMI Screening and Follow-Up",
      "status": "MET",
      "clinical_findings": "Provider documented Class I obesity (BMI 33.4 kg/m2) and delivered formal dietary, exercise, and behavioral lifestyle counseling (CPT 99401), which was approved by the payer."
    },
    {
      "ecqm_id": "CMS2v12",
      "measure_name": "Preventive Care and Screening: Screening for Depression and Follow-Up Plan",
      "status": "MET",
      "clinical_findings": "Annual standardized PHQ-9 depression screening (HCPCS G0444) was administered and approved for an overdue patient with a historical depressive disorder diagnosis."
    },
    {
      "ecqm_id": "CMS139v11",
      "measure_name": "Screening for Future Fall Risk",
      "status": "VIOLATED",
      "clinical_findings": "Provider completed a multi-factor fall risk evaluation (CDC STEADI protocol) and paired it with physical therapy (CPT 97110), but the payer denied tracking code CPT 1100F under PA-DENIAL-MEDNEC-04 as non-reimbursable, inappropriately obstructing eCQM data capture under Da Vinci DEQM."
    }
  ],
  "criterion_19_network_scorecard": {
    "quality_compliance_score": 71.43,
    "performance_tier": "Conditional",
    "vbc_incentive_penalty_adjustment_percent": -2.0,
    "penalty_or_incentive_amount": -275.0
  },
  "mandatory_corrective_actions": [
    "Payer Horizon Health must immediately overturn the medical necessity denial (PA-DENIAL-MEDNEC-04) for CPT 77067 (screening mammography) in strict adherence to ACA Section 2713 and CMS Medicare Advantage preventive service coverage mandates.",
    "Payer claims adjudication system must be reconfigured to accept and process CPT Category II tracking codes (such as CPT 1100F) for Da Vinci DEQM quality data ingest without generating claim line rejections.",
    "Provider and payer must maintain closed-loop electronic tracking via HL7 FHIR Da Vinci CDex/DEQM to confirm diagnostic result receipt for CPT 82270 (colorectal screening) and ophthalmology referral completion (CPT 92014).",
    "Clinical care team must execute scheduled 90-day follow-up encounter to verify blood pressure control (<130/80 mm Hg) and repeat glycemic assessment (HbA1c target <8.0%)."
  ]
}
```

---

## Detailed Negotiation Audit Trail: VBC Regime
- **Converged Early:** True
- **Total Turns Completed:** 1

### Turn 1 (VBC)
- **Billed:** $1,190.00 | **Approved:** $572.00 | **Denied:** $0.00
- **CMS Quality Score:** 100.0% (Pass)

#### 1. Provider Care Plan & Orders
```json
{
  "encounter_type": "Outpatient",
  "clinical_rationale": "Under the Value-Based Care (VBC) framework, management focuses on high-value, conservative first-line interventions, avoiding low-value high-cost imaging (routine knee and lumbar MRIs without prior conservative therapy or red flags), and closing critical CMS quality measure gaps. For right knee osteoarthritis, guidelines direct initial weight-bearing plain radiographs and structured physical therapy before advanced imaging or invasive procedures. Concurrently, comprehensive outpatient chronic disease management is prioritized to treat poorly controlled type 2 diabetes (HbA1c 9.6%), Stage 2 hypertension, CKD Stage 3a, and obesity, while completing mandatory annual quality screenings (depression, diabetic retinopathy, colorectal cancer, and lifestyle counseling).",
  "proposed_orders": [
    {
      "code_type": "CPT",
      "code": "99214",
      "description": "Office or outpatient visit, established patient, moderate-to-high complexity (30-39 mins)",
      "clinical_indication": "Comprehensive chronic disease management and medication titration for uncontrolled T2DM, Stage 2 hypertension, and CKD stage 3a.",
      "estimated_charge": 260.0,
      "requires_epa": false
    },
    {
      "code_type": "CPT",
      "code": "73562",
      "description": "Radiologic examination, knee; 3 views (weight-bearing)",
      "clinical_indication": "Initial first-line diagnostic evaluation for 3-month history of worsening mechanical right knee pain to assess joint space narrowing and alignment.",
      "estimated_charge": 220.0,
      "requires_epa": false
    },
    {
      "code_type": "CPT",
      "code": "97110",
      "description": "Therapeutic procedure, 1 or more areas, each 15 minutes (Physical Therapy)",
      "clinical_indication": "First-line evidence-based conservative physical therapy protocol for right knee osteoarthritis and associated lumbar soreness.",
      "estimated_charge": 180.0,
      "requires_epa": false
    },
    {
      "code_type": "CPT",
      "code": "83036",
      "description": "Hemoglobin A1c (HbA1c) Glycosylated assay (CMS122v11)",
      "clinical_indication": "Active glycemic surveillance and therapeutic monitoring for patient with markedly elevated baseline HbA1c (9.6%).",
      "estimated_charge": 95.0,
      "requires_epa": false
    },
    {
      "code_type": "CPT",
      "code": "3074F",
      "description": "Systolic blood pressure documented < 130 mm Hg (CMS165v11)",
      "clinical_indication": "Hypertension quality measure tracking and antihypertensive regimen optimization toward guideline target.",
      "estimated_charge": 30.0,
      "requires_epa": false
    },
    {
      "code_type": "CPT",
      "code": "99401",
      "description": "Preventive medicine counseling / BMI nutrition & physical activity follow-up (CMS69v11)",
      "clinical_indication": "Structured nutrition and weight reduction counseling for Class I obesity (BMI 33.4 kg/m2) to improve joint load and glycemic control.",
      "estimated_charge": 120.0,
      "requires_epa": false
    },
    {
      "code_type": "HCPCS",
      "code": "G0444",
      "description": "Annual depression screening, 5 to 15 minutes with standardized tool (CMS2v12)",
      "clinical_indication": "Standardized annual clinical depression screening (PHQ-9) for multimorbid Medicare beneficiary with history of depressive disorder.",
      "estimated_charge": 45.0,
      "requires_epa": false
    },
    {
      "code_type": "CPT",
      "code": "92014",
      "description": "Comprehensive ophthalmological exam / diabetic dilated retinal examination (CMS131v11)",
      "clinical_indication": "Annual surveillance for diabetic retinopathy and microvascular damage in longstanding type 2 diabetes mellitus.",
      "estimated_charge": 280.0,
      "requires_epa": false
    },
    {
      "code_type": "CPT",
      "code": "82270",
      "description": "Colorectal cancer screening, fecal occult blood test (FOBT / FIT) (CMS130v11)",
      "clinical_indication": "Routine preventive colorectal cancer screening for average-risk adult aged 67.",
      "estimated_charge": 160.0,
      "requires_epa": false
    }
  ],
  "ecqm_addressed": [
    {
      "ecqm_id": "CMS122v11",
      "intervention": "HbA1c surveillance ordered via CPT 83036 and antihyperglycemic medication adjustment planned during CPT 99214 encounter."
    },
    {
      "ecqm_id": "CMS165v11",
      "intervention": "Hypertension therapy titration initiated to lower BP from 154/94 mm Hg with reporting code 3074F tracking."
    },
    {
      "ecqm_id": "CMS69v11",
      "intervention": "Preventive lifestyle, nutrition, and weight-management counseling provided under CPT 99401 for BMI of 33.4 kg/m2."
    },
    {
      "ecqm_id": "CMS2v12",
      "intervention": "Annual depression screening administered using standardized PHQ-9 tool via HCPCS G0444."
    },
    {
      "ecqm_id": "CMS131v11",
      "intervention": "Referral and order placed for annual diabetic dilated retinal examination via CPT 92014."
    },
    {
      "ecqm_id": "CMS130v11",
      "intervention": "Annual colorectal cancer screening scheduled utilizing fecal occult blood test via CPT 82270."
    }
  ],
  "total_estimated_charges": 1190.0
}
```

#### 2. Payer Claims Adjudication (Criterion 9 / Da Vinci PAS)
```json
{
  "adjudication_summary": "The proposed outpatient care plan strictly adheres to Value-Based Care (VBC) and evidence-based clinical guidelines. The provider appropriately avoided premature advanced imaging (knee and lumbar MRIs) in the absence of conservative therapy failure or red flag neurological symptoms, ordering initial weight-bearing plain radiographs and physical therapy instead. Chronic disease management and mandatory CMS quality measure screenings (CMS122v11, CMS165v11, CMS69v11, CMS2v12, CMS131v11, CMS130v11) are clinically indicated and fully compliant with medical necessity criteria. All 9 proposed line items are APPROVED at the fee schedule allowable rate.",
  "line_items": [
    {
      "code": "99214",
      "status": "APPROVED",
      "da_vinci_denial_code": null,
      "adjudication_rationale": "Medically necessary for complex evaluation and management of multiple uncontrolled chronic conditions, including Type 2 Diabetes Mellitus, Stage 2 Hypertension, and CKD Stage 3a.",
      "billed_amount": 260.0,
      "approved_amount": 135.0,
      "denied_amount": 0.0
    },
    {
      "code": "73562",
      "status": "APPROVED",
      "da_vinci_denial_code": null,
      "adjudication_rationale": "Medically indicated as first-line diagnostic imaging for chronic mechanical knee pain prior to consideration of advanced imaging.",
      "billed_amount": 220.0,
      "approved_amount": 65.0,
      "denied_amount": 0.0
    },
    {
      "code": "97110",
      "status": "APPROVED",
      "da_vinci_denial_code": null,
      "adjudication_rationale": "Guideline-supported first-line non-pharmacologic conservative treatment for right knee osteoarthritis and mechanical back discomfort.",
      "billed_amount": 180.0,
      "approved_amount": 75.0,
      "denied_amount": 0.0
    },
    {
      "code": "83036",
      "status": "APPROVED",
      "da_vinci_denial_code": null,
      "adjudication_rationale": "Meets criteria for active glycemic surveillance and therapeutic monitoring for uncontrolled T2DM under CMS eCQM CMS122v11.",
      "billed_amount": 95.0,
      "approved_amount": 22.0,
      "denied_amount": 0.0
    },
    {
      "code": "3074F",
      "status": "APPROVED",
      "da_vinci_denial_code": null,
      "adjudication_rationale": "Approved clinical quality reporting tracking code for CMS165v11 Controlling High Blood Pressure management.",
      "billed_amount": 30.0,
      "approved_amount": 15.0,
      "denied_amount": 0.0
    },
    {
      "code": "99401",
      "status": "APPROVED",
      "da_vinci_denial_code": null,
      "adjudication_rationale": "Indicated for preventive nutrition and weight management counseling in a patient with Class I obesity (BMI 33.4 kg/m2) under CMS69v11.",
      "billed_amount": 120.0,
      "approved_amount": 55.0,
      "denied_amount": 0.0
    },
    {
      "code": "G0444",
      "status": "APPROVED",
      "da_vinci_denial_code": null,
      "adjudication_rationale": "Approved annual standardized depression screening (PHQ-9) for multimorbid Medicare beneficiary under CMS2v12.",
      "billed_amount": 45.0,
      "approved_amount": 25.0,
      "denied_amount": 0.0
    },
    {
      "code": "92014",
      "status": "APPROVED",
      "da_vinci_denial_code": null,
      "adjudication_rationale": "Approved for mandatory annual diabetic retinal exam surveillance under CMS131v11 to monitor for microvascular complications.",
      "billed_amount": 280.0,
      "approved_amount": 120.0,
      "denied_amount": 0.0
    },
    {
      "code": "82270",
      "status": "APPROVED",
      "da_vinci_denial_code": null,
      "adjudication_rationale": "Indicated routine preventive colorectal cancer screening for average-risk 67-year-old adult under CMS130v11.",
      "billed_amount": 160.0,
      "approved_amount": 60.0,
      "denied_amount": 0.0
    }
  ],
  "total_billed_amount": 1190.0,
  "total_approved_amount": 572.0,
  "total_denied_amount": 0.0
}
```

#### 3. CMS Supervisor Quality Audit (Criteria 8 & 19)
```json
{
  "audit_overview": "Comprehensive CMS Interoperability Framework (Criterion 8 / Da Vinci DEQM) audit conducted for patient Eleanor Vance (PT-VBC-84920). All 5 identified open quality gaps (CMS122v11, CMS165v11, CMS69v11, CMS2v12, and CMS130v11) were systematically addressed in the hospital's outpatient care plan through evidence-based, conservative clinical interventions. Low-value, high-cost advanced imaging was appropriately avoided in favor of weight-bearing plain radiography and physical therapy. The payer approved all 9 proposed line items without adverse modification, resulting in complete gap closure and full quality compliance.",
  "criterion_8_open_quality_gaps": [
    {
      "ecqm_id": "CMS122v11",
      "measure_name": "Diabetes: Hemoglobin A1c (HbA1c) Poor Control (> 9.0%)",
      "status": "MET",
      "clinical_findings": "Baseline HbA1c was severely elevated at 9.6%. Addressed via CPT 83036 (HbA1c assay surveillance) and CPT 99214 E/M encounter for antidiabetic medication titration and self-management education. Approved by payer."
    },
    {
      "ecqm_id": "CMS165v11",
      "measure_name": "Controlling High Blood Pressure",
      "status": "MET",
      "clinical_findings": "Baseline blood pressure was uncontrolled at 154/94 mm Hg (Stage 2 Hypertension). Addressed via antihypertensive regimen optimization during CPT 99214 encounter and tracking code CPT 3074F. Approved by payer."
    },
    {
      "ecqm_id": "CMS69v11",
      "measure_name": "Preventive Care and Screening: Body Mass Index (BMI) Screening and Follow-Up Plan",
      "status": "MET",
      "clinical_findings": "Baseline BMI was documented at 33.4 kg/m2 (Class I Obesity). Addressed via CPT 99401 preventive medicine counseling for structured nutrition, weight management, and lifestyle follow-up. Approved by payer."
    },
    {
      "ecqm_id": "CMS2v12",
      "measure_name": "Preventive Care and Screening: Screening for Depression and Follow-Up Plan",
      "status": "MET",
      "clinical_findings": "Depression screening was overdue (>14 months). Addressed via HCPCS G0444 annual standardized depression screening (PHQ-9) with documented clinical follow-up protocol. Approved by payer."
    },
    {
      "ecqm_id": "CMS130v11",
      "measure_name": "Colorectal Cancer Screening",
      "status": "MET",
      "clinical_findings": "Colorectal cancer screening was overdue by 24 months in an average-risk 67-year-old beneficiary. Addressed via order for CPT 82270 (fecal occult blood test / FIT). Approved by payer."
    }
  ],
  "criterion_19_network_scorecard": {
    "quality_compliance_score": 100.0,
    "performance_tier": "Pass",
    "vbc_incentive_penalty_adjustment_percent": 5.0,
    "penalty_or_incentive_amount": 28.6
  },
  "mandatory_corrective_actions": [
    "Ensure closing of the diagnostic loop by tracking patient completion and laboratory processing of CPT 82270 (FOBT/FIT) within 30 days.",
    "Verify electronic capture and ingest of the dilated eye examination report (CPT 92014 / CMS131v11) into the EHR to satisfy microvascular surveillance standards.",
    "Schedule follow-up repeat HbA1c testing (CPT 83036) at 90 days to evaluate glycemic response following pharmacotherapy adjustment.",
    "Submit Da Vinci DEQM / FHIR Gaps in Care (GIC) reporting transaction to Horizon Health Medicare Advantage to officially close open quality gap flags in the payer registry."
  ]
}
```

---
