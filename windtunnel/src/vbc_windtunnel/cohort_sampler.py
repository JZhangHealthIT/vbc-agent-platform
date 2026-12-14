"""Deterministic criteria-based stratified cohort sampler backed by DuckDB.

Selects frozen Gold cohorts from ``silver_*`` Parquet views registered in
``windtunnel/data/windtunnel.duckdb`` using seeded cryptographic MD5 hash ordering:

    ORDER BY md5(patient_id || ':' || CAST(seed AS VARCHAR) || ':' || hash_salt) ASC,
             patient_id ASC

DuckDB ``RANDOM()`` is strictly forbidden so cohort selection is byte-for-byte
reproducible across threads, DuckDB versions, and platforms.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
from pathlib import Path
from typing import Literal

import duckdb
from pydantic import BaseModel, ConfigDict, Field
import yaml

from vbc_windtunnel.adapters.base import compute_file_sha256
from vbc_windtunnel.db import (
    DEFAULT_CANONICAL_DIR,
    DEFAULT_DB_PATH,
    WINDTUNNEL_ROOT,
    WindTunnelDB,
    resolve_windtunnel_path,
    sql_quote,
    validate_identifier,
)

DEFAULT_COHORT_SPEC_PATH = WINDTUNNEL_ROOT / "config" / "cohort_spec.yaml"
DEFAULT_COHORTS_ROOT = WINDTUNNEL_ROOT / "data" / "cohorts"

TierName = Literal["low", "moderate", "high"]


class EligibilityCriterionConfig(BaseModel):
    """Named SQL eligibility predicate evaluated sequentially."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str = Field(..., min_length=1)
    description: str = Field(..., min_length=1)
    sql_predicate: str = Field(..., min_length=1)


class StratumConfig(BaseModel):
    """Declarative clinical complexity tier threshold and target sample quota."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    tier: TierName
    description: str = Field(default="")
    sql_condition: str = Field(..., min_length=1)
    target_n: int = Field(..., ge=0)


class CohortSpecConfig(BaseModel):
    """Declarative cohort specification loaded from ``windtunnel/config/cohort_spec.yaml``."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    cohort_id: str = Field(..., min_length=1)
    description: str = Field(default="")
    seed: int
    hash_salt: str = Field(..., min_length=1)
    source_view: str = Field(default="silver_patient_episodes", min_length=1)
    eligibility_criteria: list[EligibilityCriterionConfig] = Field(default_factory=list)
    strata: list[StratumConfig] = Field(..., min_length=1)


class EligibilityFunnelStep(BaseModel):
    """Stepwise inclusion/exclusion audit record for a single criterion."""

    model_config = ConfigDict(extra="forbid")

    step_order: int = Field(..., ge=1)
    criterion_name: str
    description: str
    sql_predicate: str
    input_n: int = Field(..., ge=0)
    excluded_n: int = Field(..., ge=0)
    remaining_n: int = Field(..., ge=0)


class StratumManifestEntry(BaseModel):
    """Per-stratum pool size, target quota, selected count, and selected patient IDs."""

    model_config = ConfigDict(extra="forbid")

    stratum_order: int = Field(..., ge=1)
    tier: str
    description: str
    sql_condition: str
    eligible_pool_n: int = Field(..., ge=0)
    target_n: int = Field(..., ge=0)
    selected_n: int = Field(..., ge=0)
    shortfall: bool
    selected_patient_ids: list[str] = Field(default_factory=list)


class CohortManifestOutput(BaseModel):
    """Complete provenance and audit manifest exported to ``cohort_manifest.json``."""

    model_config = ConfigDict(extra="forbid")

    cohort_id: str
    description: str
    seed: int
    hash_salt: str
    hash_expression: str
    duckdb_version: str
    cohort_spec_sha256: str = Field(..., min_length=64, max_length=64)
    silver_input_hashes: dict[str, str]
    cohort_parquet_sha256: str = Field(..., min_length=64, max_length=64)
    total_patients: int = Field(..., ge=0)
    eligible_patients: int = Field(..., ge=0)
    excluded_patients: int = Field(..., ge=0)
    target_n: int = Field(..., ge=0)
    selected_n: int = Field(..., ge=0)
    has_shortfall: bool
    eligibility_funnel: list[EligibilityFunnelStep]
    strata: list[StratumManifestEntry]
    selected_patient_ids: list[str] = Field(default_factory=list)


@dataclass(frozen=True)
class CohortBuildResult:
    """Paths and validated manifest returned after building a Gold cohort."""

    cohort_dir: Path
    cohort_parquet_path: Path
    manifest_path: Path
    manifest: CohortManifestOutput


def load_cohort_spec(
    spec_path: Path | str = DEFAULT_COHORT_SPEC_PATH,
) -> tuple[Path, CohortSpecConfig]:
    """Resolve, load, and validate declarative cohort specification YAML."""
    resolved = resolve_windtunnel_path(spec_path)
    if not resolved.is_file():
        raise FileNotFoundError(f"Cohort spec YAML not found: {resolved}")
    with resolved.open("r", encoding="utf-8") as handle:
        raw = yaml.safe_load(handle) or {}
    return resolved, CohortSpecConfig.model_validate(raw)


def compute_silver_hashes(
    canonical_dir: Path | str = DEFAULT_CANONICAL_DIR,
) -> dict[str, str]:
    """Compute SHA-256 digests for all Silver Parquet files in deterministic key order."""
    resolved_dir = resolve_windtunnel_path(canonical_dir)
    parquet_files = sorted(p for p in resolved_dir.glob("*.parquet") if p.is_file())
    if not parquet_files:
        raise FileNotFoundError(f"No Silver Parquet files found in: {resolved_dir}")
    return {p.name: compute_file_sha256(p) for p in parquet_files}


def _build_tier_case_sql(strata: list[StratumConfig], alias: str = "ep") -> str:
    """Construct a SQL CASE expression assigning each patient to a complexity tier."""
    # Scope unqualified column names cleanly within the eligible_episodes CTE
    del alias
    when_clauses = "\n                ".join(
        f"WHEN ({stratum.sql_condition}) THEN {sql_quote(stratum.tier)}"
        for stratum in strata
    )
    return f"CASE\n                {when_clauses}\n                ELSE 'unclassified'\n            END"


def build_sampling_sql(
    spec: CohortSpecConfig,
    effective_seed: int,
    effective_salt: str,
) -> tuple[str, str]:
    """Construct deterministic MD5-ordered stratified sampling SQL and hash expression."""
    source_view = validate_identifier(spec.source_view)
    quoted_salt = sql_quote(effective_salt)
    hash_expr_sql = (
        f"md5(e.patient_id || ':' || CAST({int(effective_seed)} AS VARCHAR) || ':' || {quoted_salt})"
    )
    hash_expr_label = (
        f"md5(patient_id || ':' || CAST({int(effective_seed)} AS VARCHAR) || ':' || {quoted_salt})"
    )

    where_clauses = [f"({crit.sql_predicate})" for crit in spec.eligibility_criteria]
    where_sql = "WHERE " + " AND ".join(where_clauses) if where_clauses else ""

    tier_case_sql = _build_tier_case_sql(spec.strata)

    values_rows = ",\n            ".join(
        f"({idx}, {sql_quote(s.tier)}, {int(s.target_n)})"
        for idx, s in enumerate(spec.strata, start=1)
    )
    quoted_cohort_id = sql_quote(spec.cohort_id)

    sql = f"""
        WITH quota_map(stratum_order, tier, target_n) AS (
            VALUES
            {values_rows}
        ),
        eligible_episodes AS (
            SELECT
                *,
                {tier_case_sql} AS assigned_complexity_tier
            FROM {source_view}
            {where_sql}
        ),
        enriched AS (
            SELECT
                ep.episode_id,
                ep.patient_id,
                p.mrn,
                p.given_name,
                p.family_name,
                p.birth_date,
                ep.reference_date,
                ep.age_years,
                ep.administrative_gender,
                ep.birth_sex,
                p.race_display,
                p.ethnicity_display,
                ep.state,
                ep.is_deceased,
                ep.index_encounter_id,
                ep.index_encounter_datetime,
                ep.total_encounter_count,
                ep.ambulatory_encounter_count,
                ep.ed_or_inpatient_count,
                ep.active_condition_count,
                ep.chronic_condition_count,
                ep.active_chronic_domains,
                ep.active_condition_codes,
                ep.active_condition_displays,
                ep.latest_systolic_bp_mmhg,
                ep.latest_diastolic_bp_mmhg,
                ep.latest_hba1c_pct,
                ep.latest_bmi,
                ep.latest_egfr,
                ep.latest_phq2_score,
                ep.assigned_complexity_tier AS complexity_tier,
                ep.valid_ecqm_ids,
                ep.open_care_gaps,
                ep.mandatory_safety_orders,
                ep.unmeasured_clinical_needs,
                ep.source_system,
                ep.source_file,
                ep.source_bundle_hash,
                ep.data_quality_flags
            FROM eligible_episodes AS ep
            LEFT JOIN silver_patients AS p
                ON ep.patient_id = p.patient_id
        ),
        ranked AS (
            SELECT
                {quoted_cohort_id} AS cohort_id,
                CAST({int(effective_seed)} AS INTEGER) AS seed,
                {quoted_salt} AS hash_salt,
                q.stratum_order,
                CAST(
                    ROW_NUMBER() OVER (
                        PARTITION BY e.complexity_tier
                        ORDER BY {hash_expr_sql} ASC, e.patient_id ASC
                    ) AS INTEGER
                ) AS stratum_rank,
                {hash_expr_sql} AS deterministic_hash,
                q.target_n,
                e.*
            FROM enriched AS e
            INNER JOIN quota_map AS q
                ON e.complexity_tier = q.tier
        )
        SELECT
            cohort_id,
            seed,
            hash_salt,
            complexity_tier,
            stratum_rank,
            deterministic_hash,
            episode_id,
            patient_id,
            mrn,
            given_name,
            family_name,
            birth_date,
            reference_date,
            age_years,
            administrative_gender,
            birth_sex,
            race_display,
            ethnicity_display,
            state,
            is_deceased,
            index_encounter_id,
            index_encounter_datetime,
            total_encounter_count,
            ambulatory_encounter_count,
            ed_or_inpatient_count,
            active_condition_count,
            chronic_condition_count,
            active_chronic_domains,
            active_condition_codes,
            active_condition_displays,
            latest_systolic_bp_mmhg,
            latest_diastolic_bp_mmhg,
            latest_hba1c_pct,
            latest_bmi,
            latest_egfr,
            latest_phq2_score,
            valid_ecqm_ids,
            open_care_gaps,
            mandatory_safety_orders,
            unmeasured_clinical_needs,
            source_system,
            source_file,
            source_bundle_hash,
            data_quality_flags
        FROM ranked
        WHERE stratum_rank <= target_n
        ORDER BY stratum_order ASC, stratum_rank ASC, patient_id ASC
    """
    return sql, hash_expr_label


def sample_cohort(
    spec_path: Path | str = DEFAULT_COHORT_SPEC_PATH,
    output_dir: Path | str | None = None,
    db_path: Path | str = DEFAULT_DB_PATH,
    canonical_dir: Path | str = DEFAULT_CANONICAL_DIR,
    seed_override: int | None = None,
    salt_override: str | None = None,
) -> CohortBuildResult:
    """Execute deterministic stratified cohort sampling and write Gold Parquet + manifest."""
    resolved_spec_path, spec = load_cohort_spec(spec_path)
    effective_seed = int(seed_override) if seed_override is not None else int(spec.seed)
    effective_salt = str(salt_override) if salt_override is not None else str(spec.hash_salt)

    cohort_dir = (
        Path(output_dir)
        if output_dir is not None
        else (DEFAULT_COHORTS_ROOT / spec.cohort_id)
    )
    cohort_dir.mkdir(parents=True, exist_ok=True)
    cohort_parquet_path = cohort_dir / "cohort.parquet"
    manifest_path = cohort_dir / "cohort_manifest.json"

    cohort_spec_sha256 = compute_file_sha256(resolved_spec_path)
    silver_input_hashes = compute_silver_hashes(canonical_dir)
    source_view = validate_identifier(spec.source_view)
    tier_case_sql = _build_tier_case_sql(spec.strata)

    with WindTunnelDB(db_path=db_path, canonical_dir=canonical_dir, read_only=False) as db:
        total_row = db.execute(f"SELECT COUNT(*) FROM {source_view}").fetchone()
        total_patients = int(total_row[0]) if total_row else 0

        # Stepwise eligibility funnel
        cumulative_predicates: list[str] = []
        funnel_steps: list[EligibilityFunnelStep] = []
        current_count = total_patients

        for step_idx, criterion in enumerate(spec.eligibility_criteria, start=1):
            cumulative_predicates.append(f"({criterion.sql_predicate})")
            where_sql = " AND ".join(cumulative_predicates)
            rem_row = db.execute(
                f"SELECT COUNT(*) FROM {source_view} WHERE {where_sql}"
            ).fetchone()
            remaining = int(rem_row[0]) if rem_row else 0
            excluded = current_count - remaining
            funnel_steps.append(
                EligibilityFunnelStep(
                    step_order=step_idx,
                    criterion_name=criterion.name,
                    description=criterion.description,
                    sql_predicate=criterion.sql_predicate,
                    input_n=current_count,
                    excluded_n=excluded,
                    remaining_n=remaining,
                )
            )
            current_count = remaining

        eligible_patients = current_count
        excluded_patients = total_patients - eligible_patients

        # Eligible pool counts per complexity tier
        eligible_where_sql = (
            "WHERE " + " AND ".join(cumulative_predicates) if cumulative_predicates else ""
        )
        pool_rows = db.execute(
            f"""
            SELECT {tier_case_sql} AS tier, COUNT(*) AS n
            FROM {source_view}
            {eligible_where_sql}
            GROUP BY 1
            """
        ).fetchall()
        eligible_pool_by_tier = {str(row[0]): int(row[1]) for row in pool_rows}

        # Deterministic MD5 stratified sampling -> Gold cohort.parquet
        sampling_sql, hash_expr_label = build_sampling_sql(
            spec=spec,
            effective_seed=effective_seed,
            effective_salt=effective_salt,
        )
        quoted_out_parquet = sql_quote(str(cohort_parquet_path))
        db.execute(
            f"COPY ({sampling_sql}) TO {quoted_out_parquet} (FORMAT PARQUET, COMPRESSION ZSTD)"
        )

        # Read back ordered selected patients directly from frozen Gold cohort.parquet
        selected_rows = db.execute(
            f"""
            SELECT complexity_tier, patient_id
            FROM read_parquet({quoted_out_parquet})
            """
        ).fetchall()

    selected_by_tier: dict[str, list[str]] = {s.tier: [] for s in spec.strata}
    all_selected_ids: list[str] = []
    for tier_name, pat_id in selected_rows:
        tier_str = str(tier_name)
        pat_str = str(pat_id)
        selected_by_tier.setdefault(tier_str, []).append(pat_str)
        all_selected_ids.append(pat_str)

    strata_entries: list[StratumManifestEntry] = []
    for idx, stratum in enumerate(spec.strata, start=1):
        pool_n = eligible_pool_by_tier.get(stratum.tier, 0)
        sel_ids = selected_by_tier.get(stratum.tier, [])
        sel_n = len(sel_ids)
        strata_entries.append(
            StratumManifestEntry(
                stratum_order=idx,
                tier=stratum.tier,
                description=stratum.description,
                sql_condition=stratum.sql_condition,
                eligible_pool_n=pool_n,
                target_n=stratum.target_n,
                selected_n=sel_n,
                shortfall=pool_n < stratum.target_n,
                selected_patient_ids=sel_ids,
            )
        )

    cohort_parquet_sha256 = compute_file_sha256(cohort_parquet_path)
    total_target_n = sum(s.target_n for s in spec.strata)
    total_selected_n = sum(s.selected_n for s in strata_entries)
    has_shortfall = any(s.shortfall for s in strata_entries)

    manifest = CohortManifestOutput(
        cohort_id=spec.cohort_id,
        description=spec.description,
        seed=effective_seed,
        hash_salt=effective_salt,
        hash_expression=hash_expr_label,
        duckdb_version=str(duckdb.__version__),
        cohort_spec_sha256=cohort_spec_sha256,
        silver_input_hashes=silver_input_hashes,
        cohort_parquet_sha256=cohort_parquet_sha256,
        total_patients=total_patients,
        eligible_patients=eligible_patients,
        excluded_patients=excluded_patients,
        target_n=total_target_n,
        selected_n=total_selected_n,
        has_shortfall=has_shortfall,
        eligibility_funnel=funnel_steps,
        strata=strata_entries,
        selected_patient_ids=all_selected_ids,
    )

    manifest_text = json.dumps(manifest.model_dump(mode="json"), indent=2) + "\n"
    manifest_path.write_text(manifest_text, encoding="utf-8")

    return CohortBuildResult(
        cohort_dir=cohort_dir,
        cohort_parquet_path=cohort_parquet_path,
        manifest_path=manifest_path,
        manifest=manifest,
    )


def _main() -> None:
    parser = argparse.ArgumentParser(
        description="Build deterministic MD5-seeded Gold cohort from Silver Parquet views."
    )
    parser.add_argument(
        "--spec",
        type=Path,
        default=DEFAULT_COHORT_SPEC_PATH,
        help="Path to cohort_spec.yaml (works from repo root or inside Docker /app)",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=None,
        help="Optional override output directory for cohort.parquet and cohort_manifest.json",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=None,
        help="Optional integer seed override",
    )
    parser.add_argument(
        "--salt",
        type=str,
        default=None,
        help="Optional hash salt override",
    )
    args = parser.parse_args()

    result = sample_cohort(
        spec_path=args.spec,
        output_dir=args.out,
        seed_override=args.seed,
        salt_override=args.salt,
    )
    print(json.dumps(result.manifest.model_dump(mode="json"), indent=2))


if __name__ == "__main__":
    _main()
