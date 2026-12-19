"""Pydantic v2 canonical Silver-layer schemas aligned with HL7 FHIR R4 / US Core (USCDI v3).

All raw external clinical data sources (Synthea FHIR R4 bundles, CSV/Excel extracts,
SQL tables, X12 claims) normalize into these canonical models before writing to
columnar Silver Parquet tables under ``windtunnel/data/canonical/``.

Missing optional or non-standard upstream fields are captured explicitly in
``data_quality_flags`` rather than crashing ingestion.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

LOCKED_ECQM_ALLOWLIST: frozenset[str] = frozenset(
    {
        "CMS165v11",  # Controlling High Blood Pressure
        "CMS122v11",  # Diabetes: Hemoglobin A1c (HbA1c) Poor Control (>9%)
        "CMS130v11",  # Colorectal Cancer Screening
        "CMS125v11",  # Breast Cancer Screening
        "CMS69v11",   # Preventive Care and Screening: BMI Screening and Follow-Up Plan
        "CMS2v12",    # Preventive Care and Screening: Screening for Depression and Follow-Up Plan
        "CMS139v11",  # Falls: Screening for Future Fall Risk
    }
)

ComplexityTier = Literal["low", "moderate", "high"]
ObservationValueType = Literal[
    "quantity",
    "codeable_concept",
    "string",
    "boolean",
    "integer",
    "components",
    "missing",
]


def _normalize_flags(flags: list[str]) -> list[str]:
    """Preserve deterministic unique ordering for quality flags."""
    seen: set[str] = set()
    ordered: list[str] = []
    for flag in flags:
        cleaned = flag.strip()
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            ordered.append(cleaned)
    return ordered


class SilverBaseModel(BaseModel):
    """Shared Pydantic v2 base configuration for Silver canonical models."""

    model_config = ConfigDict(
        extra="forbid",
        validate_assignment=True,
        str_strip_whitespace=True,
    )

    data_quality_flags: list[str] = Field(
        default_factory=list,
        description="Explicit quality/completeness flags recorded when optional or non-standard fields are missing or coerced.",
    )

    @field_validator("data_quality_flags", mode="after")
    @classmethod
    def _deduplicate_flags(cls, value: list[str]) -> list[str]:
        return _normalize_flags(value)


class CanonicalPatient(SilverBaseModel):
    """Silver canonical patient demographics aligned with US Core Patient Profile."""

    patient_id: str = Field(..., min_length=1, description="Canonical patient identifier.")
    mrn: str | None = Field(default=None, description="Medical Record Number (v2-0203 MR).")
    family_name: str | None = None
    given_name: str | None = None
    birth_date: str | None = Field(
        default=None,
        description="ISO-8601 birth date (YYYY-MM-DD).",
    )
    age_years: int | None = Field(
        default=None,
        ge=0,
        le=130,
        description="Deterministic age in completed years at configured reference_date (or death date if deceased).",
    )
    administrative_gender: str | None = Field(
        default=None,
        description="FHIR administrative gender (male, female, other, unknown).",
    )
    birth_sex: str | None = Field(
        default=None,
        description="US Core birthsex extension value (M, F, UNK, ASKU).",
    )
    race_code: str | None = Field(default=None, description="US Core Race OMB category code.")
    race_display: str | None = Field(default=None, description="US Core Race display text.")
    ethnicity_code: str | None = Field(
        default=None,
        description="US Core Ethnicity OMB category code.",
    )
    ethnicity_display: str | None = Field(
        default=None,
        description="US Core Ethnicity display text.",
    )
    marital_status_code: str | None = None
    preferred_language: str | None = None
    city: str | None = None
    state: str | None = None
    postal_code: str | None = None
    is_deceased: bool = False
    deceased_datetime: str | None = None
    qaly: float | None = None
    daly: float | None = None
    source_system: str = Field(..., min_length=1)
    source_file: str = Field(..., min_length=1)
    source_record_hash: str = Field(..., min_length=64, max_length=64)


class CanonicalCondition(SilverBaseModel):
    """Silver canonical diagnosis/problem aligned with US Core Condition Profile."""

    condition_id: str = Field(..., min_length=1)
    patient_id: str = Field(..., min_length=1)
    encounter_id: str | None = None
    clinical_status: str | None = Field(
        default=None,
        description="FHIR condition-clinical code (active, recurrence, relapse, inactive, remission, resolved).",
    )
    verification_status: str | None = Field(
        default=None,
        description="FHIR condition-ver-status code (confirmed, provisional, differential, etc.).",
    )
    category_code: str | None = Field(
        default=None,
        description="US Core condition category (encounter-diagnosis, problem-list-item, health-concern).",
    )
    code_system: str | None = Field(
        default=None,
        description="Code system URI (e.g., http://snomed.info/sct or http://hl7.org/fhir/sid/icd-10-cm).",
    )
    code: str = Field(..., min_length=1, description="Primary diagnosis/problem code.")
    display: str | None = None
    is_active: bool = False
    is_chronic_clinical: bool = Field(
        default=False,
        description="True when mapped via YAML crosswalk to an active chronic clinical disease domain (excluding SDOH/admin findings).",
    )
    chronic_domain: str | None = Field(
        default=None,
        description="Normalized clinical comorbidity domain from declarative YAML crosswalk.",
    )
    onset_datetime: str | None = None
    abatement_datetime: str | None = None
    recorded_date: str | None = None
    source_system: str = Field(..., min_length=1)
    source_file: str = Field(..., min_length=1)
    source_record_hash: str = Field(..., min_length=64, max_length=64)


class CanonicalObservation(SilverBaseModel):
    """Silver canonical lab, vital sign, or screening observation aligned with US Core Observation."""

    observation_id: str = Field(..., min_length=1)
    patient_id: str = Field(..., min_length=1)
    encounter_id: str | None = None
    status: str | None = Field(default=None, description="FHIR observation status (final, amended, etc.).")
    category_code: str | None = Field(
        default=None,
        description="Observation category code (vital-signs, laboratory, social-history, survey).",
    )
    code_system: str | None = Field(default=None, description="Terminology system URI (e.g., http://loinc.org).")
    code: str = Field(..., min_length=1, description="Primary observation code (typically LOINC).")
    display: str | None = None
    effective_datetime: str | None = None
    issued_datetime: str | None = None
    value_type: ObservationValueType = "missing"
    value_numeric: float | None = None
    value_unit: str | None = None
    value_code: str | None = None
    value_string: str | None = None
    systolic_bp_mmhg: float | None = Field(
        default=None,
        description="Extracted systolic blood pressure (LOINC 8480-6) for US Core BP panel observations.",
    )
    diastolic_bp_mmhg: float | None = Field(
        default=None,
        description="Extracted diastolic blood pressure (LOINC 8462-4) for US Core BP panel observations.",
    )
    component_count: int = Field(default=0, ge=0)
    source_system: str = Field(..., min_length=1)
    source_file: str = Field(..., min_length=1)
    source_record_hash: str = Field(..., min_length=64, max_length=64)


class CanonicalEncounter(SilverBaseModel):
    """Silver canonical clinical encounter aligned with US Core Encounter Profile."""

    encounter_id: str = Field(..., min_length=1)
    patient_id: str = Field(..., min_length=1)
    status: str | None = None
    class_code: str | None = Field(
        default=None,
        description="HL7 v3 ActCode encounter class (AMB, IMP, EMER, HH, VR).",
    )
    type_system: str | None = None
    type_code: str | None = None
    type_display: str | None = None
    reason_code: str | None = None
    reason_display: str | None = None
    start_datetime: str | None = None
    end_datetime: str | None = None
    duration_minutes: float | None = Field(default=None, ge=0.0)
    performer_npi: str | None = None
    performer_display: str | None = None
    organization_display: str | None = None
    location_display: str | None = None
    is_ambulatory: bool = False
    source_system: str = Field(..., min_length=1)
    source_file: str = Field(..., min_length=1)
    source_record_hash: str = Field(..., min_length=64, max_length=64)


class CanonicalPatientEpisode(SilverBaseModel):
    """Patient-level Silver outpatient primary-care episode rollup for cohort sampling & simulation."""

    episode_id: str = Field(..., min_length=1)
    patient_id: str = Field(..., min_length=1)
    reference_date: str = Field(..., min_length=10, max_length=10)
    age_years: int | None = Field(default=None, ge=0, le=130)
    administrative_gender: str | None = None
    birth_sex: str | None = None
    state: str | None = None
    is_deceased: bool = False
    index_encounter_id: str | None = None
    index_encounter_datetime: str | None = None
    total_encounter_count: int = Field(default=0, ge=0)
    ambulatory_encounter_count: int = Field(default=0, ge=0)
    ed_or_inpatient_count: int = Field(default=0, ge=0)
    active_condition_count: int = Field(default=0, ge=0)
    chronic_condition_count: int = Field(default=0, ge=0)
    active_chronic_domains: list[str] = Field(default_factory=list)
    active_condition_codes: list[str] = Field(default_factory=list)
    active_condition_displays: list[str] = Field(default_factory=list)
    latest_systolic_bp_mmhg: float | None = None
    latest_diastolic_bp_mmhg: float | None = None
    latest_hba1c_pct: float | None = None
    latest_bmi: float | None = None
    latest_egfr: float | None = None
    latest_phq2_score: float | None = None
    complexity_tier: ComplexityTier = "low"
    valid_ecqm_ids: list[str] = Field(
        default_factory=list,
        description="Subset of the 7 locked CMS eCQM denominator measures applicable to this patient.",
    )
    open_care_gaps: list[str] = Field(
        default_factory=list,
        description="Subset of valid_ecqm_ids currently open/unmet at baseline.",
    )
    mandatory_safety_orders: list[str] = Field(
        default_factory=list,
        description="Deterministic clinical safety indicators mapped from baseline conditions/labs.",
    )
    unmeasured_clinical_needs: list[str] = Field(
        default_factory=list,
        description="Guideline-recommended clinical needs outside official CMS eCQM measures (Goodhart audit).",
    )
    source_system: str = Field(..., min_length=1)
    source_file: str = Field(..., min_length=1)
    source_bundle_hash: str = Field(..., min_length=64, max_length=64)

    @field_validator("valid_ecqm_ids", "open_care_gaps", mode="after")
    @classmethod
    def _validate_locked_ecqms(cls, value: list[str]) -> list[str]:
        invalid = [item for item in value if item not in LOCKED_ECQM_ALLOWLIST]
        if invalid:
            raise ValueError(
                f"eCQM IDs outside locked denominator allowlist {sorted(LOCKED_ECQM_ALLOWLIST)}: {invalid}"
            )
        return _normalize_flags(value)


class CanonicalMedication(SilverBaseModel):
    """Silver canonical medication order/statement aligned with US Core MedicationRequest."""

    medication_id: str = Field(..., min_length=1)
    patient_id: str = Field(..., min_length=1)
    encounter_id: str | None = None
    resource_type: Literal["MedicationRequest", "MedicationStatement"] = "MedicationRequest"
    status: str | None = None
    intent: str | None = None
    rxnorm_code: str | None = None
    code_system: str | None = None
    medication_name: str = Field(..., min_length=1)
    dosage_text: str | None = None
    authored_datetime: str | None = None
    is_active: bool = False
    source_system: str = Field(..., min_length=1)
    source_file: str = Field(..., min_length=1)
    source_record_hash: str = Field(..., min_length=64, max_length=64)


class CanonicalPatientBundle(BaseModel):
    """Validated canonical records yielded for a single patient across Silver tables."""

    model_config = ConfigDict(extra="forbid")

    patient: CanonicalPatient
    conditions: list[CanonicalCondition] = Field(default_factory=list)
    observations: list[CanonicalObservation] = Field(default_factory=list)
    encounters: list[CanonicalEncounter] = Field(default_factory=list)
    medications: list[CanonicalMedication] = Field(default_factory=list)
    episode: CanonicalPatientEpisode


class IngestionReport(BaseModel):
    """Structured summary returned when materializing Bronze -> Silver Parquet tables."""

    model_config = ConfigDict(extra="forbid")

    source_system: str
    source_path: str
    output_dir: str
    raw_files_scanned: int = Field(ge=0)
    skipped_non_patient_files: list[str] = Field(default_factory=list)
    patient_count: int = Field(ge=0)
    table_paths: dict[str, str]
    row_counts: dict[str, int]
    sha256_hashes: dict[str, str]
    quality_flag_counts: dict[str, int] = Field(default_factory=dict)


class CohortCriterionSpec(BaseModel):
    """Named SQL eligibility predicate evaluated sequentially during Gold cohort selection."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str = Field(..., min_length=1)
    description: str = Field(..., min_length=1)
    sql_predicate: str = Field(..., min_length=1)


class CohortStratumSpec(BaseModel):
    """Target sampling quota for a clinical complexity stratum."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    stratum_key: ComplexityTier
    description: str = Field(default="")
    target_quota: int = Field(..., ge=0)


class CohortSpec(BaseModel):
    """Declarative cohort sampling specification loaded from config/cohort_spec.yaml."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    cohort_id: str = Field(..., min_length=1)
    description: str = Field(default="")
    seed: int
    source_view: str = Field(default="patient_episodes", min_length=1)
    stratum_column: str = Field(default="complexity_tier", min_length=1)
    hash_delimiter: str = Field(default=":", min_length=1)
    eligibility_criteria: list[CohortCriterionSpec] = Field(default_factory=list)
    strata: list[CohortStratumSpec] = Field(..., min_length=1)


class EligibilityStepAudit(BaseModel):
    """Stepwise inclusion/exclusion count for a single named criterion."""

    model_config = ConfigDict(extra="forbid")

    step_order: int = Field(..., ge=1)
    criterion_name: str
    description: str
    sql_predicate: str
    input_count: int = Field(..., ge=0)
    excluded_count: int = Field(..., ge=0)
    remaining_count: int = Field(..., ge=0)


class StratumAudit(BaseModel):
    """Per-stratum availability, quota, selection count, and shortfall audit record."""

    model_config = ConfigDict(extra="forbid")

    stratum_order: int = Field(..., ge=1)
    stratum_key: str
    description: str
    available_count: int = Field(..., ge=0)
    target_quota: int = Field(..., ge=0)
    selected_count: int = Field(..., ge=0)
    shortfall: bool
    selected_patient_ids: list[str] = Field(default_factory=list)


class CohortManifest(BaseModel):
    """Provenance, eligibility funnel, stratum accounting, and SHA-256 manifest for Gold cohorts."""

    model_config = ConfigDict(extra="forbid")

    cohort_id: str
    description: str
    seed: int
    hash_expression: str
    duckdb_version: str
    cohort_spec_sha256: str = Field(..., min_length=64, max_length=64)
    silver_input_hashes: dict[str, str]
    cohort_parquet_sha256: str = Field(..., min_length=64, max_length=64)
    total_silver_patients: int = Field(..., ge=0)
    total_excluded_patients: int = Field(..., ge=0)
    total_eligible_patients: int = Field(..., ge=0)
    total_target_quota: int = Field(..., ge=0)
    total_selected_patients: int = Field(..., ge=0)
    has_quota_shortfall: bool
    eligibility_funnel: list[EligibilityStepAudit]
    strata: list[StratumAudit]
