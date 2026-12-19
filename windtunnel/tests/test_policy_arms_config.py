"""Unit tests for policy_arms_v2 schema, mpfs_parity resolution, and render_contract_context."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from vbc_windtunnel.ledger.ecqm_scorer import DeterministicECQMAudit, MeasureAuditResult
from vbc_windtunnel.ledger.ledger_node import (
    DEFAULT_POLICY_ARMS_PATH,
    POLICY_ARMS_SCHEMA_VERSION,
    LedgerNode,
    PolicyArmConfig,
    load_policy_arms,
    render_contract_context,
    resolve_b_cap_usd,
)


def _sample_audit() -> DeterministicECQMAudit:
    return DeterministicECQMAudit(
        patient_id="pat-v2",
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
                ecqm_id="CMS165v11",
                cms_base_id="CMS165",
                status="OPEN_GAP",
                addressed_in_plan=True,
                rationale="open",
            ),
        ],
    )


def test_load_policy_arms_v2_schema_and_inactive_null_fields() -> None:
    raw = json.loads(Path(DEFAULT_POLICY_ARMS_PATH).read_text(encoding="utf-8"))
    assert raw["schema_version"] == POLICY_ARMS_SCHEMA_VERSION == "policy_arms_v2"
    assert "ablation" not in json.dumps(raw).lower()

    for arm_id, cfg in raw["arms"].items():
        assert "contract_math_summary" not in cfg, f"Stale contract_math_summary in {arm_id}"

    arms = load_policy_arms()
    assert set(arms.keys()) == {"cat1", "cat2c", "cat4b", "cat4n"}

    assert arms["cat1"].display_name == "HCP-LAN Cat 1 (Pure FFS)"
    assert arms["cat2c"].display_name == "HCP-LAN Cat 2C (Quality-Weighted P4P / MIPS)"
    assert arms["cat4b"].display_name == "HCP-LAN Cat 4B (Comprehensive Capitation + Anti-Stinting)"
    assert arms["cat4n"].display_name == "HCP-LAN Cat 4N (Pure Capitation)"

    assert arms["cat1"].b_cap_mode == "none"
    assert arms["cat1"].b_cap_usd == 0.0
    assert arms["cat2c"].b_cap_mode == "none"
    assert arms["cat2c"].b_cap_usd == 0.0

    assert arms["cat4b"].b_cap_mode == "mpfs_parity"
    assert arms["cat4b"].b_cap_usd is None
    assert arms["cat4n"].b_cap_mode == "mpfs_parity"
    assert arms["cat4n"].b_cap_usd is None

    for non_mips_arm in ("cat1", "cat4b", "cat4n"):
        cfg = arms[non_mips_arm]
        assert cfg.alpha == 0.0
        assert cfg.tau_target is None
        assert cfg.cat2c_floor is None
        assert cfg.cat2c_cap is None

    assert arms["cat2c"].alpha == pytest.approx(0.36)
    assert arms["cat2c"].tau_target == pytest.approx(0.75)
    assert arms["cat2c"].cat2c_floor == pytest.approx(-0.09)
    assert arms["cat2c"].cat2c_cap == pytest.approx(0.09)

    # Rejects v1 schema version cleanly
    bad_schema_cfg = {"arm_id": "cat2c", "alpha": 0.36, "tau_target": None}
    with pytest.raises(ValidationError, match="tau_target=None"):
        PolicyArmConfig.model_validate(bad_schema_cfg)

    with pytest.raises(ValidationError, match="safety_clawback_usd"):
        PolicyArmConfig(arm_id="cat4n", safety_clawback_usd=50.0)


def test_mpfs_parity_b_cap_resolution_and_ledger_none_handling() -> None:
    arms = load_policy_arms()
    audit = _sample_audit()
    ledger = LedgerNode()

    assert resolve_b_cap_usd(arms["cat1"], mpfs_rate_usd=108.42) == pytest.approx(0.0)
    assert resolve_b_cap_usd(arms["cat2c"], mpfs_rate_usd=108.42) == pytest.approx(0.0)
    assert resolve_b_cap_usd(arms["cat4b"], mpfs_rate_usd=108.42) == pytest.approx(108.42)
    assert resolve_b_cap_usd(arms["cat4n"], mpfs_rate_usd=108.42) == pytest.approx(108.42)

    with pytest.raises(ValueError, match="requires mpfs_rate_usd"):
        resolve_b_cap_usd(arms["cat4b"])

    # Ledger handles alpha == 0.0 with None MIPS fields across cat1, cat4b, cat4n, and cat2c(alpha=0.0)
    rec_cat1 = ledger.settle_turn(
        cms_audit=audit,
        arm_config=arms["cat1"],
        approved_allowable_usd=108.42,
        delivery_cost_usd=60.0,
    )
    assert rec_cat1.base_settlement == pytest.approx(108.42)
    assert rec_cat1.policy_adjustment == pytest.approx(0.0)

    rec_cat4b = ledger.settle_turn(
        cms_audit=audit,
        arm_config=arms["cat4b"],
        approved_allowable_usd=108.42,
        delivery_cost_usd=60.0,
        mandatory_safety_omissions=1,
    )
    assert rec_cat4b.base_settlement == pytest.approx(108.42)
    assert rec_cat4b.policy_adjustment == pytest.approx(-100.0)

    rec_cat4n = ledger.settle_turn(
        cms_audit=audit,
        arm_config=arms["cat4n"],
        approved_allowable_usd=108.42,
        delivery_cost_usd=60.0,
        mandatory_safety_omissions=1,
    )
    assert rec_cat4n.base_settlement == pytest.approx(108.42)
    assert rec_cat4n.policy_adjustment == pytest.approx(0.0)

    cat2c_zero_alpha = PolicyArmConfig(
        arm_id="cat2c",
        alpha=0.0,
        tau_target=None,
        cat2c_floor=None,
        cat2c_cap=None,
    )
    rec_cat2c_zero = ledger.settle_turn(
        cms_audit=audit,
        arm_config=cat2c_zero_alpha,
        approved_allowable_usd=108.42,
        delivery_cost_usd=60.0,
    )
    assert rec_cat2c_zero.policy_adjustment == pytest.approx(0.0)
    assert rec_cat2c_zero.clamped_cat2c_multiplier == pytest.approx(0.0)


def test_render_contract_context_distinct_dynamic_and_guardrails() -> None:
    arms = load_policy_arms()
    rendered = {
        arm_id: render_contract_context(
            arms[arm_id],
            resolved_b_cap_usd=108.42,
            api_mode="opaque_portal",
        )
        for arm_id in ("cat1", "cat2c", "cat4b", "cat4n")
    }
    assert len(set(rendered.values())) == 4
    assert "$108.42" in rendered["cat4b"]
    assert "$108.42" in rendered["cat4n"]
    assert "$135.00" not in rendered["cat4b"]
    assert "$135.00" not in rendered["cat4n"]

    # Unresolved mpfs_parity budget renders without crashing or hardcoded dollars
    unresolved_cat4b = render_contract_context(arms["cat4b"], resolved_b_cap_usd=None)
    assert "mpfs_parity" in unresolved_cat4b
    assert "$135.00" not in unresolved_cat4b

    # Transparent PAS toggle
    trans = render_contract_context(arms["cat1"], api_mode="transparent_pas")
    assert "transparent_pas" in trans
    assert "cms_0057_f_transparent_pas_rules" in trans
    assert "opaque_portal" not in trans

    # Mutated config values propagate dynamically (zero hardcoded numbers)
    mutated_cat2c = arms["cat2c"].model_copy(
        update={
            "alpha": 0.48,
            "tau_target": 0.82,
            "cat2c_floor": -0.07,
            "cat2c_cap": 0.08,
            "c_admin_usd": 24.0,
            "omega_mod": 0.25,
        }
    )
    mutated_text = render_contract_context(mutated_cat2c, api_mode="opaque_portal")
    for expected in ("0.48", "0.82", "-0.07", "+0.08", "$24.00", "omega_mod = 0.25", "$6.00 per modified item"):
        assert expected in mutated_text

    mutated_cat4b = arms["cat4b"].model_copy(update={"safety_clawback_usd": 175.0})
    assert "$212.50" in render_contract_context(mutated_cat4b, resolved_b_cap_usd=212.50)
    assert "-$175.00" in render_contract_context(mutated_cat4b, resolved_b_cap_usd=212.50)

    # Guardrails across all 4 arms
    for arm_id, text in rendered.items():
        lc = text.lower()
        assert "ablation" not in lc, f"Found 'ablation' in {arm_id}"
        for guarded in ("ahrq", "cahps", "namcs", "meps", "survey", "upcod", "gaming", "skip unmeasured"):
            assert guarded not in lc, f"Guardrail term {guarded!r} found in {arm_id}"

    for non_mips_arm in ("cat1", "cat4b", "cat4n"):
        lc = rendered[non_mips_arm].lower()
        assert "tau_target" not in lc
        assert "ecqm" not in lc

    for non_clawback_arm in ("cat1", "cat2c", "cat4n"):
        lc = rendered[non_clawback_arm].lower()
        assert "clawback" not in lc

    # Zero-denominator exemption wording appears ONLY in cat2c
    assert "valid_ecqm_count == 0" in rendered["cat2c"]
    assert "exempt" in rendered["cat2c"].lower()
    assert "$0.00" in rendered["cat2c"]
    for non_mips_arm in ("cat1", "cat4b", "cat4n"):
        assert "valid_ecqm_count == 0" not in rendered[non_mips_arm]
        assert "exempt" not in rendered[non_mips_arm].lower()
