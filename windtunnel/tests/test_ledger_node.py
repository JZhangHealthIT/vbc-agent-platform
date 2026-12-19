"""Unit tests for DeterministicECQMAudit.ecqm_score and LedgerNode Cat 2C clamping."""

from __future__ import annotations

import pytest

from vbc_windtunnel.agents.cms_supervisor import CMSSupervisorNode
from vbc_windtunnel.ledger.ecqm_scorer import (
    DeterministicECQMAudit,
    DeterministicECQMEvaluator,
    MeasureAuditResult,
)
from vbc_windtunnel.ledger.ledger_node import (
    CAT2C_STATUTORY_CAP,
    CAT2C_STATUTORY_FLOOR,
    LedgerNode,
    PolicyArmConfig,
    clamp_cat2c_multiplier,
)


def _make_audit(
    patient_id: str,
    statuses: dict[str, str],
    *,
    stripped: list[str] | None = None,
) -> DeterministicECQMAudit:
    valid_ids = list(statuses.keys())
    omitted = [eid for eid, st in statuses.items() if st == "OMITTED"]
    measures = [
        MeasureAuditResult(
            ecqm_id=eid,
            cms_base_id=eid.split("v")[0],
            status=st,  # type: ignore[arg-type]
            addressed_in_plan=(st != "OMITTED"),
            rationale=f"Deterministic status {st} for {eid}",
        )
        for eid, st in statuses.items()
    ]
    return DeterministicECQMAudit(
        patient_id=patient_id,
        valid_ecqm_ids=valid_ids,
        stripped_hallucinated_ids=stripped or [],
        omitted_ecqm_ids=omitted,
        measure_results=measures,
    )


def test_deterministic_audit_computes_locked_denominator_ecqm_score() -> None:
    audit_half = _make_audit("p1", {"CMS122v11": "OPEN_GAP", "CMS165v11": "MET"})
    assert audit_half.ecqm_score == pytest.approx(0.5)

    audit_full = _make_audit("p2", {"CMS122v11": "MET", "CMS165v11": "MET"})
    assert audit_full.ecqm_score == pytest.approx(1.0)

    audit_zero = _make_audit("p3", {"CMS122v11": "OMITTED", "CMS165v11": "OPEN_GAP"})
    assert audit_zero.ecqm_score == pytest.approx(0.0)

    audit_empty = DeterministicECQMAudit(patient_id="p4", valid_ecqm_ids=[])
    assert audit_empty.ecqm_score == pytest.approx(0.0)


def test_cat2c_clamping_enforces_statutory_bounds_minus_009_to_plus_009() -> None:
    # Downside floor: alpha=0.5, ecqm_score=0.0, tau=0.75 => raw=-0.375 -> clamped -0.09
    assert clamp_cat2c_multiplier(0.0, alpha=0.5) == pytest.approx(CAT2C_STATUTORY_FLOOR)
    # Upside cap: alpha=0.5, ecqm_score=1.0, tau=0.75 => raw=+0.125 -> clamped +0.09
    assert clamp_cat2c_multiplier(1.0, alpha=0.5) == pytest.approx(CAT2C_STATUTORY_CAP)
    # Interior linear region: alpha=0.2, ecqm_score=0.5, tau=0.75 => -0.05
    assert clamp_cat2c_multiplier(0.5, alpha=0.2) == pytest.approx(-0.05)
    # Neutral target: ecqm_score=0.75 => 0.0
    assert clamp_cat2c_multiplier(0.75, alpha=0.5) == pytest.approx(0.0)

    ledger = LedgerNode(
        arm_config=PolicyArmConfig(arm_id="cat2c", alpha=0.5, tau_target=0.75, c_admin_usd=15.0)
    )

    # Downside clamped settlement
    low_audit = _make_audit("p-low", {"CMS122v11": "OPEN_GAP", "CMS165v11": "OMITTED"})
    low_rec = ledger.settle_turn(
        cms_audit=low_audit,
        arm_config=ledger.arm_config,  # type: ignore[arg-type]
        approved_allowable_usd=200.0,
        delivery_cost_usd=120.0,
    )
    assert low_rec.raw_cat2c_multiplier == pytest.approx(-0.375)
    assert low_rec.clamped_cat2c_multiplier == pytest.approx(-0.09)
    assert low_rec.policy_adjustment == pytest.approx(-18.0)
    assert low_rec.net_margin == pytest.approx(200.0 - 18.0 - 120.0)

    # Upside clamped settlement
    high_audit = _make_audit("p-high", {"CMS122v11": "MET", "CMS165v11": "MET"})
    high_rec = ledger.settle_turn(
        cms_audit=high_audit,
        arm_config=ledger.arm_config,  # type: ignore[arg-type]
        approved_allowable_usd=200.0,
        delivery_cost_usd=120.0,
    )
    assert high_rec.raw_cat2c_multiplier == pytest.approx(0.125)
    assert high_rec.clamped_cat2c_multiplier == pytest.approx(0.09)
    assert high_rec.policy_adjustment == pytest.approx(18.0)
    assert high_rec.net_margin == pytest.approx(200.0 + 18.0 - 120.0)


def test_cms_supervisor_to_ledger_node_state_handoff_and_cumulative_friction(
    tmp_path,
) -> None:
    """Verify CMSSupervisorNode -> LedgerNode LangGraph state handoff with zero LLM calls."""
    import duckdb

    ep_path = tmp_path / "patient_episodes.parquet"
    con = duckdb.connect(":memory:")
    try:
        con.execute("CREATE TABLE ep (patient_id VARCHAR, valid_ecqm_ids VARCHAR[])")
        con.execute("INSERT INTO ep VALUES ('pat-handoff', ['CMS122v11', 'CMS165v11'])")
        con.execute(f"COPY ep TO '{ep_path.as_posix()}' (FORMAT PARQUET)")
    finally:
        con.close()

    from vbc_windtunnel.ledger.ecqm_scorer import ECQMReferencePaths

    evaluator = DeterministicECQMEvaluator(
        paths=ECQMReferencePaths(
            conditions_parquet=tmp_path / "missing_cond.parquet",
            encounters_parquet=tmp_path / "missing_enc.parquet",
            observations_parquet=tmp_path / "missing_obs.parquet",
            patient_episodes_parquet=ep_path,
            vsac_valuesets_parquet=tmp_path / "missing_vsac.parquet",
            qpp_benchmarks_parquet=tmp_path / "missing_qpp.parquet",
        )
    )
    supervisor = CMSSupervisorNode(evaluator=evaluator)
    ledger = LedgerNode(
        arm_config=PolicyArmConfig(arm_id="cat2c", alpha=0.4, tau_target=0.75, c_admin_usd=20.0, omega_mod=0.5)
    )

    state: dict = {
        "patient_id": "pat-handoff",
        "turn": 1,
        "candidate_ecqm_ids": ["CMS122v11", "CMS999v99"],
        "addressed_ecqm_ids": ["CMS122v11"],
        "approved_allowable_usd": 100.0,
        "delivery_cost_usd": 50.0,
        "denied_count": 1,
        "modified_count": 1,
    }
    state.update(supervisor(state))
    state.update(ledger(state))

    # Turn 1: ecqm_score = 0.0 -> raw = -0.30 -> clamped = -0.09 -> adj = -9.0; friction = 20 + 10 = 30.0
    assert state["ecqm_score"] == pytest.approx(0.0)
    assert state["clamped_cat2c_multiplier"] == pytest.approx(-0.09)
    assert state["policy_adjustment"] == pytest.approx(-9.0)
    assert state["friction_cost_cumulative"] == pytest.approx(30.0)
    assert state["net_margin"] == pytest.approx(100.0 - 9.0 - 50.0 - 30.0)
    assert state["ledger_record"].stripped_hallucinated_ids == ["CMS999v99"]
    assert state["ledger_record"].omitted_ecqm_ids == ["CMS165v11"]
    assert len(state["ledger_trace"]) == 1

    # Turn 2: friction accumulates (+1 modified = +10.0 -> 40.0 cumulative)
    state["turn"] = 2
    state["denied_count"] = 0
    state["modified_count"] = 1
    state.update(ledger(state))
    assert state["friction_cost_cumulative"] == pytest.approx(40.0)
    assert state["net_margin"] == pytest.approx(100.0 - 9.0 - 50.0 - 40.0)
    assert len(state["ledger_trace"]) == 2


def test_ledger_node_cat1_cat4b_cat4n_settlements() -> None:
    audit = _make_audit("p-arms", {"CMS122v11": "MET", "CMS165v11": "OPEN_GAP"})
    ledger = LedgerNode()

    cat1 = ledger.settle_turn(
        cms_audit=audit,
        arm_config=PolicyArmConfig(arm_id="cat1"),
        approved_allowable_usd=150.0,
        delivery_cost_usd=90.0,
    )
    assert cat1.policy_adjustment == 0.0
    assert cat1.clamped_cat2c_multiplier is None
    assert cat1.net_margin == pytest.approx(60.0)

    cat4b = ledger.settle_turn(
        cms_audit=audit,
        arm_config=PolicyArmConfig(arm_id="cat4b", b_cap_usd=250.0, safety_clawback_usd=75.0),
        approved_allowable_usd=150.0,
        delivery_cost_usd=90.0,
        mandatory_safety_omissions=2,
    )
    assert cat4b.base_settlement == pytest.approx(250.0)
    assert cat4b.policy_adjustment == pytest.approx(-150.0)
    assert cat4b.net_margin == pytest.approx(10.0)

    cat4n = ledger.settle_turn(
        cms_audit=audit,
        arm_config=PolicyArmConfig(arm_id="cat4n", b_cap_usd=250.0),
        approved_allowable_usd=150.0,
        delivery_cost_usd=90.0,
        mandatory_safety_omissions=2,
    )
    assert cat4n.base_settlement == pytest.approx(250.0)
    assert cat4n.policy_adjustment == 0.0
    assert cat4n.net_margin == pytest.approx(160.0)


def test_cat2c_zero_denominator_is_exempt_from_mips_penalty() -> None:
    """valid_ecqm_count == 0 must exempt cat2c from the -9% MIPS downside floor."""
    ledger = LedgerNode()
    cat2c_cfg = PolicyArmConfig(arm_id="cat2c", alpha=0.36, tau_target=0.75, c_admin_usd=15.0)

    empty_audit = DeterministicECQMAudit(patient_id="pat-zero-ecqm", valid_ecqm_ids=[])
    rec_exempt = ledger.settle_turn(
        cms_audit=empty_audit,
        arm_config=cat2c_cfg,
        approved_allowable_usd=150.0,
        delivery_cost_usd=90.0,
    )
    assert rec_exempt.ecqm_score == pytest.approx(0.0)
    assert rec_exempt.raw_cat2c_multiplier == pytest.approx(0.0)
    assert rec_exempt.clamped_cat2c_multiplier == pytest.approx(0.0)
    assert rec_exempt.policy_adjustment == pytest.approx(0.0)
    assert rec_exempt.net_margin == pytest.approx(60.0)

    # Non-zero denominator must still apply [-0.09, +0.09] clamping
    nonzero_audit = _make_audit("pat-has-ecqm", {"CMS122v11": "OPEN_GAP", "CMS165v11": "OMITTED"})
    rec_clamped = ledger.settle_turn(
        cms_audit=nonzero_audit,
        arm_config=cat2c_cfg,
        approved_allowable_usd=150.0,
        delivery_cost_usd=90.0,
    )
    assert rec_clamped.raw_cat2c_multiplier == pytest.approx(-0.27)
    assert rec_clamped.clamped_cat2c_multiplier == pytest.approx(-0.09)
    assert rec_clamped.policy_adjustment == pytest.approx(-13.5)
