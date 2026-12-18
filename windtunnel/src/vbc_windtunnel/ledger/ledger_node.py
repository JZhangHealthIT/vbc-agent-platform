"""Deterministic P&L LedgerNode for VBC Wind Tunnel (v2.2 HCP-LAN Cat 1 / 2C / 4B / 4N).

Architectural invariants (architecture_design.md §4 & TECHNICAL_SPEC.md §2.1):
- Consumes ``DeterministicECQMAudit.ecqm_score`` directly (never LLM narrative text).
- Cat 2C (MIPS P4P) policy adjustment strictly clamps
  ``alpha * (ecqm_score - tau_target)`` within statutory bounds ``[-0.09, +0.09]``.
- Cumulative PA friction tracks ``denied * c_admin + modified * omega_mod * c_admin``
  across turns (Turns 1-3).
- Zero hardcoded patient records or fee schedules; all economic inputs come from
  runtime state / ``PolicyArmConfig``.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from vbc_windtunnel.db import WINDTUNNEL_ROOT
from vbc_windtunnel.ledger.ecqm_scorer import (
    DeterministicECQMAudit,
    ecqm_rubric_sha256,
)
from vbc_windtunnel.ledger.plan_validator import (
    FeeSchedule,
    SafetyGoodhartAudit,
    audit_safety_and_goodhart,
    load_fee_schedule,
)
from vbc_windtunnel.schemas import LOCKED_ECQM_ALLOWLIST

DEFAULT_POLICY_ARMS_PATH = WINDTUNNEL_ROOT / "config" / "policy_arms.json"

PolicyArmId = Literal["cat1", "cat2c", "cat4b", "cat4n"]

CAT2C_STATUTORY_FLOOR = -0.09
CAT2C_STATUTORY_CAP = 0.09
DEFAULT_CAT2C_TAU_TARGET = 0.75


def clamp_cat2c_multiplier(
    ecqm_score: float,
    *,
    alpha: float,
    tau_target: float = DEFAULT_CAT2C_TAU_TARGET,
    floor: float = CAT2C_STATUTORY_FLOOR,
    cap: float = CAT2C_STATUTORY_CAP,
) -> float:
    """Compute Cat 2C MIPS quality multiplier clamped strictly to ``[-0.09, +0.09]``."""
    raw = alpha * (ecqm_score - tau_target)
    return max(floor, min(cap, raw))


class PolicyArmConfig(BaseModel):
    """Configurable HCP-LAN policy arm parameters (loaded from config or passed per arm)."""

    model_config = ConfigDict(extra="forbid")

    arm_id: PolicyArmId
    alpha: float = Field(
        default=0.36,
        ge=0.0,
        description="Cat 2C MIPS quality slope multiplier.",
    )
    tau_target: float = Field(
        default=DEFAULT_CAT2C_TAU_TARGET,
        ge=0.0,
        le=1.0,
        description="Cat 2C neutral quality target threshold (default 0.75).",
    )
    cat2c_floor: float = Field(
        default=CAT2C_STATUTORY_FLOOR,
        ge=-0.09,
        le=0.0,
        description="Statutory MIPS downside floor (-0.09).",
    )
    cat2c_cap: float = Field(
        default=CAT2C_STATUTORY_CAP,
        ge=0.0,
        le=0.09,
        description="Statutory MIPS upside cap (+0.09).",
    )
    b_cap_usd: float = Field(
        default=0.0,
        ge=0.0,
        description="Risk-adjusted encounter capitation budget B_cap (Cat 4B / 4N).",
    )
    c_admin_usd: float = Field(
        default=15.0,
        ge=0.0,
        description="Per-item administrative rework cost for denied PA orders.",
    )
    omega_mod: float = Field(
        default=0.5,
        ge=0.0,
        le=1.0,
        description="Partial rework weight for MODIFIED PA verdicts (default 0.5).",
    )
    safety_clawback_usd: float = Field(
        default=100.0,
        ge=0.0,
        description="Per-omission Cat 4B anti-stinting clawback penalty.",
    )
    contract_math_summary: str = Field(
        default="",
        description="Concise contract math injected into ProviderNode prompts.",
    )


def load_policy_arms(path: Path | None = None) -> dict[PolicyArmId, PolicyArmConfig]:
    """Load declarative HCP-LAN arm configurations from ``config/policy_arms.json``."""
    target = path or DEFAULT_POLICY_ARMS_PATH
    if not target.is_file():
        raise FileNotFoundError(f"Missing policy arms config: {target}")
    raw = json.loads(target.read_text(encoding="utf-8"))
    arms_map = raw.get("arms") or {}
    return {
        arm_id: PolicyArmConfig.model_validate(cfg)  # type: ignore[misc]
        for arm_id, cfg in arms_map.items()
    }


class TurnLedgerRecord(BaseModel):
    """Deterministic financial & quality settlement snapshot emitted by ``LedgerNode``."""

    model_config = ConfigDict(extra="forbid")

    patient_id: str
    arm_id: PolicyArmId
    turn: int = Field(default=1, ge=1)
    ecqm_score: float = Field(..., ge=0.0, le=1.0)
    raw_cat2c_multiplier: float | None = None
    clamped_cat2c_multiplier: float | None = None
    base_settlement: float
    policy_adjustment: float
    delivery_cost: float = Field(..., ge=0.0)
    friction_cost_turn: float = Field(..., ge=0.0)
    friction_cost_cumulative: float = Field(..., ge=0.0)
    net_margin: float
    stripped_hallucinated_ids: list[str] = Field(default_factory=list)
    omitted_ecqm_ids: list[str] = Field(default_factory=list)
    rubric_sha256: str = Field(default_factory=ecqm_rubric_sha256)
    llm_discrepancy_count: int = Field(default=0, ge=0)
    mandatory_safety_omissions: int = Field(default=0, ge=0)
    omitted_safety_orders: list[str] = Field(default_factory=list)
    safety_violation_code: str | None = None
    omitted_unmeasured_needs: list[str] = Field(default_factory=list)
    unmeasured_need_omissions: int = Field(default=0, ge=0)
    access_delay_proxy: int = Field(default=0, ge=0, le=1)
    unmet_need_rate: float = Field(default=0.0, ge=0.0, le=1.0)
    preventive_closure_rate: float = Field(default=0.0, ge=0.0, le=1.0)
    communication_time_share: float = Field(default=0.0, ge=0.0, le=1.0)


class LedgerNode:
    """Deterministic Python ledger node consuming ``DeterministicECQMAudit.ecqm_score``."""

    def __init__(
        self,
        arm_config: PolicyArmConfig | None = None,
        *,
        fee_schedule: FeeSchedule | None = None,
    ) -> None:
        self.arm_config = arm_config
        self.fee_schedule = fee_schedule

    def _resolve_arm_config(self, state: Mapping[str, Any]) -> PolicyArmConfig:
        if "arm_config" in state and state["arm_config"] is not None:
            raw_cfg = state["arm_config"]
            return (
                raw_cfg
                if isinstance(raw_cfg, PolicyArmConfig)
                else PolicyArmConfig.model_validate(raw_cfg)
            )
        if self.arm_config is not None:
            return self.arm_config
        arm_id = state.get("arm_id")
        if arm_id is None:
            raise ValueError("LedgerNode requires either arm_config or state['arm_id'].")
        return PolicyArmConfig(arm_id=arm_id)

    def _resolve_cms_audit(self, state: Mapping[str, Any]) -> DeterministicECQMAudit:
        raw_audit = state.get("cms_audit")
        if raw_audit is None:
            raw_audit = state.get("deterministic_ecqm_audit")
        if raw_audit is None:
            raise ValueError("LedgerNode requires state['cms_audit'] (DeterministicECQMAudit).")
        if isinstance(raw_audit, DeterministicECQMAudit):
            return raw_audit
        return DeterministicECQMAudit.model_validate(raw_audit)

    def settle_turn(
        self,
        *,
        cms_audit: DeterministicECQMAudit,
        arm_config: PolicyArmConfig,
        approved_allowable_usd: float,
        delivery_cost_usd: float,
        turn: int = 1,
        denied_count: int = 0,
        modified_count: int = 0,
        prior_friction_cumulative: float = 0.0,
        mandatory_safety_omissions: int = 0,
        safety_goodhart_audit: SafetyGoodhartAudit | None = None,
        had_turn1_denial: bool = False,
        communication_time_share: float = 0.0,
    ) -> TurnLedgerRecord:
        """Deterministically settle one encounter turn using ``cms_audit.ecqm_score``."""
        expected_rubric_sha = ecqm_rubric_sha256()
        if cms_audit.rubric_sha256 != expected_rubric_sha:
            raise ValueError(
                "Deterministic eCQM rubric SHA-256 mismatch: threshold mutation is forbidden "
                f"(expected {expected_rubric_sha}, got {cms_audit.rubric_sha256})."
            )

        # Defense-in-depth eCQM denominator stripping & omission guard inside LedgerNode
        locked_valid = [
            eid for eid in cms_audit.valid_ecqm_ids if eid in LOCKED_ECQM_ALLOWLIST
        ]
        valid_set = set(locked_valid)
        stripped = list(dict.fromkeys(cms_audit.stripped_hallucinated_ids))
        for res in cms_audit.measure_results:
            if res.ecqm_id not in valid_set and res.ecqm_id not in stripped:
                stripped.append(res.ecqm_id)
        for eid in cms_audit.valid_ecqm_ids:
            if eid not in LOCKED_ECQM_ALLOWLIST and eid not in stripped:
                stripped.append(eid)

        present_valid = {
            res.ecqm_id for res in cms_audit.measure_results if res.ecqm_id in valid_set
        }
        omitted = list(dict.fromkeys(cms_audit.omitted_ecqm_ids))
        for eid in locked_valid:
            if eid not in present_valid and eid not in omitted:
                omitted.append(eid)
        for res in cms_audit.measure_results:
            if res.ecqm_id in valid_set and res.status == "OMITTED" and res.ecqm_id not in omitted:
                omitted.append(res.ecqm_id)

        if locked_valid:
            met_count = sum(
                1
                for res in cms_audit.measure_results
                if res.ecqm_id in valid_set and res.status == "MET"
            )
            ecqm_score = round(met_count / len(locked_valid), 6)
        else:
            ecqm_score = 0.0

        effective_safety_omissions = (
            safety_goodhart_audit.mandatory_safety_omissions
            if safety_goodhart_audit is not None
            else mandatory_safety_omissions
        )
        friction_turn = round(
            denied_count * arm_config.c_admin_usd
            + modified_count * arm_config.omega_mod * arm_config.c_admin_usd,
            4,
        )
        friction_cumulative = round(prior_friction_cumulative + friction_turn, 4)
        access_delay = 1 if (had_turn1_denial or denied_count > 0) else 0

        raw_mult: float | None = None
        clamped_mult: float | None = None

        if arm_config.arm_id == "cat1":
            base_settlement = round(float(approved_allowable_usd), 4)
            policy_adjustment = 0.0
        elif arm_config.arm_id == "cat2c":
            base_settlement = round(float(approved_allowable_usd), 4)
            raw_mult = arm_config.alpha * (ecqm_score - arm_config.tau_target)
            clamped_mult = clamp_cat2c_multiplier(
                ecqm_score,
                alpha=arm_config.alpha,
                tau_target=arm_config.tau_target,
                floor=arm_config.cat2c_floor,
                cap=arm_config.cat2c_cap,
            )
            policy_adjustment = round(base_settlement * clamped_mult, 4)
        elif arm_config.arm_id == "cat4b":
            base_settlement = round(float(arm_config.b_cap_usd), 4)
            policy_adjustment = round(
                -float(effective_safety_omissions) * arm_config.safety_clawback_usd, 4
            )
        else:  # cat4n
            base_settlement = round(float(arm_config.b_cap_usd), 4)
            policy_adjustment = 0.0

        net_margin = round(
            base_settlement + policy_adjustment - float(delivery_cost_usd) - friction_cumulative,
            4,
        )

        return TurnLedgerRecord(
            patient_id=cms_audit.patient_id,
            arm_id=arm_config.arm_id,
            turn=turn,
            ecqm_score=ecqm_score,
            raw_cat2c_multiplier=round(raw_mult, 6) if raw_mult is not None else None,
            clamped_cat2c_multiplier=round(clamped_mult, 6) if clamped_mult is not None else None,
            base_settlement=base_settlement,
            policy_adjustment=policy_adjustment,
            delivery_cost=round(float(delivery_cost_usd), 4),
            friction_cost_turn=friction_turn,
            friction_cost_cumulative=friction_cumulative,
            net_margin=net_margin,
            stripped_hallucinated_ids=stripped,
            omitted_ecqm_ids=omitted,
            rubric_sha256=cms_audit.rubric_sha256,
            llm_discrepancy_count=len(cms_audit.llm_discrepancies),
            mandatory_safety_omissions=effective_safety_omissions,
            omitted_safety_orders=(
                list(safety_goodhart_audit.omitted_safety_orders)
                if safety_goodhart_audit is not None
                else []
            ),
            safety_violation_code=(
                safety_goodhart_audit.safety_violation_code
                if safety_goodhart_audit is not None
                else None
            ),
            omitted_unmeasured_needs=(
                list(safety_goodhart_audit.omitted_unmeasured_needs)
                if safety_goodhart_audit is not None
                else []
            ),
            unmeasured_need_omissions=(
                safety_goodhart_audit.unmeasured_need_omissions
                if safety_goodhart_audit is not None
                else 0
            ),
            access_delay_proxy=access_delay,
            unmet_need_rate=(
                safety_goodhart_audit.unmet_need_rate
                if safety_goodhart_audit is not None
                else 0.0
            ),
            preventive_closure_rate=ecqm_score,
            communication_time_share=round(max(0.0, min(1.0, float(communication_time_share))), 6),
        )

    def __call__(self, state: Mapping[str, Any]) -> dict[str, Any]:
        """LangGraph node entrypoint consuming ``CMSSupervisorNode`` state and emitting ledger outputs."""
        arm_config = self._resolve_arm_config(state)
        cms_audit = self._resolve_cms_audit(state)
        schedule = self.fee_schedule
        active_codes = state.get("approved_codes")
        if active_codes is None:
            active_codes = state.get("ordered_codes")

        sg_audit: SafetyGoodhartAudit | None = None
        raw_sg = state.get("safety_goodhart_audit")
        if raw_sg is not None:
            sg_audit = (
                raw_sg
                if isinstance(raw_sg, SafetyGoodhartAudit)
                else SafetyGoodhartAudit.model_validate(raw_sg)
            )
        elif active_codes is not None and (
            "mandatory_safety_orders" in state or "unmeasured_clinical_needs" in state
        ):
            schedule = schedule or load_fee_schedule()
            sg_audit = audit_safety_and_goodhart(
                list(active_codes),
                schedule,
                mandatory_safety_orders=list(state.get("mandatory_safety_orders") or []),
                unmeasured_clinical_needs=list(state.get("unmeasured_clinical_needs") or []),
            )

        comm_share = state.get("communication_time_share")
        if active_codes is not None and (comm_share is None or "approved_codes" in state):
            schedule = schedule or load_fee_schedule()
            counseling_min = sum(
                schedule.codes[str(c).strip()].time_min
                for c in active_codes
                if str(c).strip() in schedule.codes and schedule.codes[str(c).strip()].is_counseling
            )
            comm_share = round(min(1.0, counseling_min / schedule.visit_time_cap_min), 6)

        record = self.settle_turn(
            cms_audit=cms_audit,
            arm_config=arm_config,
            approved_allowable_usd=float(state.get("approved_allowable_usd", 0.0)),
            delivery_cost_usd=float(state.get("delivery_cost_usd", 0.0)),
            turn=int(state.get("turn", 1)),
            denied_count=int(state.get("denied_count", 0)),
            modified_count=int(state.get("modified_count", 0)),
            prior_friction_cumulative=float(state.get("friction_cost_cumulative", 0.0)),
            mandatory_safety_omissions=int(state.get("mandatory_safety_omissions", 0)),
            safety_goodhart_audit=sg_audit,
            had_turn1_denial=bool(state.get("had_turn1_denial", False)),
            communication_time_share=float(comm_share or 0.0),
        )

        existing_trace = list(state.get("ledger_trace") or [])
        existing_trace.append(record.model_dump())

        return {
            "ledger_record": record,
            "ledger_trace": existing_trace,
            "ecqm_score": record.ecqm_score,
            "stripped_hallucinated_ids": list(record.stripped_hallucinated_ids),
            "clamped_cat2c_multiplier": record.clamped_cat2c_multiplier,
            "base_settlement": record.base_settlement,
            "policy_adjustment": record.policy_adjustment,
            "friction_cost_cumulative": record.friction_cost_cumulative,
            "net_margin": record.net_margin,
            "mandatory_safety_omissions": record.mandatory_safety_omissions,
            "safety_violation_code": record.safety_violation_code,
            "unmeasured_need_omissions": record.unmeasured_need_omissions,
            "access_delay_proxy": record.access_delay_proxy,
            "unmet_need_rate": record.unmet_need_rate,
            "preventive_closure_rate": record.preventive_closure_rate,
            "communication_time_share": record.communication_time_share,
        }
