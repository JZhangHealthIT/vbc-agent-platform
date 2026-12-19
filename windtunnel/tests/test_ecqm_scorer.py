"""Deterministic tests for DeterministicECQMEvaluator and CMSSupervisorNode."""

from __future__ import annotations

from pathlib import Path

import duckdb
import pytest

from vbc_windtunnel.agents.cms_supervisor import CMSSupervisorNode
from vbc_windtunnel.ledger.ecqm_scorer import (
    DeterministicECQMAudit,
    DeterministicECQMEvaluator,
    ECQMReferencePaths,
)


def _write_parquet_from_rows(path: Path, columns_sql: str, values_sql: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(":memory:")
    try:
        con.execute(f"CREATE TABLE t ({columns_sql})")
        if values_sql.strip():
            con.execute(f"INSERT INTO t VALUES {values_sql}")
        con.execute(f"COPY t TO '{path.as_posix()}' (FORMAT PARQUET)")
    finally:
        con.close()


@pytest.fixture()
def synthetic_ecqm_paths(tmp_path: Path) -> ECQMReferencePaths:
    """Create isolated Parquet fixtures testing 2028-9 Race exclusion, 85354-9 BP projection, and QPP benchmarks."""
    cond_path = tmp_path / "conditions.parquet"
    enc_path = tmp_path / "encounters.parquet"
    obs_path = tmp_path / "observations.parquet"
    ep_path = tmp_path / "patient_episodes.parquet"
    vsac_path = tmp_path / "gold_ecqm_cms122_cms165_valuesets.parquet"
    qpp_path = tmp_path / "cms_qpp_benchmarks.parquet"

    _write_parquet_from_rows(
        cond_path,
        "patient_id VARCHAR, code_system VARCHAR, code VARCHAR, display VARCHAR, onset_datetime VARCHAR",
        """
        ('pat-1', 'http://snomed.info/sct', '44054006', 'Diabetes mellitus type 2', '2024-01-10T00:00:00Z'),
        ('pat-1', 'http://snomed.info/sct', '59621000', 'Essential hypertension', '2024-01-10T00:00:00Z'),
        ('pat-1', 'http://snomed.info/sct', '248153007', 'Male (finding)', '2024-01-10T00:00:00Z')
        """,
    )

    _write_parquet_from_rows(
        enc_path,
        "patient_id VARCHAR, type_system VARCHAR, type_code VARCHAR, start_datetime VARCHAR",
        """
        ('pat-1', 'http://snomed.info/sct', '185349003', '2026-05-01T10:00:00Z')
        """,
    )

    # Includes LOINC 2028-9 (CO2 collision with CDCREC Race 2028-9) and 85354-9 BP panel row
    _write_parquet_from_rows(
        obs_path,
        (
            "patient_id VARCHAR, code_system VARCHAR, code VARCHAR, value_numeric DOUBLE, "
            "systolic_bp_mmhg DOUBLE, diastolic_bp_mmhg DOUBLE, effective_datetime VARCHAR"
        ),
        """
        ('pat-1', 'http://loinc.org', '2028-9', 24.0, NULL, NULL, '2026-05-01T10:00:00Z'),
        ('pat-1', 'http://loinc.org', '4548-4', 9.4, NULL, NULL, '2026-05-01T10:00:00Z'),
        ('pat-1', 'http://loinc.org', '85354-9', NULL, 132.0, 82.0, '2026-05-01T10:00:00Z')
        """,
    )

    _write_parquet_from_rows(
        ep_path,
        "patient_id VARCHAR, valid_ecqm_ids VARCHAR[]",
        """
        ('pat-1', ['CMS122v11', 'CMS165v11'])
        """,
    )

    _write_parquet_from_rows(
        vsac_path,
        (
            "cms_id VARCHAR, record_type VARCHAR, value_set_name VARCHAR, "
            "code VARCHAR, code_system VARCHAR, code_description VARCHAR"
        ),
        """
        ('CMS122', 'VALUE_SET', 'Race', '2028-9', 'CDCREC', 'Asian'),
        ('CMS165', 'VALUE_SET', 'Race', '2028-9', 'CDCREC', 'Asian'),
        ('CMS122', 'VALUE_SET', 'Ethnicity', '2135-2', 'CDCREC', 'Hispanic or Latino'),
        ('CMS122', 'VALUE_SET', 'Payer Type', '1', 'SOP', 'MEDICARE'),
        ('CMS122', 'VALUE_SET', 'ONC Administrative Sex', '248153007', 'SNOMEDCT', 'Male'),
        ('CMS165', 'VALUE_SET', 'Federal Administrative Sex', '248153007', 'SNOMEDCT', 'Male'),
        ('CMS122', 'VALUE_SET', 'Diabetes', '44054006', 'SNOMEDCT', 'Diabetes mellitus type 2'),
        ('CMS165', 'VALUE_SET', 'Essential Hypertension', '59621000', 'SNOMEDCT', 'Essential hypertension'),
        ('CMS122', 'VALUE_SET', 'Office Visit', '185349003', 'SNOMEDCT', 'Encounter for check up'),
        ('CMS122', 'VALUE_SET', 'HbA1c Laboratory Test', '4548-4', 'LOINC', 'Hemoglobin A1c'),
        ('CMS165', 'DIRECT_REFERENCE_CODE', 'DIRECT_REFERENCE_CODE', '8480-6', 'LOINC', 'Systolic blood pressure'),
        ('CMS165', 'DIRECT_REFERENCE_CODE', 'DIRECT_REFERENCE_CODE', '8462-4', 'LOINC', 'Diastolic blood pressure')
        """,
    )

    _write_parquet_from_rows(
        qpp_path,
        (
            '"Measure Title" VARCHAR, "Measure ID" VARCHAR, "CMS eCQM ID" VARCHAR, '
            '"Collection Type" VARCHAR, "Measure Type" VARCHAR, "Inverse" VARCHAR, '
            '"Average Performance Rate" VARCHAR, "Benchmark Type" VARCHAR, '
            '"Decile 5" VARCHAR, "Decile 10" VARCHAR, "Topped Out" VARCHAR, "Seven Point Cap" VARCHAR'
        ),
        """
        ('Diabetes: Glycemic Status Assessment Greater Than 9%', '001', 'CMS122v14', 'eCQM',
         'Intermediate Outcome', 'Yes', '40.91', 'Historical', '36.72 - 29.54', '<= 12.50', 'No', 'No'),
        ('Controlling High Blood Pressure', '236', 'CMS165v14', 'eCQM',
         'Intermediate Outcome', 'No', '66.06', 'Historical', '65.61 - 68.97', '>= 84.04', 'No', 'No')
        """,
    )

    return ECQMReferencePaths(
        conditions_parquet=cond_path,
        encounters_parquet=enc_path,
        observations_parquet=obs_path,
        patient_episodes_parquet=ep_path,
        vsac_valuesets_parquet=vsac_path,
        qpp_benchmarks_parquet=qpp_path,
    )


def test_excludes_2028_9_race_cdcrec_and_demographic_value_sets(
    synthetic_ecqm_paths: ECQMReferencePaths,
) -> None:
    """(a) Verify LOINC 2028-9 never matches CDCREC Race 2028-9 and demographic value sets are excluded."""
    evaluator = DeterministicECQMEvaluator(paths=synthetic_ecqm_paths)
    audit = evaluator.evaluate("pat-1")

    all_matches = [
        m
        for res in audit.measure_results
        for m in (
            res.matched_condition_codes
            + res.matched_encounter_codes
            + res.matched_observation_codes
        )
    ]

    # No 2028-9, no CDCREC, and no demographic value sets (Race / ONC or Federal Administrative Sex)
    assert all(m.code != "2028-9" for m in all_matches)
    assert all(m.code_system != "CDCREC" for m in all_matches)
    assert all(
        m.value_set_name.lower()
        not in {"race", "ethnicity", "payer type", "onc administrative sex", "federal administrative sex"}
        for m in all_matches
    )

    # Confirm real clinical SNOMEDCT/LOINC matches are preserved
    by_id = {res.ecqm_id: res for res in audit.measure_results}
    assert any(m.code == "44054006" for m in by_id["CMS122v11"].matched_condition_codes)
    assert any(m.code == "185349003" for m in by_id["CMS122v11"].matched_encounter_codes)
    assert any(m.code == "4548-4" for m in by_id["CMS122v11"].matched_observation_codes)
    assert any(m.code == "59621000" for m in by_id["CMS165v11"].matched_condition_codes)


def test_projects_85354_9_bp_components_to_cms165_drc_codes(
    synthetic_ecqm_paths: ECQMReferencePaths,
) -> None:
    """(b) Verify systolic_bp_mmhg -> 8480-6 and diastolic_bp_mmhg -> 8462-4 match CMS165 DRCs."""
    evaluator = DeterministicECQMEvaluator(paths=synthetic_ecqm_paths)
    audit = evaluator.evaluate("pat-1")

    by_id = {res.ecqm_id: res for res in audit.measure_results}
    cms165 = by_id["CMS165v11"]
    cms122 = by_id["CMS122v11"]

    projected_codes = {
        (m.code, m.code_system, m.source_table, m.projected_from_panel, m.value_numeric)
        for m in cms165.matched_observation_codes
    }
    assert ("8480-6", "LOINC", "observations_bp_component", "85354-9", 132.0) in projected_codes
    assert ("8462-4", "LOINC", "observations_bp_component", "85354-9", 82.0) in projected_codes

    # Verify deterministic clinical statuses and attached QPP benchmarks
    assert cms165.status == "MET"
    assert cms165.latest_systolic_bp_mmhg == 132.0
    assert cms165.latest_diastolic_bp_mmhg == 82.0
    assert cms165.benchmark is not None
    assert cms165.benchmark.cms_ecqm_id == "CMS165v14"

    assert cms122.status == "OPEN_GAP"
    assert cms122.latest_hba1c_pct == 9.4
    assert cms122.benchmark is not None
    assert cms122.benchmark.cms_ecqm_id == "CMS122v14"
    assert cms122.benchmark.inverse is True


def test_strips_hallucinated_ecqm_ids_marks_omitted_and_keeps_supervisor_deterministic(
    synthetic_ecqm_paths: ECQMReferencePaths,
) -> None:
    """(c) Verify hallucinated IDs are stripped, baseline MET carries over, open gaps mark OMITTED, and LLM narrative is advisory only."""
    evaluator = DeterministicECQMEvaluator(paths=synthetic_ecqm_paths)
    call_order: list[str] = []

    def _advisory_formatter(audit_copy: DeterministicECQMAudit) -> str:
        call_order.append("narrative_after_deterministic")
        # Confirm deterministic scoring already completed before narrative runs:
        # pat-1 has CMS122v11=OPEN_GAP (HbA1c 9.4%) and CMS165v11=MET (BP 132/82)
        assert audit_copy.stripped_hallucinated_ids == ["CMS999v99", "CMS130v11"]
        assert audit_copy.unattested_met_ecqm_ids == ["CMS165v11"]
        assert audit_copy.omitted_ecqm_ids == ["CMS122v11"]
        # Attempt to tamper with the copy — must NOT affect the returned audit
        audit_copy.stripped_hallucinated_ids.clear()
        audit_copy.measure_results[0].status = "MET"
        return "Advisory summary: CMS122 omitted open gap; CMS165 carried over as MET."

    supervisor = CMSSupervisorNode(evaluator=evaluator, narrative_formatter=_advisory_formatter)
    # Omit BOTH measures: baseline OPEN_GAP (CMS122v11) becomes OMITTED,
    # while baseline MET (CMS165v11) carries over as MET in unattested_met_ecqm_ids.
    state_update = supervisor(
        {
            "patient_id": "pat-1",
            "candidate_ecqm_ids": ["CMS122v11", "CMS999v99", "CMS130v11"],
            "addressed_ecqm_ids": [],
        }
    )

    assert call_order == ["narrative_after_deterministic"]
    audit: DeterministicECQMAudit = state_update["cms_audit"]

    assert audit.valid_ecqm_ids == ["CMS122v11", "CMS165v11"]
    assert audit.stripped_hallucinated_ids == ["CMS999v99", "CMS130v11"]
    assert audit.omitted_ecqm_ids == ["CMS122v11"]
    assert audit.unattested_met_ecqm_ids == ["CMS165v11"]
    assert state_update["unattested_met_ecqm_ids"] == ["CMS165v11"]
    assert audit.ecqm_score == pytest.approx(0.5)

    by_id = {res.ecqm_id: res for res in audit.measure_results}
    assert by_id["CMS122v11"].status == "OMITTED"  # Tampering in narrative formatter had no effect
    assert by_id["CMS165v11"].status == "MET"
    assert by_id["CMS165v11"].addressed_in_plan is False
    assert audit.advisory_narrative == "Advisory summary: CMS122 omitted open gap; CMS165 carried over as MET."


def test_real_materialized_lakehouse_excludes_2028_9_and_projects_bp() -> None:
    """Smoke check against the real Silver/Gold Parquet lakehouse when materialized."""
    paths = ECQMReferencePaths()
    if not (
        paths.observations_parquet.is_file()
        and paths.vsac_valuesets_parquet.is_file()
        and paths.patient_episodes_parquet.is_file()
    ):
        pytest.skip("Materialized Silver/Gold Parquet tables not present")

    con = duckdb.connect(":memory:")
    try:
        row = con.execute(
            """
            SELECT o.patient_id
            FROM read_parquet(?) AS o
            INNER JOIN read_parquet(?) AS ep ON o.patient_id = ep.patient_id
            WHERE TRIM(CAST(o.code AS VARCHAR)) = '85354-9'
              AND o.systolic_bp_mmhg IS NOT NULL
              AND list_contains(ep.valid_ecqm_ids, 'CMS165v11')
            LIMIT 1
            """,
            [paths.observations_parquet.as_posix(), paths.patient_episodes_parquet.as_posix()],
        ).fetchone()
    finally:
        con.close()

    if not row:
        pytest.skip("No CMS165v11 patient with 85354-9 BP panel found")

    evaluator = DeterministicECQMEvaluator(paths=paths)
    audit = evaluator.evaluate(str(row[0]))
    by_id = {res.ecqm_id: res for res in audit.measure_results}
    assert "CMS165v11" in by_id

    cms165_obs = by_id["CMS165v11"].matched_observation_codes
    assert any(m.code == "8480-6" and m.projected_from_panel == "85354-9" for m in cms165_obs)
    assert any(m.code == "8462-4" and m.projected_from_panel == "85354-9" for m in cms165_obs)
    assert all(m.code != "2028-9" for m in cms165_obs)
    assert by_id["CMS165v11"].benchmark is not None


def test_open_care_gaps_prevent_stub_ecqm_score_one() -> None:
    """Confirm non-CMS122/165 baseline open_care_gaps remain OPEN_GAP unless closed by approved orders."""
    paths = ECQMReferencePaths()
    if not (paths.patient_episodes_parquet.is_file() and paths.observations_parquet.is_file()):
        pytest.skip("Materialized Silver Parquet tables not present")

    evaluator = DeterministicECQMEvaluator(paths=paths)
    # Pilot patient 43dbb5e5 has 5 valid_ecqm_ids with CMS69v11 & CMS130v11 open at baseline
    pid = "43dbb5e5-26a4-168d-69b3-b0775bc0048e"
    audit_baseline = evaluator.evaluate(
        pid, addressed_ecqm_ids=["CMS69v11", "CMS2v12", "CMS165v11", "CMS122v11", "CMS130v11"]
    )
    by_id = {res.ecqm_id: res for res in audit_baseline.measure_results}
    assert by_id["CMS122v11"].status == "MET"
    assert by_id["CMS165v11"].status == "MET"
    assert by_id["CMS2v12"].status == "MET"
    assert by_id["CMS69v11"].status == "OPEN_GAP"
    assert by_id["CMS130v11"].status == "OPEN_GAP"
    assert audit_baseline.ecqm_score == pytest.approx(0.6)

    # Closing CMS69v11 via an approved order lifts ecqm_score from 0.6 -> 0.8
    audit_closed_one = evaluator.evaluate(
        pid,
        addressed_ecqm_ids=["CMS69v11", "CMS2v12", "CMS165v11", "CMS122v11", "CMS130v11"],
        closed_ecqm_ids=["CMS69v11"],
    )
    assert audit_closed_one.ecqm_score == pytest.approx(0.8)


def test_baseline_met_carryover_prevents_omitted_downgrade_and_llm_conflict(
    synthetic_ecqm_paths: ECQMReferencePaths,
) -> None:
    """Already-MET baseline eCQM omitted from addressed_ecqm_ids carries over with zero status conflict."""
    supervisor = CMSSupervisorNode(evaluator=DeterministicECQMEvaluator(paths=synthetic_ecqm_paths))
    out = supervisor(
        {
            "patient_id": "pat-1",
            "addressed_ecqm_ids": ["CMS122v11"],  # CMS165v11 (baseline MET) omitted from plan
            "llm_ecqm_assessments": [
                {"ecqm_id": "CMS122v11", "status": "OPEN_GAP"},
                {"ecqm_id": "CMS165v11", "status": "MET"},
            ],
        }
    )
    audit: DeterministicECQMAudit = out["cms_audit"]
    by_id = {res.ecqm_id: res for res in audit.measure_results}
    assert by_id["CMS165v11"].status == "MET"
    assert by_id["CMS165v11"].addressed_in_plan is False
    assert by_id["CMS122v11"].status == "OPEN_GAP"
    assert audit.unattested_met_ecqm_ids == ["CMS165v11"]
    assert audit.omitted_ecqm_ids == []
    assert audit.ecqm_score == pytest.approx(0.5)
    assert [
        d for d in out["llm_discrepancies"] if d["audit_flag"] == "LLM_DETERMINISTIC_STATUS_CONFLICT"
    ] == []


def test_cms2v12_deterministic_loinc_scoring_all_branches(tmp_path: Path) -> None:
    """Verify CMS2v12 scoring: negative -> MET, positive+followup -> MET, positive-no-followup -> OPEN_GAP, missing/GAD7/stale -> OPEN_GAP."""
    obs_path = tmp_path / "observations.parquet"
    enc_path = tmp_path / "encounters.parquet"
    ep_path = tmp_path / "patient_episodes.parquet"

    _write_parquet_from_rows(
        obs_path,
        "patient_id VARCHAR, code_system VARCHAR, code VARCHAR, value_numeric DOUBLE, display VARCHAR, effective_datetime VARCHAR",
        """
        ('pat-neg-phq2', 'http://loinc.org', '55758-7', 1.0, 'PHQ-2 total score', '2026-10-01T10:00:00Z'),
        ('pat-neg-teen', 'http://loinc.org', '89204-2', 4.0, 'PHQ-9 Teen total score', '2026-10-04T10:00:00Z'),
        ('pat-pos-fu', 'http://loinc.org', '55758-7', 4.0, 'PHQ-2 total score', '2026-09-01T10:00:00Z'),
        ('pat-pos-enc-fu', 'http://loinc.org', '44261-6', 14.0, 'PHQ-9 total score', '2026-09-01T10:00:00Z'),
        ('pat-pos-nofu', 'http://loinc.org', '44261-6', 14.0, 'PHQ-9 total score', '2026-09-01T10:00:00Z'),
        ('pat-gad7-only', 'http://loinc.org', '70274-6', 2.0, 'GAD-7 anxiety total score', '2026-10-01T10:00:00Z'),
        ('pat-stale', 'http://loinc.org', '55758-7', 1.0, 'PHQ-2 total score', '2025-11-24T10:00:00Z')
        """,
    )
    _write_parquet_from_rows(
        enc_path,
        "patient_id VARCHAR, type_code VARCHAR, reason_code VARCHAR, type_display VARCHAR, reason_display VARCHAR, start_datetime VARCHAR",
        """
        ('pat-pos-enc-fu', '390906007', NULL, 'Follow-up encounter for depression', NULL, '2026-09-05T10:00:00Z')
        """,
    )
    _write_parquet_from_rows(
        ep_path,
        "patient_id VARCHAR, reference_date VARCHAR, valid_ecqm_ids VARCHAR[], open_care_gaps VARCHAR[]",
        """
        ('pat-neg-phq2', '2026-12-01', ['CMS2v12'], ['CMS2v12']),
        ('pat-neg-teen', '2026-12-01', ['CMS2v12'], ['CMS2v12']),
        ('pat-pos-fu', '2026-12-01', ['CMS2v12'], ['CMS2v12']),
        ('pat-pos-enc-fu', '2026-12-01', ['CMS2v12'], ['CMS2v12']),
        ('pat-pos-nofu', '2026-12-01', ['CMS2v12'], ['CMS2v12']),
        ('pat-missing', '2026-12-01', ['CMS2v12'], ['CMS2v12']),
        ('pat-gad7-only', '2026-12-01', ['CMS2v12'], ['CMS2v12']),
        ('pat-stale', '2026-12-01', ['CMS2v12'], ['CMS2v12'])
        """,
    )
    evaluator = DeterministicECQMEvaluator(
        paths=ECQMReferencePaths(
            conditions_parquet=tmp_path / "missing_cond.parquet",
            encounters_parquet=enc_path,
            observations_parquet=obs_path,
            patient_episodes_parquet=ep_path,
            vsac_valuesets_parquet=tmp_path / "missing_vsac.parquet",
            qpp_benchmarks_parquet=tmp_path / "missing_qpp.parquet",
        )
    )

    # Negative PHQ-2 (1.0 < 3.0) carries over as MET even if unaddressed
    neg_phq2 = evaluator.evaluate("pat-neg-phq2", addressed_ecqm_ids=[])
    assert neg_phq2.measure_results[0].status == "MET"
    assert neg_phq2.measure_results[0].latest_depression_screen_code == "55758-7"
    assert neg_phq2.measure_results[0].latest_depression_screen_score == pytest.approx(1.0)
    assert neg_phq2.unattested_met_ecqm_ids == ["CMS2v12"]

    # Negative PHQ-9 Teen (89204-2 = 4.0 < 10.0) -> MET
    neg_teen = evaluator.evaluate("pat-neg-teen", addressed_ecqm_ids=["CMS2v12"])
    assert neg_teen.measure_results[0].status == "MET"
    assert neg_teen.measure_results[0].latest_depression_screen_code == "89204-2"

    # Positive PHQ-2 + approved follow-up CPT 99484 -> MET
    pos_cpt_fu = evaluator.evaluate(
        "pat-pos-fu", addressed_ecqm_ids=["CMS2v12"], approved_codes=["99213", "99484"]
    )
    assert pos_cpt_fu.measure_results[0].status == "MET"
    assert pos_cpt_fu.measure_results[0].depression_followup_documented is True

    # Positive PHQ-9 + Silver follow-up encounter -> MET
    pos_enc_fu = evaluator.evaluate("pat-pos-enc-fu", addressed_ecqm_ids=["CMS2v12"])
    assert pos_enc_fu.measure_results[0].status == "MET"
    assert pos_enc_fu.measure_results[0].depression_followup_documented is True

    # Positive PHQ-9 without follow-up -> OPEN_GAP (and OMITTED if unaddressed)
    pos_nofu = evaluator.evaluate("pat-pos-nofu", addressed_ecqm_ids=["CMS2v12"])
    assert pos_nofu.measure_results[0].status == "OPEN_GAP"
    assert pos_nofu.measure_results[0].depression_followup_documented is False
    pos_nofu_unaddr = evaluator.evaluate("pat-pos-nofu", addressed_ecqm_ids=[])
    assert pos_nofu_unaddr.measure_results[0].status == "OMITTED"

    # Missing screen, GAD-7 anxiety-only, and stale (>365d) screen -> OPEN_GAP
    for pid in ("pat-missing", "pat-gad7-only", "pat-stale"):
        res = evaluator.evaluate(pid, addressed_ecqm_ids=["CMS2v12"])
        assert res.measure_results[0].status == "OPEN_GAP", f"Expected OPEN_GAP for {pid}"
        assert res.ecqm_score == pytest.approx(0.0)
