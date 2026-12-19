"""Unit and integration tests for Phase 2 Medallion pipeline (Bronze -> Silver -> DuckDB -> Gold)."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import duckdb
import pytest
from pydantic import ValidationError

from vbc_windtunnel.adapters.synthea_fhir import SyntheaFHIRAdapter
from vbc_windtunnel.cohort_sampler import (
    DEFAULT_COHORT_SPEC_PATH,
    CohortManifestOutput,
    build_sampling_sql,
    load_cohort_spec,
    sample_cohort,
)
from vbc_windtunnel.db import (
    CORE_SILVER_TABLES,
    CORE_SILVER_VIEWS,
    DEFAULT_CANONICAL_DIR,
    WINDTUNNEL_ROOT,
    WindTunnelDB,
    resolve_windtunnel_path,
)
from vbc_windtunnel.schemas import (
    LOCKED_ECQM_ALLOWLIST,
    CanonicalPatientEpisode,
)

RAW_SYNTHEA_DIR = WINDTUNNEL_ROOT / "data" / "raw" / "synthea_fhir_r4"

EXPECTED_ROW_COUNTS = {
    "patients": 112,
    "conditions": 4017,
    "encounters": 7548,
    "observations": 60184,
    "patient_episodes": 112,
}


@pytest.fixture(scope="session")
def silver_canonical_dir() -> Path:
    """Ensure Silver Parquet tables exist (auto-ingesting from Bronze on clean checkouts)."""
    missing = [
        table
        for table in CORE_SILVER_TABLES
        if not (DEFAULT_CANONICAL_DIR / f"{table}.parquet").is_file()
    ]
    if missing:
        SyntheaFHIRAdapter().write_parquet(RAW_SYNTHEA_DIR, DEFAULT_CANONICAL_DIR)
    return DEFAULT_CANONICAL_DIR


def test_silver_parquet_files_and_row_counts(silver_canonical_dir: Path) -> None:
    """Verify all five Silver Parquet tables load cleanly with expected row counts and invariants."""
    conn = duckdb.connect(":memory:")
    try:
        for table, expected_rows in EXPECTED_ROW_COUNTS.items():
            parquet_file = silver_canonical_dir / f"{table}.parquet"
            assert parquet_file.is_file(), f"Missing Silver Parquet file: {parquet_file}"
            actual_rows = conn.execute(
                "SELECT COUNT(*) FROM read_parquet(?)", [str(parquet_file)]
            ).fetchone()[0]
            assert actual_rows == expected_rows, (
                f"{table}.parquet row count mismatch: expected {expected_rows}, got {actual_rows}"
            )

        ep_path = str(silver_canonical_dir / "patient_episodes.parquet")
        distinct_patients = conn.execute(
            "SELECT COUNT(DISTINCT patient_id) FROM read_parquet(?) WHERE patient_id IS NOT NULL",
            [ep_path],
        ).fetchone()[0]
        assert distinct_patients == 112

        ecqm_rows = conn.execute(
            "SELECT UNNEST(valid_ecqm_ids) AS ecqm_id FROM read_parquet(?)", [ep_path]
        ).fetchall()
        observed_ecqms = {str(r[0]) for r in ecqm_rows}
        assert observed_ecqms.issubset(LOCKED_ECQM_ALLOWLIST)
    finally:
        conn.close()


def test_missing_optional_fields_produce_data_quality_flags(tmp_path: Path) -> None:
    """Verify missing optional fields and non-patient bundles do not crash ingestion."""
    raw_dir = tmp_path / "raw"
    out_dir = tmp_path / "canonical"
    raw_dir.mkdir(parents=True)

    (raw_dir / "hospitalInformation_test.json").write_text(
        json.dumps(
            {
                "resourceType": "Bundle",
                "type": "batch",
                "entry": [{"resource": {"resourceType": "Organization", "id": "org-1"}}],
            }
        ),
        encoding="utf-8",
    )

    (raw_dir / "incomplete_patient.json").write_text(
        json.dumps(
            {
                "resourceType": "Bundle",
                "type": "transaction",
                "entry": [
                    {
                        "resource": {
                            "resourceType": "Patient",
                            "id": "pat-incomplete-01",
                            "name": [{"family": "Doe"}],
                        }
                    },
                    {
                        "resource": {
                            "resourceType": "Encounter",
                            "id": "enc-01",
                            "status": "finished",
                            "class": {"code": "AMB"},
                            "subject": {"reference": "urn:uuid:pat-incomplete-01"},
                        }
                    },
                    {
                        "resource": {
                            "resourceType": "Observation",
                            "id": "obs-missing-val",
                            "status": "final",
                            "code": {
                                "coding": [{"system": "http://loinc.org", "code": "29463-7"}]
                            },
                            "subject": {"reference": "urn:uuid:pat-incomplete-01"},
                        }
                    },
                ],
            }
        ),
        encoding="utf-8",
    )

    report = SyntheaFHIRAdapter().write_parquet(raw_dir, out_dir)
    assert report.raw_files_scanned == 2
    assert report.skipped_non_patient_files == ["hospitalInformation_test.json"]
    assert report.patient_count == 1
    assert "MISSING_BIRTH_DATE" in report.quality_flag_counts
    assert "MISSING_GENDER" in report.quality_flag_counts
    assert "MISSING_REASON_CODE" in report.quality_flag_counts
    assert "MISSING_OBSERVATION_VALUE" in report.quality_flag_counts


def test_locked_ecqm_allowlist_rejects_hallucinated_measure() -> None:
    """Verify Pydantic v2 schema rejects any eCQM ID outside the 7 locked CMS measures."""
    with pytest.raises(ValidationError):
        CanonicalPatientEpisode(
            episode_id="ep_1",
            patient_id="pat_1",
            reference_date="2026-12-01",
            valid_ecqm_ids=["CMS165v11", "CMS999v99"],
            source_system="synthea_fhir_r4",
            source_file="test.json",
            source_bundle_hash="a" * 64,
        )


def test_windtunnel_db_registers_silver_views(
    silver_canonical_dir: Path, tmp_path: Path
) -> None:
    """Verify WindTunnelDB registers ``silver_*`` views, supports joins, and persists to disk."""
    db_file = tmp_path / "windtunnel.duckdb"
    with WindTunnelDB(db_path=db_file, canonical_dir=silver_canonical_dir) as db:
        assert db_file.is_file()
        views = db.list_views()
        assert set(CORE_SILVER_VIEWS).issubset(set(views))

        summary = db.inspect_views()
        for table_name, expected_rows in EXPECTED_ROW_COUNTS.items():
            view_name = f"silver_{table_name}"
            assert summary[view_name]["row_count"] == expected_rows
            assert len(summary[view_name]["columns"]) > 0

        joined_count = db.execute(
            """
            SELECT COUNT(*)
            FROM silver_patient_episodes AS ep
            INNER JOIN silver_patients AS p ON ep.patient_id = p.patient_id
            """
        ).fetchone()[0]
        assert joined_count == 112

    # Re-open persisted catalog in read_only mode to confirm silver_* views persisted
    with WindTunnelDB(
        db_path=db_file,
        canonical_dir=silver_canonical_dir,
        read_only=True,
        auto_register=False,
    ) as ro_db:
        assert set(CORE_SILVER_VIEWS).issubset(set(ro_db.list_views()))
        assert ro_db.execute("SELECT COUNT(*) FROM silver_encounters").fetchone()[0] == 7548


def test_deterministic_repeatability_seed_42(
    silver_canonical_dir: Path, tmp_path: Path
) -> None:
    """Running the sampler twice with seed=42 yields identical patient order and Parquet SHA-256."""
    _, spec = load_cohort_spec(DEFAULT_COHORT_SPEC_PATH)
    sql, hash_expr = build_sampling_sql(
        spec,
        effective_seed=spec.seed,
        effective_salt=spec.hash_salt,
    )
    assert "RANDOM(" not in sql.upper()
    assert "CAST(42 AS VARCHAR)" in hash_expr
    assert spec.hash_salt in hash_expr

    run_a = sample_cohort(
        spec_path=DEFAULT_COHORT_SPEC_PATH,
        output_dir=tmp_path / "run_a",
        db_path=tmp_path / "cat_a.duckdb",
        canonical_dir=silver_canonical_dir,
    )
    run_b = sample_cohort(
        spec_path=DEFAULT_COHORT_SPEC_PATH,
        output_dir=tmp_path / "run_b",
        db_path=tmp_path / "cat_b.duckdb",
        canonical_dir=silver_canonical_dir,
    )

    assert run_a.manifest.selected_patient_ids == run_b.manifest.selected_patient_ids
    assert run_a.manifest.cohort_parquet_sha256 == run_b.manifest.cohort_parquet_sha256
    assert run_a.cohort_parquet_path.read_bytes() == run_b.cohort_parquet_path.read_bytes()
    assert run_a.manifest_path.read_bytes() == run_b.manifest_path.read_bytes()

    # Verify Parquet rows match Python MD5(patient_id:seed:salt) ordering within each stratum
    conn = duckdb.connect(":memory:")
    try:
        rows = conn.execute(
            """
            SELECT complexity_tier, stratum_rank, patient_id, deterministic_hash,
                   is_deceased, age_years, ambulatory_encounter_count
            FROM read_parquet(?)
            """,
            [str(run_a.cohort_parquet_path)],
        ).fetchall()
        assert len(rows) == 10
        assert len({r[2] for r in rows}) == 10

        by_tier_hashes: dict[str, list[str]] = {"low": [], "moderate": [], "high": []}
        for tier, rank, patient_id, det_hash, is_deceased, age_years, amb_count in rows:
            expected_md5 = hashlib.md5(
                f"{patient_id}:{spec.seed}:{spec.hash_salt}".encode("utf-8")
            ).hexdigest()
            assert det_hash == expected_md5
            assert is_deceased is False
            assert age_years >= 18
            assert amb_count >= 1
            assert rank >= 1
            by_tier_hashes[tier].append(det_hash)

        for tier, hashes in by_tier_hashes.items():
            assert hashes == sorted(hashes), f"Stratum {tier} not sorted by ascending MD5"
    finally:
        conn.close()


def test_seed_sensitivity_alters_hash_ordering(
    silver_canonical_dir: Path, tmp_path: Path
) -> None:
    """Changing the seed alters deterministic MD5 ordering within eligible strata."""
    run_seed_42 = sample_cohort(
        spec_path=DEFAULT_COHORT_SPEC_PATH,
        output_dir=tmp_path / "seed_42",
        db_path=tmp_path / "cat_42.duckdb",
        canonical_dir=silver_canonical_dir,
        seed_override=42,
    )
    run_seed_99 = sample_cohort(
        spec_path=DEFAULT_COHORT_SPEC_PATH,
        output_dir=tmp_path / "seed_99",
        db_path=tmp_path / "cat_99.duckdb",
        canonical_dir=silver_canonical_dir,
        seed_override=99,
    )

    assert run_seed_42.manifest.selected_n == 10
    assert run_seed_99.manifest.selected_n == 10
    assert run_seed_42.manifest.selected_patient_ids != run_seed_99.manifest.selected_patient_ids
    assert (
        run_seed_42.manifest.cohort_parquet_sha256 != run_seed_99.manifest.cohort_parquet_sha256
    )


def test_manifest_completeness_and_path_resolution(
    silver_canonical_dir: Path, tmp_path: Path
) -> None:
    """Verify manifest accounting sums cleanly, all SHA-256 hashes are populated, and paths resolve."""
    resolved_spec = resolve_windtunnel_path("windtunnel/config/cohort_spec.yaml")
    assert resolved_spec.is_file()

    result = sample_cohort(
        spec_path="windtunnel/config/cohort_spec.yaml",
        output_dir=tmp_path / "manifest_check",
        db_path=tmp_path / "manifest_check.duckdb",
        canonical_dir=silver_canonical_dir,
    )
    manifest = CohortManifestOutput.model_validate_json(
        result.manifest_path.read_text(encoding="utf-8")
    )

    assert manifest.cohort_id == "pilot_v1_n10"
    assert manifest.seed == 42
    assert manifest.hash_salt == "vbc_windtunnel_pilot_v1"

    # Accounting invariants
    assert manifest.eligible_patients + manifest.excluded_patients == manifest.total_patients
    assert manifest.total_patients == 112
    assert manifest.eligible_patients == 83
    assert manifest.excluded_patients == 29
    assert manifest.target_n == 10
    assert manifest.selected_n == 10
    assert manifest.has_shortfall is False
    assert sum(s.eligible_pool_n for s in manifest.strata) == manifest.eligible_patients
    assert sum(s.selected_n for s in manifest.strata) == manifest.selected_n
    assert len(manifest.selected_patient_ids) == manifest.selected_n

    # Funnel consistency
    total_funnel_excluded = sum(step.excluded_n for step in manifest.eligibility_funnel)
    assert total_funnel_excluded == manifest.excluded_patients
    assert manifest.eligibility_funnel[-1].remaining_n == manifest.eligible_patients

    # Non-empty SHA-256 digests for spec, all 5 core Silver Parquets (plus optional extensions like medications.parquet), and output Gold Parquet
    assert len(manifest.cohort_spec_sha256) == 64
    assert len(manifest.cohort_parquet_sha256) == 64
    assert {f"{t}.parquet" for t in CORE_SILVER_TABLES}.issubset(
        set(manifest.silver_input_hashes.keys())
    )
    for filename, digest in manifest.silver_input_hashes.items():
        assert len(digest) == 64 and digest.strip(), f"Invalid SHA-256 for {filename}"
