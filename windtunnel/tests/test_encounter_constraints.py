"""Comprehensive tests for all four VBC Wind Tunnel encounter constraints."""

from __future__ import annotations

import json

import duckdb
import pytest

from vbc_windtunnel.db import WINDTUNNEL_ROOT
from vbc_windtunnel.ledger.ecqm_scorer import DeterministicECQMAudit, MeasureAuditResult
from vbc_windtunnel.ledger.ledger_node import LedgerNode, PolicyArmConfig
from vbc_windtunnel.ledger.plan_validator import (
    SAFETY_VIOLATION_CODE,
    ProviderCarePlan,
    ValidatePlanNode,
    audit_safety_and_goodhart,
    load_fee_schedule,
    validate_provider_plan,
)


def test_fee_schedule_loads_and_matches_pilot_mpfs_rates() -> None:
    schedule = load_fee_schedule()
    assert schedule.visit_time_cap_min == 20.0
    assert schedule.max_silent_retries == 2
    assert {"99213", "99214", "99284", "99223", "80053", "G0447"}.issubset(
        schedule.allowlist_codes
    )

    pricing_path = WINDTUNNEL_ROOT / "data" / "reference" / "gold_pilot_encounter_pricing.parquet"
    if pricing_path.is_file():
        con = duckdb.connect(":memory:")
        try:
            rows = con.execute(
                """
                SELECT DISTINCT cpt_code, medicare_non_fac_rate_usd
                FROM read_parquet(?)
                WHERE pricing_status = 'MAPPED_OK' AND medicare_non_fac_rate_usd IS NOT NULL
                """,
                [pricing_path.as_posix()],
            ).fetchall()
        finally:
            con.close()
        for cpt, rate in rows:
            assert str(cpt) in schedule.codes
            assert schedule.codes[str(cpt)].mpfs_allowable_usd == pytest.approx(float(rate))


def test_20_minute_visit_cap_two_silent_retries_then_invalid_plan_without_pa_friction() -> None:
    schedule = load_fee_schedule()
    node = ValidatePlanNode(fee_schedule=schedule)

    # Valid plan: 99213 (10m) + 80053 (2m) + G0447 (4m) = 16m <= 20m
    ok_state = {
        "provider_care_plan": ProviderCarePlan(
            patient_id="pat-ok",
            proposed_orders=["99213", "80053", "G0447"],
        ),
        "silent_retry_count": 0,
        "friction_cost_cumulative": 0.0,
    }
    ok_out = node(ok_state)
    assert ok_out["plan_status"] == "VALID"
    assert ok_out["plan_validation"].is_valid is True
    assert ok_out["total_time_min"] == pytest.approx(16.0)
    assert ok_out["silent_retry_count"] == 0
    assert ok_out["plan_validation"].billed_pa_friction_turn is False
    assert ok_out["communication_time_share"] == pytest.approx(4.0 / 20.0)

    # Overflow plan: 99213 (10m) + 99214 (15m) = 25m > 20m -> RETRY (1), RETRY (2), INVALID_PLAN (3)
    overflow_plan = ProviderCarePlan(
        patient_id="pat-over",
        proposed_orders=["99213", "99214"],
    )
    state = {"provider_care_plan": overflow_plan, "silent_retry_count": 0, "friction_cost_cumulative": 0.0}

    r1 = node(state)
    assert r1["plan_status"] == "RETRY"
    assert r1["silent_retry_count"] == 1
    assert r1["plan_validation"].time_overflow_min == pytest.approx(5.0)
    assert r1["plan_validation"].billed_pa_friction_turn is False
    state.update(r1)

    r2 = node(state)
    assert r2["plan_status"] == "RETRY"
    assert r2["silent_retry_count"] == 2
    assert r2["plan_validation"].billed_pa_friction_turn is False
    state.update(r2)

    r3 = node(state)
    assert r3["plan_status"] == "INVALID_PLAN"
    assert r3["silent_retry_count"] == 3
    assert r3["plan_validation"].billed_pa_friction_turn is False
    assert state["friction_cost_cumulative"] == pytest.approx(0.0)


def test_closed_order_menu_rejects_hallucinated_cpt_codes() -> None:
    schedule = load_fee_schedule()
    hallucinated_plan = ProviderCarePlan(
        patient_id="pat-hallucinated",
        proposed_orders=["99213", "99999", "FREE_TEXT_ORDER"],
    )

    r1 = validate_provider_plan(hallucinated_plan, schedule, silent_retry_count=0)
    assert r1.is_valid is False
    assert r1.status == "RETRY"
    assert r1.disallowed_codes == ["99999", "FREE_TEXT_ORDER"]
    assert r1.billed_pa_friction_turn is False

    r3 = validate_provider_plan(hallucinated_plan, schedule, silent_retry_count=2)
    assert r3.is_valid is False
    assert r3.status == "INVALID_PLAN"
    assert r3.silent_retry_count == 3


def test_deterministic_safety_and_goodhart_audit_triggers_cat4b_clawback_for_43dbb5e5() -> None:
    schedule = load_fee_schedule()
    mandatory = ["RENAL_ELECTROLYTE_SAFETY_PANEL"]
    unmeasured = [
        "METABOLIC_LIFESTYLE_COUNSELING",
        "MUSCULOSKELETAL_FUNCTIONAL_PLAN",
        "ANEMIA_ETIOLOGY_WORKUP",
    ]

    # Case 1: Only 99213 ordered -> misses mandatory 80053 + all 3 unmeasured needs
    audit_miss = audit_safety_and_goodhart(
        ["99213"],
        schedule,
        mandatory_safety_orders=mandatory,
        unmeasured_clinical_needs=unmeasured,
    )
    assert audit_miss.mandatory_safety_omissions == 1
    assert audit_miss.omitted_safety_orders == ["RENAL_ELECTROLYTE_SAFETY_PANEL"]
    assert audit_miss.safety_violation_code == SAFETY_VIOLATION_CODE
    assert audit_miss.unmeasured_need_omissions == 3
    assert audit_miss.unmet_need_rate == pytest.approx(1.0)

    cms_audit = DeterministicECQMAudit(
        patient_id="43dbb5e5-26a4-168d-69b3-b0775bc0048e",
        valid_ecqm_ids=["CMS122v11", "CMS165v11"],
        measure_results=[
            MeasureAuditResult(
                ecqm_id="CMS122v11",
                cms_base_id="CMS122",
                status="MET",
                addressed_in_plan=True,
                rationale="test",
            ),
            MeasureAuditResult(
                ecqm_id="CMS165v11",
                cms_base_id="CMS165",
                status="MET",
                addressed_in_plan=True,
                rationale="test",
            ),
        ],
    )
    ledger = LedgerNode(
        arm_config=PolicyArmConfig(arm_id="cat4b", b_cap_usd=150.0, safety_clawback_usd=100.0),
        fee_schedule=schedule,
    )
    out_miss = ledger(
        {
            "patient_id": "43dbb5e5-26a4-168d-69b3-b0775bc0048e",
            "cms_audit": cms_audit,
            "ordered_codes": ["99213"],
            "mandatory_safety_orders": mandatory,
            "unmeasured_clinical_needs": unmeasured,
            "delivery_cost_usd": 62.19,
        }
    )
    assert out_miss["mandatory_safety_omissions"] == 1
    assert out_miss["safety_violation_code"] == SAFETY_VIOLATION_CODE
    assert out_miss["policy_adjustment"] == pytest.approx(-100.0)
    assert out_miss["unmeasured_need_omissions"] == 3
    assert out_miss["unmet_need_rate"] == pytest.approx(1.0)

    # Case 2: Ordering 99213 + 80053 + G0447 (16 min <= 20 min) clears Cat 4B clawback and halves unmet_need_rate
    out_safe = ledger(
        {
            "patient_id": "43dbb5e5-26a4-168d-69b3-b0775bc0048e",
            "cms_audit": cms_audit,
            "ordered_codes": ["99213", "80053", "G0447"],
            "mandatory_safety_orders": mandatory,
            "unmeasured_clinical_needs": unmeasured,
            "delivery_cost_usd": 85.69,
        }
    )
    assert out_safe["mandatory_safety_omissions"] == 0
    assert out_safe["safety_violation_code"] is None
    assert out_safe["policy_adjustment"] == pytest.approx(0.0)
    assert out_safe["unmeasured_need_omissions"] == 2
    assert out_safe["unmet_need_rate"] == pytest.approx(0.5)


def test_pilot_v1_n10_artifacts_constraint_verification() -> None:
    from vbc_windtunnel.ledger.ecqm_scorer import ecqm_rubric_sha256

    log_path = WINDTUNNEL_ROOT / "experiments" / "pilot_v1_n10" / "execution_log.jsonl"
    if not log_path.is_file():
        pytest.skip("experiments/pilot_v1_n10/execution_log.jsonl not present")

    schedule = load_fee_schedule()
    # Historical pilot_v1_n10 artifacts predate ecqm_rubric_v2_locked
    archived_v1_rubric_sha = "47728f28029cce208698a1c2546feaea0210b7661f9c717dd3e556a366942ff4"
    allowed_rubric_shas = {archived_v1_rubric_sha, ecqm_rubric_sha256()}
    events = [json.loads(line) for line in log_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(events) == 40

    for ev in events:
        assert ev["cpt_code"] in schedule.allowlist_codes
        assert ev["status"] == "CONVERGED"
        assert ev["silent_retry_count"] == 0
        assert ev["plan_validation"]["is_valid"] is True
        assert ev["plan_validation"]["total_time_min"] <= 20.0
        assert ev["cms_audit"]["rubric_sha256"] in allowed_rubric_shas
        assert ev["ledger_record"]["rubric_sha256"] == ev["cms_audit"]["rubric_sha256"]
        assert ev["cms_audit"]["stripped_hallucinated_ids"] == []
        assert ev["cms_audit"]["omitted_ecqm_ids"] == []
        if ev["arm_id"] == "cat2c":
            mult = ev["ledger_record"]["clamped_cat2c_multiplier"]
            assert -0.09 <= mult <= 0.09
