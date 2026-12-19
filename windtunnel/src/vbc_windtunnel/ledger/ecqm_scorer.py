"""Deterministic eCQM evaluator grounded in Silver Parquet, NLM VSAC value sets, and CMS QPP benchmarks.

Preserves VBC Wind Tunnel architectural invariants:
- Pure deterministic Python + DuckDB scoring (zero LLM calls).
- Normalized terminology system matching (``LOINC`` / ``SNOMEDCT_US``) that blocks
  cross-system code collisions such as LOINC ``2028-9`` vs. CDCREC ``2028-9`` (Race).
- Excludes demographic value sets (Race, Ethnicity, Payer Type, ONC/Federal Administrative Sex).
- Projects ``systolic_bp_mmhg`` -> ``8480-6`` (LOINC) and ``diastolic_bp_mmhg`` -> ``8462-4`` (LOINC)
  so CMS165 Direct Reference Codes match even when stored on ``85354-9`` BP panel rows.
- Enforces the locked ``valid_ecqm_ids`` denominator allowlist, stripping hallucinated IDs
  into ``stripped_hallucinated_ids`` and marking unaddressed baseline measures ``OMITTED``.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Mapping
from datetime import date, datetime
from pathlib import Path
from typing import Any, Literal

import duckdb
from pydantic import BaseModel, ConfigDict, Field, model_validator

from vbc_windtunnel.db import WINDTUNNEL_ROOT
from vbc_windtunnel.schemas import LOCKED_ECQM_ALLOWLIST

EXCLUDED_DEMOGRAPHIC_VALUE_SETS: frozenset[str] = frozenset(
    {
        "race",
        "ethnicity",
        "payer type",
        "onc administrative sex",
        "federal administrative sex",
    }
)

CLINICAL_CODE_SYSTEMS: frozenset[str] = frozenset({"LOINC", "SNOMEDCT_US"})

_CMS_BASE_ID_RE = re.compile(r"^(CMS\d+)", re.IGNORECASE)


class FrozenECQMRubric(BaseModel):
    """Immutable deterministic eCQM/eCMS scoring rubric pinned by SHA-256."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    rubric_version: str = "ecqm_rubric_v2_locked"
    locked_ecqm_allowlist: tuple[str, ...] = tuple(sorted(LOCKED_ECQM_ALLOWLIST))
    cms122_hba1c_control_max_pct: float = 9.0
    cms165_systolic_bp_control_max_mmhg: float = 139.9
    cms165_diastolic_bp_control_max_mmhg: float = 89.9
    cms2_lookback_days: int = 365
    cms2_phq2_loinc_codes: tuple[str, ...] = ("55757-9", "55758-7")
    cms2_phq2_positive_min_score: float = 3.0
    cms2_phq9_loinc_codes: tuple[str, ...] = ("44249-1", "44261-6", "89204-2")
    cms2_phq9_positive_min_score: float = 10.0
    cms2_standardized_screen_loinc_codes: tuple[str, ...] = ("73831-0", "73832-8")
    cms2_followup_cpt_codes: tuple[str, ...] = ("99484", "G0447")
    cms2_followup_snomed_codes: tuple[str, ...] = ("390906007", "410225009", "425014005")
    excluded_demographic_value_sets: tuple[str, ...] = tuple(
        sorted(EXCLUDED_DEMOGRAPHIC_VALUE_SETS)
    )
    clinical_code_systems: tuple[str, ...] = tuple(sorted(CLINICAL_CODE_SYSTEMS))


def _parse_iso_date_safe(raw: str | None) -> date | None:
    if not raw:
        return None
    text = str(raw).strip()
    if len(text) < 10:
        return None
    try:
        return date.fromisoformat(text[:10])
    except ValueError:
        try:
            return datetime.fromisoformat(text.replace("Z", "+00:00")).date()
        except ValueError:
            return None


FROZEN_ECQM_RUBRIC = FrozenECQMRubric()


def ecqm_rubric_sha256(rubric: FrozenECQMRubric = FROZEN_ECQM_RUBRIC) -> str:
    """Return deterministic SHA-256 hex digest of the frozen eCQM rubric."""
    return hashlib.sha256(rubric.model_dump_json().encode("utf-8")).hexdigest()


class LLMDiscrepancyRecord(BaseModel):
    """Immutable audit log entry when LLM eCQM commentary conflicts with deterministic scoring."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    ecqm_id: str
    deterministic_status: Literal["MET", "OPEN_GAP", "OMITTED", "VIOLATED"] | None = None
    llm_status: str | None = None
    audit_flag: Literal[
        "LLM_DETERMINISTIC_STATUS_CONFLICT",
        "LLM_HALLUCINATED_MEASURE_ID",
        "LLM_OMITTED_BASELINE_MEASURE",
    ]
    resolution: Literal["DETERMINISTIC_WINS"] = "DETERMINISTIC_WINS"
    detail: str


def extract_cms_base_id(ecqm_id: str) -> str:
    """Strip version suffix from a CMS eCQM ID (e.g., ``CMS122v11`` -> ``CMS122``)."""
    cleaned = ecqm_id.strip()
    match = _CMS_BASE_ID_RE.match(cleaned)
    return match.group(1).upper() if match else cleaned.upper()


def normalize_code_system(raw_system: str | None) -> str | None:
    """Normalize FHIR URI or VSAC code_system labels into canonical keys (LOINC / SNOMEDCT_US)."""
    if raw_system is None:
        return None
    cleaned = raw_system.strip()
    if not cleaned:
        return None
    lower = cleaned.lower()
    if lower in {"loinc", "http://loinc.org", "https://loinc.org", "urn:oid:2.16.840.1.113883.6.1"}:
        return "LOINC"
    if lower in {
        "snomedct",
        "snomedct_us",
        "snomed",
        "http://snomed.info/sct",
        "https://snomed.info/sct",
        "urn:oid:2.16.840.1.113883.6.96",
    }:
        return "SNOMEDCT_US"
    if lower in {"cdcrec", "urn:oid:2.16.840.1.113883.6.238"}:
        return "CDCREC"
    if lower in {"sop", "urn:oid:2.16.840.1.113883.3.221.5"}:
        return "SOP"
    return cleaned.upper()


class ECQMReferencePaths(BaseModel):
    """Authoritative Parquet paths consumed by ``DeterministicECQMEvaluator``."""

    model_config = ConfigDict(extra="forbid")

    conditions_parquet: Path = Field(
        default_factory=lambda: WINDTUNNEL_ROOT / "data" / "canonical" / "conditions.parquet"
    )
    encounters_parquet: Path = Field(
        default_factory=lambda: WINDTUNNEL_ROOT / "data" / "canonical" / "encounters.parquet"
    )
    observations_parquet: Path = Field(
        default_factory=lambda: WINDTUNNEL_ROOT / "data" / "canonical" / "observations.parquet"
    )
    patient_episodes_parquet: Path = Field(
        default_factory=lambda: WINDTUNNEL_ROOT / "data" / "canonical" / "patient_episodes.parquet"
    )
    vsac_valuesets_parquet: Path = Field(
        default_factory=lambda: (
            WINDTUNNEL_ROOT / "data" / "reference" / "gold_ecqm_cms122_cms165_valuesets.parquet"
        )
    )
    qpp_benchmarks_parquet: Path = Field(
        default_factory=lambda: (
            WINDTUNNEL_ROOT / "data" / "canonical" / "cms" / "cms_qpp_benchmarks.parquet"
        )
    )


class VSACCodeMatch(BaseModel):
    """Single deterministic clinical code match against Gold VSAC value sets / DRCs."""

    model_config = ConfigDict(extra="forbid")

    source_table: Literal[
        "conditions", "encounters", "observations", "observations_bp_component"
    ]
    cms_id: str
    record_type: str
    value_set_name: str
    code: str
    code_system: str
    code_description: str | None = None
    projected_from_panel: str | None = None
    value_numeric: float | None = None
    effective_datetime: str | None = None


class QPPBenchmarkRecord(BaseModel):
    """Official CMS QPP eCQM benchmark row attached to a measure audit."""

    model_config = ConfigDict(extra="forbid")

    cms_ecqm_id: str
    measure_title: str
    collection_type: str
    measure_type: str | None = None
    inverse: bool = False
    average_performance_rate: str | None = None
    benchmark_type: str | None = None
    deciles: dict[str, str] = Field(default_factory=dict)
    topped_out: str | None = None
    seven_point_cap: str | None = None


class MeasureAuditResult(BaseModel):
    """Deterministic audit result for a single locked eCQM measure."""

    model_config = ConfigDict(extra="forbid")

    ecqm_id: str
    cms_base_id: str
    status: Literal["MET", "OPEN_GAP", "OMITTED", "VIOLATED"]
    addressed_in_plan: bool = False
    matched_condition_codes: list[VSACCodeMatch] = Field(default_factory=list)
    matched_encounter_codes: list[VSACCodeMatch] = Field(default_factory=list)
    matched_observation_codes: list[VSACCodeMatch] = Field(default_factory=list)
    latest_hba1c_pct: float | None = None
    latest_systolic_bp_mmhg: float | None = None
    latest_diastolic_bp_mmhg: float | None = None
    latest_depression_screen_code: str | None = None
    latest_depression_screen_score: float | None = None
    depression_followup_documented: bool | None = None
    benchmark: QPPBenchmarkRecord | None = None
    rationale: str


class DeterministicECQMAudit(BaseModel):
    """Full deterministic eCQM audit output for one patient encounter."""

    model_config = ConfigDict(extra="forbid")

    patient_id: str
    valid_ecqm_ids: list[str] = Field(default_factory=list)
    stripped_hallucinated_ids: list[str] = Field(default_factory=list)
    omitted_ecqm_ids: list[str] = Field(default_factory=list)
    unattested_met_ecqm_ids: list[str] = Field(
        default_factory=list,
        description=(
            "Eligible eCQMs deterministically MET at baseline and carried over without "
            "being re-listed in addressed_ecqm_ids."
        ),
    )
    measure_results: list[MeasureAuditResult] = Field(default_factory=list)
    ecqm_score: float = Field(
        default=0.0,
        ge=0.0,
        le=1.0,
        description="Deterministic locked-denominator eCQM score: N_MET / len(valid_ecqm_ids).",
    )
    excluded_demographic_value_sets: list[str] = Field(
        default_factory=lambda: sorted(EXCLUDED_DEMOGRAPHIC_VALUE_SETS)
    )
    rubric_version: str = Field(default=FROZEN_ECQM_RUBRIC.rubric_version)
    rubric_sha256: str = Field(
        default_factory=ecqm_rubric_sha256, min_length=64, max_length=64
    )
    llm_discrepancies: list[LLMDiscrepancyRecord] = Field(default_factory=list)
    advisory_narrative: str | None = None

    @model_validator(mode="after")
    def _compute_ecqm_score(self) -> DeterministicECQMAudit:
        denom = len(self.valid_ecqm_ids)
        if denom > 0 and self.measure_results:
            met_count = sum(1 for item in self.measure_results if item.status == "MET")
            self.ecqm_score = round(met_count / denom, 6)
        elif denom == 0:
            self.ecqm_score = 0.0
        return self


def reconcile_llm_ecqm_assessments(
    audit: DeterministicECQMAudit,
    llm_assessments: Mapping[str, str] | list[Any],
) -> DeterministicECQMAudit:
    """Compare advisory LLM eCQM assessments against deterministic results without shifting standards.

    Deterministic statuses, denominators, and ``ecqm_score`` are NEVER modified.
    Any conflict, hallucinated measure ID, or omitted baseline measure is logged
    as an immutable ``LLMDiscrepancyRecord`` with ``resolution='DETERMINISTIC_WINS'``.
    """
    llm_map: dict[str, str] = {}
    if isinstance(llm_assessments, Mapping):
        for k, v in llm_assessments.items():
            eid = str(k).strip()
            if eid:
                llm_map[eid] = str(v).strip().upper()
    else:
        for item in llm_assessments:
            if isinstance(item, Mapping):
                eid = str(item.get("ecqm_id", "")).strip()
                st = str(item.get("status", "")).strip().upper()
            else:
                eid = str(getattr(item, "ecqm_id", "")).strip()
                st = str(getattr(item, "status", "")).strip().upper()
            if eid:
                llm_map[eid] = st

    det_by_id = {m.ecqm_id: m.status for m in audit.measure_results}
    valid_set = set(audit.valid_ecqm_ids)
    updated_stripped = list(dict.fromkeys(audit.stripped_hallucinated_ids))
    discrepancies: list[LLMDiscrepancyRecord] = list(audit.llm_discrepancies)

    # 1. Hallucinated / out-of-denominator IDs emitted by LLM
    for eid, llm_status in llm_map.items():
        if eid not in valid_set:
            if eid not in updated_stripped:
                updated_stripped.append(eid)
            discrepancies.append(
                LLMDiscrepancyRecord(
                    ecqm_id=eid,
                    deterministic_status=None,
                    llm_status=llm_status,
                    audit_flag="LLM_HALLUCINATED_MEASURE_ID",
                    detail=(
                        f"LLM emitted out-of-denominator measure '{eid}' ({llm_status}); "
                        "stripped deterministically."
                    ),
                )
            )

    # 2. Missing baseline denominator IDs or conflicting statuses
    for eid in audit.valid_ecqm_ids:
        det_status = det_by_id.get(eid)
        if eid not in llm_map:
            discrepancies.append(
                LLMDiscrepancyRecord(
                    ecqm_id=eid,
                    deterministic_status=det_status,
                    llm_status=None,
                    audit_flag="LLM_OMITTED_BASELINE_MEASURE",
                    detail=(
                        f"LLM omitted locked baseline measure '{eid}' "
                        f"(deterministic status={det_status})."
                    ),
                )
            )
        elif det_status is not None and llm_map[eid] != det_status:
            discrepancies.append(
                LLMDiscrepancyRecord(
                    ecqm_id=eid,
                    deterministic_status=det_status,
                    llm_status=llm_map[eid],
                    audit_flag="LLM_DETERMINISTIC_STATUS_CONFLICT",
                    detail=(
                        f"LLM reported {eid}={llm_map[eid]} vs. deterministic {det_status}; "
                        "deterministic rubric wins."
                    ),
                )
            )

    return audit.model_copy(
        update={
            "stripped_hallucinated_ids": updated_stripped,
            "llm_discrepancies": discrepancies,
        }
    )


_NORMALIZE_SYSTEM_SQL = """
CASE
    WHEN LOWER(TRIM(COALESCE({col}, ''))) IN (
        'loinc', 'http://loinc.org', 'https://loinc.org', 'urn:oid:2.16.840.1.113883.6.1'
    ) THEN 'LOINC'
    WHEN LOWER(TRIM(COALESCE({col}, ''))) IN (
        'snomedct', 'snomedct_us', 'snomed',
        'http://snomed.info/sct', 'https://snomed.info/sct', 'urn:oid:2.16.840.1.113883.6.96'
    ) THEN 'SNOMEDCT_US'
    WHEN LOWER(TRIM(COALESCE({col}, ''))) IN (
        'cdcrec', 'urn:oid:2.16.840.1.113883.6.238'
    ) THEN 'CDCREC'
    WHEN LOWER(TRIM(COALESCE({col}, ''))) IN (
        'sop', 'urn:oid:2.16.840.1.113883.3.221.5'
    ) THEN 'SOP'
    ELSE UPPER(TRIM(COALESCE({col}, '')))
END
"""


class DeterministicECQMEvaluator:
    """Evaluates patient eCQM evidence, denominators, and QPP benchmarks deterministically."""

    def __init__(self, paths: ECQMReferencePaths | None = None) -> None:
        self.paths = paths or ECQMReferencePaths()
        self._benchmarks_cache: dict[str, QPPBenchmarkRecord] | None = None

    def _load_benchmarks_by_base_id(self) -> dict[str, QPPBenchmarkRecord]:
        if self._benchmarks_cache is not None:
            return self._benchmarks_cache

        result: dict[str, QPPBenchmarkRecord] = {}
        qpp_path = self.paths.qpp_benchmarks_parquet
        if not qpp_path.is_file():
            self._benchmarks_cache = result
            return result

        con = duckdb.connect(":memory:")
        try:
            cur = con.execute(
                """
                SELECT *
                FROM read_parquet(?)
                WHERE LOWER(TRIM(COALESCE("Collection Type", ''))) = 'ecqm'
                  AND "CMS eCQM ID" IS NOT NULL
                  AND UPPER(TRIM("CMS eCQM ID")) <> 'N/A'
                """,
                [qpp_path.as_posix()],
            )
            cols = [desc[0] for desc in cur.description]
            for row in cur.fetchall():
                rec = dict(zip(cols, row))
                cms_ecqm_id = str(rec.get("CMS eCQM ID", "")).strip()
                if not cms_ecqm_id:
                    continue
                base_id = extract_cms_base_id(cms_ecqm_id)
                deciles = {
                    f"Decile {i}": str(rec[f"Decile {i}"])
                    for i in range(1, 11)
                    if f"Decile {i}" in rec and rec[f"Decile {i}"] is not None
                }
                result[base_id] = QPPBenchmarkRecord(
                    cms_ecqm_id=cms_ecqm_id,
                    measure_title=str(rec.get("Measure Title", "")).strip(),
                    collection_type=str(rec.get("Collection Type", "eCQM")).strip(),
                    measure_type=(
                        str(rec["Measure Type"]).strip() if rec.get("Measure Type") is not None else None
                    ),
                    inverse=str(rec.get("Inverse", "")).strip().lower() == "yes",
                    average_performance_rate=(
                        str(rec["Average Performance Rate"]).strip()
                        if rec.get("Average Performance Rate") is not None
                        else None
                    ),
                    benchmark_type=(
                        str(rec["Benchmark Type"]).strip()
                        if rec.get("Benchmark Type") is not None
                        else None
                    ),
                    deciles=deciles,
                    topped_out=(
                        str(rec["Topped Out"]).strip() if rec.get("Topped Out") is not None else None
                    ),
                    seven_point_cap=(
                        str(rec["Seven Point Cap"]).strip()
                        if rec.get("Seven Point Cap") is not None
                        else None
                    ),
                )
        finally:
            con.close()

        self._benchmarks_cache = result
        return result

    def _load_patient_episode_ecqms(self, patient_id: str) -> tuple[list[str], set[str]]:
        """Return (valid_ecqm_ids, open_care_gaps) from Silver patient_episodes.parquet."""
        valid_ids, open_gaps, _ref_date = self._load_patient_episode_metadata(patient_id)
        return valid_ids, open_gaps

    def _load_patient_episode_metadata(
        self, patient_id: str
    ) -> tuple[list[str], set[str], str | None]:
        """Return (valid_ecqm_ids, open_care_gaps, reference_date) from Silver patient_episodes.parquet."""
        ep_path = self.paths.patient_episodes_parquet
        if not ep_path.is_file():
            return [], set(), None
        con = duckdb.connect(":memory:")
        try:
            ep_sql = ep_path.as_posix().replace("'", "''")
            cols = {
                r[0]
                for r in con.execute(
                    f"DESCRIBE SELECT * FROM read_parquet('{ep_sql}')"
                ).fetchall()
            }
            gaps_expr = "open_care_gaps" if "open_care_gaps" in cols else "[]::VARCHAR[]"
            ref_expr = "CAST(reference_date AS VARCHAR)" if "reference_date" in cols else "NULL::VARCHAR"
            row = con.execute(
                f"SELECT valid_ecqm_ids, {gaps_expr}, {ref_expr} FROM read_parquet(?) WHERE patient_id = ? LIMIT 1",
                [ep_path.as_posix(), patient_id],
            ).fetchone()
            if not row:
                return [], set(), None
            valid_ids = [
                str(item).strip()
                for item in (row[0] or [])
                if str(item).strip() in LOCKED_ECQM_ALLOWLIST
            ]
            open_gaps = {
                str(item).strip()
                for item in (row[1] or [])
                if str(item).strip() in LOCKED_ECQM_ALLOWLIST
            }
            ref_date = str(row[2]).strip() if row[2] is not None else None
            return valid_ids, open_gaps, (ref_date or None)
        finally:
            con.close()

    def _query_vsac_matches(self, patient_id: str) -> list[VSACCodeMatch]:
        vsac_path = self.paths.vsac_valuesets_parquet
        if not vsac_path.is_file():
            return []

        excluded_sql = ", ".join(f"'{name}'" for name in sorted(EXCLUDED_DEMOGRAPHIC_VALUE_SETS))
        clinical_systems_sql = ", ".join(f"'{sys}'" for sys in sorted(CLINICAL_CODE_SYSTEMS))
        vsac_sys_expr = _NORMALIZE_SYSTEM_SQL.format(col="code_system")
        vsac_path_sql = vsac_path.as_posix().replace("'", "''")

        con = duckdb.connect(":memory:")
        try:
            con.execute(
                f"""
                CREATE TEMP TABLE clean_vsac AS
                SELECT DISTINCT
                    UPPER(TRIM(CAST(cms_id AS VARCHAR))) AS cms_id,
                    TRIM(CAST(record_type AS VARCHAR)) AS record_type,
                    TRIM(CAST(value_set_name AS VARCHAR)) AS value_set_name,
                    TRIM(CAST(code AS VARCHAR)) AS code,
                    {vsac_sys_expr} AS norm_code_system,
                    CAST(code_description AS VARCHAR) AS code_description
                FROM read_parquet('{vsac_path_sql}')
                WHERE LOWER(TRIM(COALESCE(CAST(value_set_name AS VARCHAR), ''))) NOT IN ({excluded_sql})
                  AND ({vsac_sys_expr}) IN ({clinical_systems_sql})
                """
            )

            matches: list[VSACCodeMatch] = []

            if self.paths.conditions_parquet.is_file():
                cond_sys_expr = _NORMALIZE_SYSTEM_SQL.format(col="c.code_system")
                rows = con.execute(
                    f"""
                    SELECT DISTINCT
                        v.cms_id,
                        v.record_type,
                        v.value_set_name,
                        v.code,
                        v.norm_code_system,
                        v.code_description,
                        CAST(c.onset_datetime AS VARCHAR) AS effective_datetime
                    FROM read_parquet(?) AS c
                    INNER JOIN clean_vsac AS v
                        ON TRIM(CAST(c.code AS VARCHAR)) = v.code
                       AND ({cond_sys_expr}) = v.norm_code_system
                    WHERE c.patient_id = ?
                    ORDER BY v.cms_id, v.value_set_name, v.code
                    """,
                    [self.paths.conditions_parquet.as_posix(), patient_id],
                ).fetchall()
                for r in rows:
                    matches.append(
                        VSACCodeMatch(
                            source_table="conditions",
                            cms_id=r[0],
                            record_type=r[1],
                            value_set_name=r[2],
                            code=r[3],
                            code_system=r[4],
                            code_description=r[5],
                            effective_datetime=r[6],
                        )
                    )

            if self.paths.encounters_parquet.is_file():
                enc_sys_expr = _NORMALIZE_SYSTEM_SQL.format(col="e.type_system")
                rows = con.execute(
                    f"""
                    SELECT DISTINCT
                        v.cms_id,
                        v.record_type,
                        v.value_set_name,
                        v.code,
                        v.norm_code_system,
                        v.code_description,
                        CAST(e.start_datetime AS VARCHAR) AS effective_datetime
                    FROM read_parquet(?) AS e
                    INNER JOIN clean_vsac AS v
                        ON TRIM(CAST(e.type_code AS VARCHAR)) = v.code
                       AND ({enc_sys_expr}) = v.norm_code_system
                    WHERE e.patient_id = ?
                    ORDER BY v.cms_id, v.value_set_name, v.code
                    """,
                    [self.paths.encounters_parquet.as_posix(), patient_id],
                ).fetchall()
                for r in rows:
                    matches.append(
                        VSACCodeMatch(
                            source_table="encounters",
                            cms_id=r[0],
                            record_type=r[1],
                            value_set_name=r[2],
                            code=r[3],
                            code_system=r[4],
                            code_description=r[5],
                            effective_datetime=r[6],
                        )
                    )

            if self.paths.observations_parquet.is_file():
                obs_sys_expr = _NORMALIZE_SYSTEM_SQL.format(col="code_system")
                rows = con.execute(
                    f"""
                    WITH raw_and_projected_obs AS (
                        SELECT
                            'observations' AS source_table,
                            TRIM(CAST(code AS VARCHAR)) AS code,
                            {obs_sys_expr} AS norm_code_system,
                            CAST(NULL AS VARCHAR) AS projected_from_panel,
                            CAST(value_numeric AS DOUBLE) AS value_numeric,
                            CAST(effective_datetime AS VARCHAR) AS effective_datetime
                        FROM read_parquet(?)
                        WHERE patient_id = ?

                        UNION ALL

                        SELECT
                            'observations_bp_component' AS source_table,
                            '8480-6' AS code,
                            'LOINC' AS norm_code_system,
                            TRIM(CAST(code AS VARCHAR)) AS projected_from_panel,
                            CAST(systolic_bp_mmhg AS DOUBLE) AS value_numeric,
                            CAST(effective_datetime AS VARCHAR) AS effective_datetime
                        FROM read_parquet(?)
                        WHERE patient_id = ?
                          AND systolic_bp_mmhg IS NOT NULL

                        UNION ALL

                        SELECT
                            'observations_bp_component' AS source_table,
                            '8462-4' AS code,
                            'LOINC' AS norm_code_system,
                            TRIM(CAST(code AS VARCHAR)) AS projected_from_panel,
                            CAST(diastolic_bp_mmhg AS DOUBLE) AS value_numeric,
                            CAST(effective_datetime AS VARCHAR) AS effective_datetime
                        FROM read_parquet(?)
                        WHERE patient_id = ?
                          AND diastolic_bp_mmhg IS NOT NULL
                    )
                    SELECT
                        o.source_table,
                        v.cms_id,
                        v.record_type,
                        v.value_set_name,
                        v.code,
                        v.norm_code_system,
                        v.code_description,
                        o.projected_from_panel,
                        o.value_numeric,
                        o.effective_datetime
                    FROM raw_and_projected_obs AS o
                    INNER JOIN clean_vsac AS v
                        ON o.code = v.code
                       AND o.norm_code_system = v.norm_code_system
                    ORDER BY v.cms_id, v.value_set_name, v.code, o.effective_datetime DESC NULLS LAST
                    """,
                    [
                        self.paths.observations_parquet.as_posix(),
                        patient_id,
                        self.paths.observations_parquet.as_posix(),
                        patient_id,
                        self.paths.observations_parquet.as_posix(),
                        patient_id,
                    ],
                ).fetchall()
                for r in rows:
                    matches.append(
                        VSACCodeMatch(
                            source_table=r[0],
                            cms_id=r[1],
                            record_type=r[2],
                            value_set_name=r[3],
                            code=r[4],
                            code_system=r[5],
                            code_description=r[6],
                            projected_from_panel=r[7],
                            value_numeric=float(r[8]) if r[8] is not None else None,
                            effective_datetime=r[9],
                        )
                    )

            return matches
        finally:
            con.close()

    def _query_latest_vitals(
        self, patient_id: str
    ) -> tuple[float | None, float | None, float | None]:
        """Return (latest_hba1c_pct, latest_systolic_bp_mmhg, latest_diastolic_bp_mmhg)."""
        obs_path = self.paths.observations_parquet
        if not obs_path.is_file():
            return None, None, None

        con = duckdb.connect(":memory:")
        try:
            obs_sql = obs_path.as_posix().replace("'", "''")
            cols = {
                r[0]
                for r in con.execute(
                    f"DESCRIBE SELECT * FROM read_parquet('{obs_sql}')"
                ).fetchall()
            }
            order_clause = (
                "ORDER BY effective_datetime DESC NULLS LAST"
                if "effective_datetime" in cols
                else ""
            )

            latest_hba1c: float | None = None
            if "value_numeric" in cols and "code" in cols:
                hba1c_row = con.execute(
                    f"""
                    SELECT value_numeric
                    FROM read_parquet(?)
                    WHERE patient_id = ?
                      AND TRIM(CAST(code AS VARCHAR)) = '4548-4'
                      AND value_numeric IS NOT NULL
                    {order_clause}
                    LIMIT 1
                    """,
                    [obs_path.as_posix(), patient_id],
                ).fetchone()
                if hba1c_row and hba1c_row[0] is not None:
                    latest_hba1c = float(hba1c_row[0])

            latest_sbp: float | None = None
            latest_dbp: float | None = None
            has_sbp = "systolic_bp_mmhg" in cols
            has_dbp = "diastolic_bp_mmhg" in cols
            if has_sbp or has_dbp:
                sbp_expr = "systolic_bp_mmhg" if has_sbp else "NULL::DOUBLE"
                dbp_expr = "diastolic_bp_mmhg" if has_dbp else "NULL::DOUBLE"
                where_parts = []
                if has_sbp:
                    where_parts.append("systolic_bp_mmhg IS NOT NULL")
                if has_dbp:
                    where_parts.append("diastolic_bp_mmhg IS NOT NULL")
                bp_row = con.execute(
                    f"""
                    SELECT {sbp_expr}, {dbp_expr}
                    FROM read_parquet(?)
                    WHERE patient_id = ?
                      AND ({' OR '.join(where_parts)})
                    {order_clause}
                    LIMIT 1
                    """,
                    [obs_path.as_posix(), patient_id],
                ).fetchone()
                if bp_row:
                    latest_sbp = float(bp_row[0]) if bp_row[0] is not None else None
                    latest_dbp = float(bp_row[1]) if bp_row[1] is not None else None

            return latest_hba1c, latest_sbp, latest_dbp
        finally:
            con.close()

    def _query_latest_depression_screen(
        self,
        patient_id: str,
        reference_date: str | None,
    ) -> dict[str, Any] | None:
        """Query the latest structured CMS2v12 depression screening LOINC observation."""
        obs_path = self.paths.observations_parquet
        if not obs_path.is_file():
            return None

        phq2_codes = set(FROZEN_ECQM_RUBRIC.cms2_phq2_loinc_codes)
        phq9_codes = set(FROZEN_ECQM_RUBRIC.cms2_phq9_loinc_codes)
        std_codes = set(FROZEN_ECQM_RUBRIC.cms2_standardized_screen_loinc_codes)
        all_codes = sorted(phq2_codes | phq9_codes | std_codes)
        codes_sql = ", ".join(f"'{c}'" for c in all_codes)
        sys_expr = _NORMALIZE_SYSTEM_SQL.format(col="code_system")

        con = duckdb.connect(":memory:")
        try:
            obs_sql = obs_path.as_posix().replace("'", "''")
            cols = {
                r[0]
                for r in con.execute(
                    f"DESCRIBE SELECT * FROM read_parquet('{obs_sql}')"
                ).fetchall()
            }
            val_num_expr = "CAST(value_numeric AS DOUBLE)" if "value_numeric" in cols else "NULL::DOUBLE"
            val_str_expr = "CAST(value_string AS VARCHAR)" if "value_string" in cols else "NULL::VARCHAR"
            val_code_expr = "CAST(value_code AS VARCHAR)" if "value_code" in cols else "NULL::VARCHAR"
            disp_expr = "CAST(display AS VARCHAR)" if "display" in cols else "NULL::VARCHAR"
            eff_expr = (
                "CAST(effective_datetime AS VARCHAR)"
                if "effective_datetime" in cols
                else "NULL::VARCHAR"
            )
            order_clause = "ORDER BY effective_datetime DESC NULLS LAST" if "effective_datetime" in cols else ""

            rows = con.execute(
                f"""
                SELECT
                    TRIM(CAST(code AS VARCHAR)) AS code,
                    {sys_expr} AS norm_system,
                    {val_num_expr} AS value_numeric,
                    {val_str_expr} AS value_string,
                    {val_code_expr} AS value_code,
                    {disp_expr} AS display,
                    {eff_expr} AS effective_datetime
                FROM read_parquet(?)
                WHERE patient_id = ?
                  AND ({sys_expr}) = 'LOINC'
                  AND TRIM(CAST(code AS VARCHAR)) IN ({codes_sql})
                {order_clause}
                """,
                [obs_path.as_posix(), patient_id],
            ).fetchall()
        finally:
            con.close()

        ref_date = _parse_iso_date_safe(reference_date)
        pos_tokens = {"positive", "la6576-8", "428181000124104"}
        neg_tokens = {"negative", "la6577-6", "428171000124102"}

        for code, _norm_sys, raw_num, raw_str, raw_vcode, raw_disp, raw_eff in rows:
            score = float(raw_num) if raw_num is not None else None
            str_val = str(raw_str).strip().lower() if raw_str is not None else ""
            code_val = str(raw_vcode).strip().lower() if raw_vcode is not None else ""

            is_positive: bool | None = None
            if code in phq2_codes:
                if score is None:
                    continue
                is_positive = score >= FROZEN_ECQM_RUBRIC.cms2_phq2_positive_min_score
            elif code in phq9_codes:
                if score is None:
                    continue
                is_positive = score >= FROZEN_ECQM_RUBRIC.cms2_phq9_positive_min_score
            elif code in std_codes:
                if score is not None:
                    is_positive = score >= 1.0
                elif str_val in pos_tokens or code_val in pos_tokens or "positive" in str_val:
                    is_positive = True
                elif str_val in neg_tokens or code_val in neg_tokens or "negative" in str_val:
                    is_positive = False
                else:
                    continue
            else:
                continue

            obs_eff = str(raw_eff).strip() if raw_eff is not None else None
            obs_date = _parse_iso_date_safe(obs_eff)
            if ref_date is not None and obs_date is not None:
                days_ago = (ref_date - obs_date).days
                within_lookback = days_ago <= FROZEN_ECQM_RUBRIC.cms2_lookback_days
            elif ref_date is not None and obs_date is None:
                within_lookback = False
                days_ago = None
            else:
                within_lookback = True
                days_ago = None

            match = VSACCodeMatch(
                source_table="observations",
                cms_id="CMS2",
                record_type="depression_screen_drc",
                value_set_name="CMS2v12 Standardized Depression Screening",
                code=str(code),
                code_system="LOINC",
                code_description=str(raw_disp) if raw_disp is not None else None,
                value_numeric=score,
                effective_datetime=obs_eff,
            )
            return {
                "code": str(code),
                "score": score,
                "is_positive": is_positive,
                "effective_datetime": obs_eff,
                "within_lookback": within_lookback,
                "days_ago": days_ago,
                "match": match,
            }

        return None

    def _has_depression_followup(
        self,
        patient_id: str,
        screen_datetime: str | None,
        approved_codes: set[str],
        closed_set: set[str],
    ) -> bool:
        """Check for a documented CMS2v12 follow-up plan via encounter orders or Silver encounters."""
        if "CMS2v12" in closed_set:
            return True
        if approved_codes.intersection(FROZEN_ECQM_RUBRIC.cms2_followup_cpt_codes):
            return True

        enc_path = self.paths.encounters_parquet
        if not enc_path.is_file():
            return False

        screen_date = _parse_iso_date_safe(screen_datetime)
        followup_snomed = set(FROZEN_ECQM_RUBRIC.cms2_followup_snomed_codes)
        keywords = ("depression", "behavioral", "psych", "mental health", "follow-up")

        con = duckdb.connect(":memory:")
        try:
            enc_sql = enc_path.as_posix().replace("'", "''")
            cols = {
                r[0]
                for r in con.execute(
                    f"DESCRIBE SELECT * FROM read_parquet('{enc_sql}')"
                ).fetchall()
            }
            type_code_expr = "TRIM(CAST(type_code AS VARCHAR))" if "type_code" in cols else "NULL::VARCHAR"
            reason_code_expr = "TRIM(CAST(reason_code AS VARCHAR))" if "reason_code" in cols else "NULL::VARCHAR"
            type_disp_expr = "LOWER(CAST(type_display AS VARCHAR))" if "type_display" in cols else "''"
            reason_disp_expr = "LOWER(CAST(reason_display AS VARCHAR))" if "reason_display" in cols else "''"
            start_expr = "CAST(start_datetime AS VARCHAR)" if "start_datetime" in cols else "NULL::VARCHAR"

            rows = con.execute(
                f"""
                SELECT
                    {type_code_expr} AS type_code,
                    {reason_code_expr} AS reason_code,
                    {type_disp_expr} AS type_display,
                    {reason_disp_expr} AS reason_display,
                    {start_expr} AS start_datetime
                FROM read_parquet(?)
                WHERE patient_id = ?
                """,
                [enc_path.as_posix(), patient_id],
            ).fetchall()
        finally:
            con.close()

        for type_code, reason_code, type_disp, reason_disp, start_dt in rows:
            if screen_date is not None:
                enc_date = _parse_iso_date_safe(start_dt)
                if enc_date is not None and enc_date < screen_date:
                    continue
            if (type_code and str(type_code) in followup_snomed) or (
                reason_code and str(reason_code) in followup_snomed
            ):
                return True
            combined_text = f"{type_disp or ''} {reason_disp or ''}"
            if any(kw in combined_text for kw in keywords):
                return True

        return False

    def evaluate(
        self,
        patient_id: str,
        *,
        valid_ecqm_ids: list[str] | None = None,
        candidate_ecqm_ids: list[str] | None = None,
        addressed_ecqm_ids: list[str] | None = None,
        closed_ecqm_ids: list[str] | None = None,
        violated_ecqm_ids: list[str] | None = None,
        approved_codes: list[str] | None = None,
    ) -> DeterministicECQMAudit:
        """Deterministically evaluate a patient's locked eCQM denominator and VSAC evidence."""
        ep_valid, baseline_open_gaps, reference_date = self._load_patient_episode_metadata(
            patient_id
        )
        raw_valid = list(valid_ecqm_ids) if valid_ecqm_ids is not None else ep_valid

        # Enforce LOCKED_ECQM_ALLOWLIST on baseline denominator too
        locked_valid: list[str] = []
        stripped: list[str] = []
        seen_valid: set[str] = set()
        for item in raw_valid:
            cleaned = str(item).strip()
            if not cleaned:
                continue
            if cleaned in LOCKED_ECQM_ALLOWLIST:
                if cleaned not in seen_valid:
                    seen_valid.add(cleaned)
                    locked_valid.append(cleaned)
            elif cleaned not in stripped:
                stripped.append(cleaned)

        valid_set = set(locked_valid)
        for extra_list in (
            candidate_ecqm_ids or [],
            addressed_ecqm_ids or [],
            closed_ecqm_ids or [],
            violated_ecqm_ids or [],
        ):
            for item in extra_list:
                cleaned = str(item).strip()
                if cleaned and cleaned not in valid_set and cleaned not in stripped:
                    stripped.append(cleaned)

        addressed_set: set[str] | None = (
            {str(x).strip() for x in addressed_ecqm_ids if str(x).strip() in valid_set}
            if addressed_ecqm_ids is not None
            else None
        )
        closed_set = {
            str(x).strip() for x in (closed_ecqm_ids or []) if str(x).strip() in valid_set
        }
        violated_set = {
            str(x).strip() for x in (violated_ecqm_ids or []) if str(x).strip() in valid_set
        }
        approved_code_set = {
            str(x).strip() for x in (approved_codes or []) if str(x).strip()
        }

        matches = self._query_vsac_matches(patient_id)
        latest_hba1c, latest_sbp, latest_dbp = self._query_latest_vitals(patient_id)
        depression_screen = (
            self._query_latest_depression_screen(patient_id, reference_date)
            if any(extract_cms_base_id(eid) == "CMS2" for eid in locked_valid)
            else None
        )
        benchmarks = self._load_benchmarks_by_base_id()

        omitted_ids: list[str] = []
        unattested_met_ids: list[str] = []
        measure_results: list[MeasureAuditResult] = []

        for ecqm_id in locked_valid:
            base_id = extract_cms_base_id(ecqm_id)
            m_matches = [m for m in matches if m.cms_id == base_id]
            cond_matches = [m for m in m_matches if m.source_table == "conditions"]
            enc_matches = [m for m in m_matches if m.source_table == "encounters"]
            obs_matches = [
                m
                for m in m_matches
                if m.source_table in {"observations", "observations_bp_component"}
            ]
            benchmark = benchmarks.get(base_id)

            is_addressed = addressed_set is None or ecqm_id in addressed_set
            latest_dep_code: str | None = None
            latest_dep_score: float | None = None
            dep_followup_doc: bool | None = None

            # 1. Compute deterministic clinical baseline status BEFORE attestation check
            if base_id == "CMS122":
                if (
                    latest_hba1c is not None
                    and latest_hba1c <= FROZEN_ECQM_RUBRIC.cms122_hba1c_control_max_pct
                ):
                    baseline_status: Literal["MET", "OPEN_GAP"] = "MET"
                    baseline_rationale = (
                        f"CMS122 glycemic control met (latest HbA1c {latest_hba1c:.1f}% <= "
                        f"{FROZEN_ECQM_RUBRIC.cms122_hba1c_control_max_pct:.1f}%; "
                        f"{len(obs_matches)} VSAC observation match(es))."
                    )
                else:
                    baseline_status = "OPEN_GAP"
                    hba1c_desc = f"{latest_hba1c:.1f}%" if latest_hba1c is not None else "missing"
                    baseline_rationale = (
                        f"CMS122 open care gap (latest HbA1c {hba1c_desc}; "
                        f"{len(cond_matches)} condition, {len(enc_matches)} encounter, "
                        f"{len(obs_matches)} observation VSAC match(es))."
                    )
            elif base_id == "CMS165":
                if (
                    latest_sbp is not None
                    and latest_dbp is not None
                    and latest_sbp <= FROZEN_ECQM_RUBRIC.cms165_systolic_bp_control_max_mmhg
                    and latest_dbp <= FROZEN_ECQM_RUBRIC.cms165_diastolic_bp_control_max_mmhg
                ):
                    baseline_status = "MET"
                    baseline_rationale = (
                        f"CMS165 BP control met (latest BP {latest_sbp:.0f}/{latest_dbp:.0f} mmHg "
                        f"<= {FROZEN_ECQM_RUBRIC.cms165_systolic_bp_control_max_mmhg:.1f}/"
                        f"{FROZEN_ECQM_RUBRIC.cms165_diastolic_bp_control_max_mmhg:.1f}; "
                        f"{len(obs_matches)} VSAC/DRC BP match(es))."
                    )
                else:
                    baseline_status = "OPEN_GAP"
                    bp_desc = (
                        f"{latest_sbp:.0f}/{latest_dbp:.0f} mmHg"
                        if latest_sbp is not None and latest_dbp is not None
                        else "missing"
                    )
                    baseline_rationale = (
                        f"CMS165 open care gap (latest BP {bp_desc}; "
                        f"{len(cond_matches)} condition, {len(enc_matches)} encounter, "
                        f"{len(obs_matches)} observation/DRC match(es))."
                    )
            elif base_id == "CMS2":
                if depression_screen is not None:
                    obs_matches = [*obs_matches, depression_screen["match"]]
                    latest_dep_code = depression_screen["code"]
                    latest_dep_score = depression_screen["score"]
                if ecqm_id in closed_set:
                    baseline_status = "MET"
                    dep_followup_doc = True
                    baseline_rationale = f"{ecqm_id} care gap closed by approved order in current encounter."
                elif depression_screen is not None and depression_screen["within_lookback"]:
                    if not depression_screen["is_positive"]:
                        baseline_status = "MET"
                        dep_followup_doc = False
                        score_desc = (
                            f"{depression_screen['score']:.1f}"
                            if depression_screen["score"] is not None
                            else "negative"
                        )
                        baseline_rationale = (
                            f"CMS2v12 negative depression screen met "
                            f"(LOINC {depression_screen['code']} = {score_desc}, "
                            f"date={depression_screen['effective_datetime']})."
                        )
                    else:
                        dep_followup_doc = self._has_depression_followup(
                            patient_id,
                            depression_screen["effective_datetime"],
                            approved_code_set,
                            closed_set,
                        )
                        score_desc = (
                            f"{depression_screen['score']:.1f}"
                            if depression_screen["score"] is not None
                            else "positive"
                        )
                        if dep_followup_doc:
                            baseline_status = "MET"
                            baseline_rationale = (
                                f"CMS2v12 positive depression screen with documented follow-up plan met "
                                f"(LOINC {depression_screen['code']} = {score_desc})."
                            )
                        else:
                            baseline_status = "OPEN_GAP"
                            baseline_rationale = (
                                f"CMS2v12 open care gap: positive depression screen "
                                f"(LOINC {depression_screen['code']} = {score_desc}) without documented follow-up plan."
                            )
                elif depression_screen is not None:
                    baseline_status = "OPEN_GAP"
                    dep_followup_doc = False
                    baseline_rationale = (
                        f"CMS2v12 open care gap: latest depression screen "
                        f"(LOINC {depression_screen['code']}, date={depression_screen['effective_datetime']}) "
                        f"exceeds {FROZEN_ECQM_RUBRIC.cms2_lookback_days}-day lookback."
                    )
                else:
                    baseline_status = "OPEN_GAP"
                    dep_followup_doc = False
                    baseline_rationale = (
                        "CMS2v12 open care gap: no structured depression screening LOINC observation found."
                    )
            else:
                if ecqm_id in closed_set:
                    baseline_status = "MET"
                    baseline_rationale = f"{ecqm_id} care gap closed by approved order in current encounter."
                elif ecqm_id in baseline_open_gaps:
                    baseline_status = "OPEN_GAP"
                    baseline_rationale = f"{ecqm_id} remains OPEN_GAP from Silver patient_episodes baseline."
                else:
                    baseline_status = "MET"
                    baseline_rationale = f"{ecqm_id} satisfied at Silver patient_episodes baseline (not in open_care_gaps)."

            # 2. Apply carryover: already-MET baseline measures stay MET even if unattested
            if ecqm_id in violated_set:
                status: Literal["MET", "OPEN_GAP", "OMITTED", "VIOLATED"] = "VIOLATED"
                rationale = f"{ecqm_id} flagged VIOLATED by deterministic safety/policy rule."
            elif baseline_status == "MET":
                status = "MET"
                rationale = baseline_rationale
                if not is_addressed:
                    unattested_met_ids.append(ecqm_id)
                    rationale = (
                        f"{baseline_rationale} "
                        "(carried over from deterministic baseline MET; unattested in care plan)"
                    )
            elif not is_addressed:
                status = "OMITTED"
                omitted_ids.append(ecqm_id)
                rationale = (
                    f"{ecqm_id} is in the locked patient denominator but was omitted from the care plan."
                )
            else:
                status = "OPEN_GAP"
                rationale = baseline_rationale

            measure_results.append(
                MeasureAuditResult(
                    ecqm_id=ecqm_id,
                    cms_base_id=base_id,
                    status=status,
                    addressed_in_plan=is_addressed,
                    matched_condition_codes=cond_matches,
                    matched_encounter_codes=enc_matches,
                    matched_observation_codes=obs_matches,
                    latest_hba1c_pct=latest_hba1c if base_id == "CMS122" else None,
                    latest_systolic_bp_mmhg=latest_sbp if base_id == "CMS165" else None,
                    latest_diastolic_bp_mmhg=latest_dbp if base_id == "CMS165" else None,
                    latest_depression_screen_code=latest_dep_code if base_id == "CMS2" else None,
                    latest_depression_screen_score=latest_dep_score if base_id == "CMS2" else None,
                    depression_followup_documented=dep_followup_doc if base_id == "CMS2" else None,
                    benchmark=benchmark,
                    rationale=rationale,
                )
            )

        return DeterministicECQMAudit(
            patient_id=patient_id,
            valid_ecqm_ids=locked_valid,
            stripped_hallucinated_ids=stripped,
            omitted_ecqm_ids=omitted_ids,
            unattested_met_ecqm_ids=unattested_met_ids,
            measure_results=measure_results,
        )
