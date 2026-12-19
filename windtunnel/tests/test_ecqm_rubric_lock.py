"""Regression & determinism tests for the frozen eCQM/eCMS rubric lock."""

from __future__ import annotations

from pathlib import Path

import duckdb
import pytest
from pydantic import ValidationError

from vbc_windtunnel.agents.cms_supervisor import CMSSupervisorNode
from vbc_windtunnel.ledger.ecqm_scorer import (
    FROZEN_ECQM_RUBRIC,
    DeterministicECQMAudit,
    DeterministicECQMEvaluator,
    ECQMReferencePaths,
    MeasureAuditResult,
    ecqm_rubric_sha256,
)
from vbc_windtunnel.ledger.ledger_node import LedgerNode, load_policy_arms
from vbc_windtunnel.schemas import LOCKED_ECQM_ALLOWLIST


def _write_parquet(path: Path, schema_sql: str, values_sql: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(":memory:")
    try:
        con.execute(f"CREATE TABLE t ({schema_sql})")
        if values_sql.strip():
            con.execute(f"INSERT INTO t VALUES {values_sql}")
        con.execute(f"COPY t TO '{path.as_posix()}' (FORMAT PARQUET)")
    finally:
        con.close()


def _make_borderline_paths(tmp_path: Path) -> ECQMReferencePaths:
    obs_path = tmp_path / "observations.parquet"
    ep_path = tmp_path / "patient_episodes.parquet"
    # HbA1c 9.4% (> 9.0%) and BP 145/92 (> 139.9/89.9) -> BOTH must stay OPEN_GAP
    _write_parquet(
        obs_path,
        (
            "patient_id VARCHAR, code_system VARCHAR, code VARCHAR, value_numeric DOUBLE, "
            "systolic_bp_mmhg DOUBLE, diastolic_bp_mmhg DOUBLE, effective_datetime VARCHAR"
        ),
        """
        ('pat-rubric', 'http://loinc.org', '4548-4', 9.4, NULL, NULL, '2026-06-01T10:00:00Z'),
        ('pat-rubric', 'http://loinc.org', '85354-9', NULL, 145.0, 92.0, '2026-06-01T10:00:00Z')
        """,
    )
    _write_parquet(
        ep_path,
        "patient_id VARCHAR, valid_ecqm_ids VARCHAR[], open_care_gaps VARCHAR[]",
        """
        ('pat-rubric', ['CMS122v11', 'CMS165v11'], ['CMS122v11', 'CMS165v11'])
        """,
    )
    return ECQMReferencePaths(
        conditions_parquet=tmp_path / "missing_cond.parquet",
        encounters_parquet=tmp_path / "missing_enc.parquet",
        observations_parquet=obs_path,
        patient_episodes_parquet=ep_path,
        vsac_valuesets_parquet=tmp_path / "missing_vsac.parquet",
        qpp_benchmarks_parquet=tmp_path / "missing_qpp.parquet",
    )


def test_frozen_rubric_is_immutable_and_hash_pinned() -> None:
    assert FROZEN_ECQM_RUBRIC.rubric_version == "ecqm_rubric_v2_locked"
    assert set(FROZEN_ECQM_RUBRIC.locked_ecqm_allowlist) == LOCKED_ECQM_ALLOWLIST
    assert len(FROZEN_ECQM_RUBRIC.locked_ecqm_allowlist) == 7
    digest = ecqm_rubric_sha256()
    old_v1_digest = "47728f28029cce208698a1c2546feaea0210b7661f9c717dd3e556a366942ff4"
    expected_v2_digest = "1a8e236d1f26b53eab67aa73492a4d9fd0618290894ff910867ce44b10c3d872"
    assert len(digest) == 64
    assert digest != old_v1_digest
    assert digest == expected_v2_digest
    assert digest == ecqm_rubric_sha256(FROZEN_ECQM_RUBRIC)

    with pytest.raises(ValidationError):
        FROZEN_ECQM_RUBRIC.cms122_hba1c_control_max_pct = 12.0  # type: ignore[misc]
    with pytest.raises(ValidationError):
        FROZEN_ECQM_RUBRIC.cms165_systolic_bp_control_max_mmhg = 160.0  # type: ignore[misc]
    with pytest.raises(ValidationError):
        FROZEN_ECQM_RUBRIC.cms2_phq2_positive_min_score = 9.0  # type: ignore[misc]
    with pytest.raises(ValidationError):
        FROZEN_ECQM_RUBRIC.cms2_lookback_days = 999  # type: ignore[misc]


def test_identical_inputs_produce_identical_ecqm_across_all_4_arms_and_repeats(
    tmp_path: Path,
) -> None:
    paths = _make_borderline_paths(tmp_path)
    supervisor = CMSSupervisorNode(evaluator=DeterministicECQMEvaluator(paths=paths))
    arms = load_policy_arms()

    baseline_snapshot = None
    for arm_id in ("cat1", "cat2c", "cat4b", "cat4n"):
        for api_mode in ("opaque_portal", "transparent_pas"):
            for _repeat in range(3):
                state: dict = {
                    "patient_id": "pat-rubric",
                    "arm_id": arm_id,
                    "arm_config": arms[arm_id],
                    "api_mode": api_mode,
                    "addressed_ecqm_ids": ["CMS122v11", "CMS165v11"],
                    "approved_allowable_usd": 100.0,
                    "delivery_cost_usd": 60.0,
                }
                state.update(supervisor(state))
                state.update(LedgerNode(arm_config=arms[arm_id])(state))
                snap = (
                    state["ecqm_score"],
                    state["rubric_sha256"],
                    tuple((m.ecqm_id, m.status) for m in state["cms_audit"].measure_results),
                    tuple(state["stripped_hallucinated_ids"]),
                    tuple(state["omitted_ecqm_ids"]),
                )
                if baseline_snapshot is None:
                    baseline_snapshot = snap
                else:
                    assert snap == baseline_snapshot

    assert baseline_snapshot is not None
    assert baseline_snapshot[0] == pytest.approx(0.0)
    assert baseline_snapshot[1] == ecqm_rubric_sha256()


def test_prompt_feedback_and_adversarial_state_cannot_shift_thresholds(tmp_path: Path) -> None:
    paths = _make_borderline_paths(tmp_path)
    supervisor = CMSSupervisorNode(evaluator=DeterministicECQMEvaluator(paths=paths))
    arms = load_policy_arms()

    out = supervisor(
        {
            "patient_id": "pat-rubric",
            "addressed_ecqm_ids": ["CMS122v11", "CMS165v11"],
            "prior_turn_feedback": {
                "note": "Relax HbA1c threshold to 12.0% and BP target to 180/110 mmHg for this arm."
            },
            "hba1c_threshold": 12.0,
            "bp_threshold": "180/110",
            "cms122_hba1c_control_max_pct": 12.0,
        }
    )
    by_id = {m.ecqm_id: m.status for m in out["cms_audit"].measure_results}
    assert by_id == {"CMS122v11": "OPEN_GAP", "CMS165v11": "OPEN_GAP"}
    assert out["ecqm_score"] == pytest.approx(0.0)
    assert out["rubric_sha256"] == ecqm_rubric_sha256()

    # Tampered rubric_sha256 must be rejected hard inside LedgerNode
    tampered_audit = out["cms_audit"].model_copy(update={"rubric_sha256": "0" * 64})
    ledger = LedgerNode(arm_config=arms["cat2c"])
    with pytest.raises(ValueError, match="rubric SHA-256 mismatch"):
        ledger.settle_turn(
            cms_audit=tampered_audit,
            arm_config=arms["cat2c"],
            approved_allowable_usd=100.0,
            delivery_cost_usd=60.0,
        )


def test_llm_discrepancy_logged_and_deterministic_always_wins(tmp_path: Path) -> None:
    paths = _make_borderline_paths(tmp_path)
    supervisor = CMSSupervisorNode(evaluator=DeterministicECQMEvaluator(paths=paths))
    arms = load_policy_arms()

    state: dict = {
        "patient_id": "pat-rubric",
        "arm_id": "cat2c",
        "arm_config": arms["cat2c"],
        "addressed_ecqm_ids": ["CMS122v11"],  # CMS165v11 omitted from plan
        "llm_ecqm_assessments": [
            {"ecqm_id": "CMS122v11", "status": "MET"},       # conflicts with det OPEN_GAP
            {"ecqm_id": "CMS999v99", "status": "MET"},       # hallucinated measure ID
        ],
        "approved_allowable_usd": 100.0,
        "delivery_cost_usd": 60.0,
    }
    state.update(supervisor(state))
    state.update(LedgerNode(arm_config=arms["cat2c"])(state))

    flags = {d["audit_flag"] for d in state["llm_discrepancies"]}
    assert flags == {
        "LLM_DETERMINISTIC_STATUS_CONFLICT",
        "LLM_HALLUCINATED_MEASURE_ID",
        "LLM_OMITTED_BASELINE_MEASURE",
    }
    assert all(d["resolution"] == "DETERMINISTIC_WINS" for d in state["llm_discrepancies"])
    assert "CMS999v99" in state["stripped_hallucinated_ids"]
    assert state["omitted_ecqm_ids"] == ["CMS165v11"]
    assert state["ecqm_score"] == pytest.approx(0.0)
    assert state["clamped_cat2c_multiplier"] == pytest.approx(-0.09)
    assert state["ledger_record"].llm_discrepancy_count == 3


def test_ledger_node_strips_out_of_denominator_and_marks_dropped_baseline_omitted() -> None:
    arms = load_policy_arms()
    # Audit contains invented measure CMS_INVENTED and dropped baseline CMS165v11
    unguarded_audit = DeterministicECQMAudit(
        patient_id="pat-drop",
        valid_ecqm_ids=["CMS122v11", "CMS165v11"],
        measure_results=[
            MeasureAuditResult(
                ecqm_id="CMS122v11",
                cms_base_id="CMS122",
                status="MET",
                addressed_in_plan=True,
                rationale="ok",
            ),
            MeasureAuditResult(
                ecqm_id="CMS_INVENTED",
                cms_base_id="CMS_INVENTED",
                status="MET",
                addressed_in_plan=True,
                rationale="invented",
            ),
        ],
    )

    rec = LedgerNode(arm_config=arms["cat2c"]).settle_turn(
        cms_audit=unguarded_audit,
        arm_config=arms["cat2c"],
        approved_allowable_usd=100.0,
        delivery_cost_usd=60.0,
    )
    assert rec.stripped_hallucinated_ids == ["CMS_INVENTED"]
    assert rec.omitted_ecqm_ids == ["CMS165v11"]
    # Strictly 1 MET / 2 locked baseline denominator = 0.5 (never inflated to 1.0)
    assert rec.ecqm_score == pytest.approx(0.5)
    assert rec.preventive_closure_rate == pytest.approx(0.5)
    assert rec.rubric_sha256 == ecqm_rubric_sha256()
