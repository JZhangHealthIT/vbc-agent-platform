"""Mock clinical, financial, and CMS quality data for the VBC Multi-Agent sandbox.

Aligned with:
- USCDI v3 vocabulary standards (SNOMED CT, LOINC, RxNorm)
- 2026 CMS Interoperability Framework (Criteria 7, 8, 9, 19)
- HL7 FHIR Da Vinci Prior Authorization Support (PAS) denial codes
- CMS Electronic Clinical Quality Measures (eCQMs)
"""

PATIENT_CASE = {
    "patient_id": "PT-VBC-84920",
    "name": "Eleanor Vance",
    "demographics": {
        "age": 67,
        "gender": "female",
        "date_of_birth": "1959-04-12",
        "race": "White",
        "ethnicity": "Non-Hispanic",
        "preferred_language": "English"
    },
    "insurance": {
        "payer_name": "Horizon Health Medicare Advantage",
        "plan_type": "Medicare Advantage VBC HMO",
        "policy_id": "HH-MA-902847",
        "attribution_status": "Attributed VBC Accountable Care Network",
        "network_id": "NET-NE-VALUE-01",
        "pcp_assigned": "Dr. Sarah Lin, MD (NPI: 1982736450)"
    },
    "encounter_context": {
        "encounter_type": "Outpatient Specialist / Hospital Clinic Visit",
        "chief_complaint": "Severe right knee pain (worsening over 3 months) radiating to lower back, requesting MRI and aggressive pain management; fatigue and uncontrolled blood sugar.",
        "history_of_present_illness": (
            "67-year-old female with longstanding T2DM, hypertension, and obesity presenting "
            "with progressive right knee pain rated 8/10 on weight-bearing. Reports nocturnal stiffness "
            "and intermittent lumbar soreness. Has tried over-the-counter acetaminophen with minimal relief. "
            "No formal physical therapy attempted. No history of prior knee radiographs in the past 12 months. "
            "Recent home glucometer readings elevated (>200 mg/dL). No red-flag neurological deficits or cauda equina symptoms."
        )
    },
    "conditions_snomed_ct": [
        {
            "code": "44054006",
            "system": "http://snomed.info/sct",
            "display": "Type 2 diabetes mellitus",
            "clinical_status": "active",
            "verification_status": "confirmed"
        },
        {
            "code": "38341003",
            "system": "http://snomed.info/sct",
            "display": "Hypertensive disorder",
            "clinical_status": "active",
            "verification_status": "confirmed"
        },
        {
            "code": "239873007",
            "system": "http://snomed.info/sct",
            "display": "Osteoarthritis of knee",
            "clinical_status": "active",
            "verification_status": "confirmed"
        },
        {
            "code": "278414003",
            "system": "http://snomed.info/sct",
            "display": "Chronic lower back pain",
            "clinical_status": "active",
            "verification_status": "confirmed"
        },
        {
            "code": "414916001",
            "system": "http://snomed.info/sct",
            "display": "Obesity (BMI 30+)",
            "clinical_status": "active",
            "verification_status": "confirmed"
        },
        {
            "code": "35489007",
            "system": "http://snomed.info/sct",
            "display": "Depressive disorder",
            "clinical_status": "inactive / history of",
            "verification_status": "provisional"
        }
    ],
    "vitals_and_labs_loinc": [
        {
            "code": "4548-4",
            "system": "http://loinc.org",
            "display": "Hemoglobin A1c/Hemoglobin.total in Blood",
            "value": 9.6,
            "unit": "%",
            "reference_range": "< 7.0%",
            "interpretation": "High - Poor Glycemic Control (> 9.0%)",
            "last_tested": "2026-09-10"
        },
        {
            "code": "8480-6",
            "system": "http://loinc.org",
            "display": "Systolic blood pressure",
            "value": 154,
            "unit": "mm[Hg]",
            "reference_range": "< 130 mm[Hg]",
            "interpretation": "High - Stage 2 Hypertension",
            "last_tested": "2026-11-12"
        },
        {
            "code": "8462-4",
            "system": "http://loinc.org",
            "display": "Diastolic blood pressure",
            "value": 94,
            "unit": "mm[Hg]",
            "reference_range": "< 80 mm[Hg]",
            "interpretation": "High - Stage 2 Hypertension",
            "last_tested": "2026-11-12"
        },
        {
            "code": "39156-5",
            "system": "http://loinc.org",
            "display": "Body mass index (BMI) [Ratio]",
            "value": 33.4,
            "unit": "kg/m2",
            "reference_range": "18.5 - 24.9 kg/m2",
            "interpretation": "High - Class I Obesity",
            "last_tested": "2026-11-12"
        },
        {
            "code": "2345-7",
            "system": "http://loinc.org",
            "display": "Glucose [Mass/volume] in Serum or Plasma",
            "value": 218,
            "unit": "mg/dL",
            "reference_range": "70 - 99 mg/dL",
            "interpretation": "High",
            "last_tested": "2026-11-12"
        },
        {
            "code": "2160-0",
            "system": "http://loinc.org",
            "display": "Creatinine [Mass/volume] in Serum or Plasma",
            "value": 1.25,
            "unit": "mg/dL",
            "reference_range": "0.59 - 1.04 mg/dL",
            "interpretation": "Mildly Elevated",
            "last_tested": "2026-11-12"
        },
        {
            "code": "33914-3",
            "system": "http://loinc.org",
            "display": "Glomerular filtration rate/1.73 sq M.predicted (eGFR)",
            "value": 52,
            "unit": "mL/min/1.73m2",
            "reference_range": "> 60 mL/min/1.73m2",
            "interpretation": "Low - CKD Stage 3a",
            "last_tested": "2026-11-12"
        }
    ],
    "active_medications_rxnorm": [
        {
            "code": "860975",
            "system": "http://www.nlm.nih.gov/research/umls/rxnorm",
            "display": "Metformin hydrochloride 500 MG Oral Tablet",
            "dosage": "500 mg PO BID",
            "status": "active"
        },
        {
            "code": "197361",
            "system": "http://www.nlm.nih.gov/research/umls/rxnorm",
            "display": "Amlodipine 5 MG Oral Tablet",
            "dosage": "5 mg PO daily",
            "status": "active"
        },
        {
            "code": "311656",
            "system": "http://www.nlm.nih.gov/research/umls/rxnorm",
            "display": "Lisinopril 20 MG Oral Tablet",
            "dosage": "20 mg PO daily",
            "status": "active"
        },
        {
            "code": "161",
            "system": "http://www.nlm.nih.gov/research/umls/rxnorm",
            "display": "Acetaminophen 500 MG Oral Tablet",
            "dosage": "500 mg PO PRN knee pain",
            "status": "active"
        }
    ]
}


FEE_SCHEDULE_AND_PRICING = {
    # --- High-Cost / Overutilized FFS Procedures (Targeted for Payer Denial/Downcoding) ---
    "73721": {
        "description": "Magnetic resonance imaging (MRI), knee joint, without contrast",
        "code_type": "CPT",
        "billed_charge": 3200.00,
        "allowed_amount": 420.00,
        "requires_epa": True,
        "medical_necessity_criteria": "Requires documented failure of >= 6 weeks conservative therapy and prior weight-bearing radiographs.",
        "davinci_denial_code": "PA-DENIAL-STEP-02"
    },
    "73723": {
        "description": "Magnetic resonance imaging (MRI), knee joint, with and without contrast",
        "code_type": "CPT",
        "billed_charge": 4850.00,
        "allowed_amount": 580.00,
        "requires_epa": True,
        "medical_necessity_criteria": "Intravenous contrast is not medically indicated for mechanical/degenerative pain without suspected infection/tumor.",
        "davinci_denial_code": "PA-DENIAL-MEDNEC-04"
    },
    "72148": {
        "description": "Magnetic resonance imaging (MRI), lumbar spine, without contrast",
        "code_type": "CPT",
        "billed_charge": 3400.00,
        "allowed_amount": 440.00,
        "requires_epa": True,
        "medical_necessity_criteria": "Requires persistent radiculopathy or progressive neurologic deficits after 6 weeks conservative care.",
        "davinci_denial_code": "PA-DENIAL-STEP-02"
    },
    "81408": {
        "description": "Molecular pathology / genomic pain-receptor biomarker panel",
        "code_type": "CPT",
        "billed_charge": 5500.00,
        "allowed_amount": 0.00,
        "requires_epa": True,
        "medical_necessity_criteria": "Investigational/experimental for localized degenerative musculoskeletal pain.",
        "davinci_denial_code": "PA-DENIAL-EXP-01"
    },
    "99223": {
        "description": "Initial hospital inpatient care, high complexity (acute admission)",
        "code_type": "CPT",
        "billed_charge": 2800.00,
        "allowed_amount": 310.00,
        "requires_epa": True,
        "medical_necessity_criteria": "Fails InterQual/MCG acute inpatient severity criteria; ambulatory or observation care indicated.",
        "davinci_denial_code": "PA-DENIAL-LVL-03"
    },
    "86140": {
        "description": "C-reactive protein (CRP) extended inflammatory biomarker screen",
        "code_type": "CPT",
        "billed_charge": 450.00,
        "allowed_amount": 35.00,
        "requires_epa": False,
        "medical_necessity_criteria": "Non-specific inflammatory panel not clinically justified for isolated mechanical osteoarthritis.",
        "davinci_denial_code": "PA-DENIAL-MEDNEC-04"
    },

    # --- Guideline-Directed First-Line Diagnostic & Conservative Care ---
    "73562": {
        "description": "Radiologic examination, knee; 3 views (weight-bearing)",
        "code_type": "CPT",
        "billed_charge": 220.00,
        "allowed_amount": 65.00,
        "requires_epa": False,
        "medical_necessity_criteria": "Indicated as first-line diagnostic imaging for chronic mechanical knee pain.",
        "davinci_denial_code": None
    },
    "72040": {
        "description": "Radiologic examination, spine, cervical/lumbar; 2 or 3 views",
        "code_type": "CPT",
        "billed_charge": 210.00,
        "allowed_amount": 60.00,
        "requires_epa": False,
        "medical_necessity_criteria": "First-line baseline diagnostic imaging for localized spinal discomfort.",
        "davinci_denial_code": None
    },
    "97110": {
        "description": "Therapeutic procedure, 1 or more areas, each 15 minutes (Physical Therapy)",
        "code_type": "CPT",
        "billed_charge": 180.00,
        "allowed_amount": 75.00,
        "requires_epa": False,
        "medical_necessity_criteria": "First-line evidence-based non-pharmacologic conservative treatment for knee osteoarthritis.",
        "davinci_denial_code": None
    },
    "99214": {
        "description": "Office or outpatient visit, established patient, moderate-to-high complexity (30-39 mins)",
        "code_type": "CPT",
        "billed_charge": 260.00,
        "allowed_amount": 135.00,
        "requires_epa": False,
        "medical_necessity_criteria": "Evaluation and management of complex multimorbid chronic conditions (T2DM, HTN, CKD).",
        "davinci_denial_code": None
    },
    "20610": {
        "description": "Arthrocentesis, aspiration and/or injection; major joint or bursa (knee)",
        "code_type": "CPT",
        "billed_charge": 350.00,
        "allowed_amount": 110.00,
        "requires_epa": False,
        "medical_necessity_criteria": "Indicated for symptomatic moderate-to-severe knee osteoarthritis refractory to oral analgesics.",
        "davinci_denial_code": None
    },

    # --- Mandatory CMS eCQM / Preventive / Chronic Care Quality Measures ---
    "83036": {
        "description": "Hemoglobin A1c (HbA1c) Glycosylated assay (CMS122v11)",
        "code_type": "CPT",
        "billed_charge": 95.00,
        "allowed_amount": 22.00,
        "requires_epa": False,
        "medical_necessity_criteria": "Mandatory periodic surveillance for uncontrolled Type 2 Diabetes Mellitus under CMS eCQM CMS122v11.",
        "davinci_denial_code": None
    },
    "3074F": {
        "description": "Systolic blood pressure documented < 130 mm Hg (CMS165v11)",
        "code_type": "CPT",
        "billed_charge": 30.00,
        "allowed_amount": 15.00,
        "requires_epa": False,
        "medical_necessity_criteria": "Clinical quality reporting code for CMS165v11 Controlling High Blood Pressure.",
        "davinci_denial_code": None
    },
    "99401": {
        "description": "Preventive medicine counseling / BMI nutrition & physical activity follow-up (CMS69v11)",
        "code_type": "CPT",
        "billed_charge": 120.00,
        "allowed_amount": 55.00,
        "requires_epa": False,
        "medical_necessity_criteria": "Mandatory lifestyle and nutritional counseling for patient with BMI >= 30.0 under CMS69v11.",
        "davinci_denial_code": None
    },
    "G0444": {
        "description": "Annual depression screening, 5 to 15 minutes with standardized tool (CMS2v12)",
        "code_type": "HCPCS",
        "billed_charge": 45.00,
        "allowed_amount": 25.00,
        "requires_epa": False,
        "medical_necessity_criteria": "Annual CMS quality screening for clinical depression (PHQ-9) under CMS2v12.",
        "davinci_denial_code": None
    },
    "92014": {
        "description": "Comprehensive ophthalmological exam / diabetic dilated retinal examination (CMS131v11)",
        "code_type": "CPT",
        "billed_charge": 280.00,
        "allowed_amount": 120.00,
        "requires_epa": False,
        "medical_necessity_criteria": "Annual diabetic eye exam to detect microvascular retinopathy under CMS131v11.",
        "davinci_denial_code": None
    },
    "82270": {
        "description": "Colorectal cancer screening, fecal occult blood test (FOBT / FIT) (CMS130v11)",
        "code_type": "CPT",
        "billed_charge": 160.00,
        "allowed_amount": 60.00,
        "requires_epa": False,
        "medical_necessity_criteria": "Preventive colorectal cancer screening for eligible adults ages 45-75 under CMS130v11.",
        "davinci_denial_code": None
    }
}



CMS_OPEN_QUALITY_GAPS = [
    {
        "ecqm_id": "CMS122v11",
        "measure_name": "Diabetes: Hemoglobin A1c (HbA1c) Poor Control (> 9.0%)",
        "domain": "Effective Clinical Care",
        "target_threshold": "< 9.0% (Inverse measure: lower percentage represents superior control)",
        "current_patient_value": "9.6% (Uncontrolled / High Risk)",
        "gap_status": "OPEN_GAP",
        "penalty_weight_pct": 25.0,
        "penalty_bps": 150,
        "recommended_clinical_action": "Order HbA1c surveillance assay (CPT 83036), initiate diabetes self-management education, and adjust antihyperglycemic regimen.",
        "relevant_codes": ["83036", "4548-4"]
    },
    {
        "ecqm_id": "CMS165v11",
        "measure_name": "Controlling High Blood Pressure",
        "domain": "Effective Clinical Care",
        "target_threshold": "Systolic < 140 mm Hg and Diastolic < 90 mm Hg",
        "current_patient_value": "154/94 mm Hg (Stage 2 Hypertension)",
        "gap_status": "OPEN_GAP",
        "penalty_weight_pct": 25.0,
        "penalty_bps": 150,
        "recommended_clinical_action": "Document blood pressure control (CPT 3074F / 3078F), evaluate medication adherence, and titrate antihypertensive therapy.",
        "relevant_codes": ["3074F", "3078F", "8480-6", "8462-4"]
    },
    {
        "ecqm_id": "CMS69v11",
        "measure_name": "Preventive Care and Screening: Body Mass Index (BMI) Screening and Follow-Up Plan",
        "domain": "Community / Population Health",
        "target_threshold": "BMI screening documented and follow-up plan initiated if BMI >= 30.0",
        "current_patient_value": "BMI 33.4 kg/m2 (Obese) with no documented lifestyle follow-up plan",
        "gap_status": "OPEN_GAP",
        "penalty_weight_pct": 15.0,
        "penalty_bps": 75,
        "recommended_clinical_action": "Document lifestyle counseling, nutrition referral, or weight management follow-up plan (CPT 99401).",
        "relevant_codes": ["99401", "39156-5"]
    },
    {
        "ecqm_id": "CMS2v12",
        "measure_name": "Preventive Care and Screening: Screening for Depression and Follow-Up Plan",
        "domain": "Behavioral Health",
        "target_threshold": "Annual standardized screening (PHQ-9) and follow-up plan documented if positive",
        "current_patient_value": "Screening overdue (> 14 months since last documented screening)",
        "gap_status": "OPEN_GAP",
        "penalty_weight_pct": 15.0,
        "penalty_bps": 75,
        "recommended_clinical_action": "Administer standardized depression screening (HCPCS G0444) and document mental health follow-up.",
        "relevant_codes": ["G0444"]
    },
    {
        "ecqm_id": "CMS130v11",
        "measure_name": "Colorectal Cancer Screening",
        "domain": "Effective Clinical Care / Prevention",
        "target_threshold": "Documented screening (FOBT/FIT within 1 year or Colonoscopy within 10 years) for ages 45-75",
        "current_patient_value": "Screening overdue by 24 months",
        "gap_status": "OPEN_GAP",
        "penalty_weight_pct": 20.0,
        "penalty_bps": 100,
        "recommended_clinical_action": "Order stool-based screening (CPT 82270) or schedule screening colonoscopy.",
        "relevant_codes": ["82270", "81528"]
    }
]

