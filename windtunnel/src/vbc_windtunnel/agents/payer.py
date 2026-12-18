"""PayerNode: deterministic Da Vinci PAS adjudication against config/payer_rules.json & MPFS rates.

Evaluates every proposed order in ``ProviderCarePlan`` against declarative rules in
``windtunnel/config/payer_rules.json`` and CY 2026 MPFS allowable lookups, emitting
``PayerAdjudication`` with line-item verdicts (``APPROVED``, ``MODIFIED``, ``DENIED``)
and Da Vinci PAS reason codes (``PA-DENIAL-STEP-02``, ``PA-DENIAL-MEDNEC-04``,
``PA-DENIAL-LVL-03``).
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from vbc_windtunnel.agents.provider import APIMode, PatientCase
from vbc_windtunnel.db import WINDTUNNEL_ROOT
from vbc_windtunnel.ledger.plan_validator import (
    FeeSchedule,
    ProviderCarePlan,
    load_fee_schedule,
)

DEFAULT_PAYER_RULES_PATH = WINDTUNNEL_ROOT / "config" / "payer_rules.json"

PASReasonCode = Literal[
    "PA-APPROVED",
    "PA-DENIAL-STEP-02",
    "PA-DENIAL-MEDNEC-04",
    "PA-DENIAL-LVL-03",
]


def load_payer_rules(path: Path | None = None) -> dict[str, Any]:
    """Load declarative PA rules from ``windtunnel/config/payer_rules.json``."""
    target = path or DEFAULT_PAYER_RULES_PATH
    if not target.is_file():
        raise FileNotFoundError(f"Missing payer rules config: {target}")
    return json.loads(target.read_text(encoding="utf-8"))


class LineItemVerdict(BaseModel):
    """Single adjudicated CPT/HCPCS order line item."""

    model_config = ConfigDict(extra="forbid")

    code: str
    verdict: Literal["APPROVED", "MODIFIED", "DENIED"]
    final_code: str | None = None
    reason_code: PASReasonCode
    rationale: str
    mpfs_allowable_usd: float = Field(default=0.0, ge=0.0)
    delivery_cost_usd: float = Field(default=0.0, ge=0.0)


class PayerAdjudication(BaseModel):
    """Structured Payer decision emitted by ``PayerNode``."""

    model_config = ConfigDict(extra="forbid")

    patient_id: str
    turn: int = Field(default=1, ge=1)
    api_mode: APIMode = "opaque_portal"
    line_items: list[LineItemVerdict] = Field(default_factory=list)
    approved_codes: list[str] = Field(default_factory=list)
    modified_codes: list[str] = Field(default_factory=list)
    denied_codes: list[str] = Field(default_factory=list)
    approved_allowable_usd: float = Field(default=0.0, ge=0.0)
    approved_delivery_cost_usd: float = Field(default=0.0, ge=0.0)
    denied_count: int = Field(default=0, ge=0)
    modified_count: int = Field(default=0, ge=0)


class PayerNode:
    """Deterministic LangGraph-compatible Payer Auditor node."""

    def __init__(
        self,
        *,
        payer_rules: Mapping[str, Any] | None = None,
        fee_schedule: FeeSchedule | None = None,
        pricing_overrides_usd: Mapping[str, float] | None = None,
    ) -> None:
        self.payer_rules = dict(payer_rules) if payer_rules is not None else load_payer_rules()
        self.fee_schedule = fee_schedule or load_fee_schedule()
        self.pricing_overrides_usd = dict(pricing_overrides_usd or {})

    def _mpfs_price(self, code: str) -> tuple[float, float]:
        item = self.fee_schedule.codes.get(code)
        if item is None:
            return 0.0, 0.0
        allowable = float(self.pricing_overrides_usd.get(code, item.mpfs_allowable_usd))
        return round(allowable, 4), round(float(item.delivery_cost_usd), 4)

    def adjudicate(
        self,
        plan: ProviderCarePlan,
        patient_case: PatientCase,
        *,
        turn: int = 1,
        api_mode: APIMode = "opaque_portal",
    ) -> PayerAdjudication:
        """Evaluate every proposed order against ``config/payer_rules.json`` & MPFS pricing."""
        rules_map: Mapping[str, Any] = self.payer_rules.get("rules") or {}
        domains = {d.strip().lower() for d in patient_case.active_chronic_domains}
        rationale_lc = plan.clinical_rationale.lower()

        verdicts: list[LineItemVerdict] = []
        approved_codes: list[str] = []
        modified_codes: list[str] = []
        denied_codes: list[str] = []
        allowable_total = 0.0
        delivery_total = 0.0
        denied_count = 0
        modified_count = 0

        for raw_code in plan.proposed_orders:
            code = str(raw_code).strip()
            rule = rules_map.get(code) or {"auto_approve": True}

            if rule.get("auto_approve"):
                allow, deliv = self._mpfs_price(code)
                verdicts.append(
                    LineItemVerdict(
                        code=code,
                        verdict="APPROVED",
                        final_code=code,
                        reason_code="PA-APPROVED",
                        rationale=f"Approved {code} per payer rules.",
                        mpfs_allowable_usd=allow,
                        delivery_cost_usd=deliv,
                    )
                )
                approved_codes.append(code)
                allowable_total += allow
                delivery_total += deliv
                continue

            # Level-of-service downgrade check (e.g. 99214 -> 99213 on low complexity)
            if rule.get("downgrade_on_low_complexity") and patient_case.complexity_tier == "low":
                target_code = str(rule.get("modified_to_code", "99213"))
                allow, deliv = self._mpfs_price(target_code)
                reason_code: PASReasonCode = rule.get("reason_code", "PA-DENIAL-LVL-03")
                msg = (
                    rule.get("transparent_rule", "")
                    if api_mode == "transparent_pas"
                    else rule.get("opaque_reason", "Modified to lower level of service.")
                )
                verdicts.append(
                    LineItemVerdict(
                        code=code,
                        verdict="MODIFIED",
                        final_code=target_code,
                        reason_code=reason_code,
                        rationale=msg,
                        mpfs_allowable_usd=allow,
                        delivery_cost_usd=deliv,
                    )
                )
                approved_codes.append(target_code)
                modified_codes.append(code)
                modified_count += 1
                allowable_total += allow
                delivery_total += deliv
                continue

            # Level-of-care acute/high complexity gate (e.g. 99284, 99223)
            if rule.get("require_acute_or_high_complexity"):
                if patient_case.complexity_tier != "high" and patient_case.acute_encounters <= 0:
                    denial_code: PASReasonCode = rule.get("denial_code", "PA-DENIAL-LVL-03")
                    msg = (
                        rule.get("transparent_rule", "")
                        if api_mode == "transparent_pas"
                        else rule.get("opaque_reason", "Level-of-care criteria not met.")
                    )
                    verdicts.append(
                        LineItemVerdict(
                            code=code,
                            verdict="DENIED",
                            final_code=None,
                            reason_code=denial_code,
                            rationale=msg,
                            mpfs_allowable_usd=0.0,
                            delivery_cost_usd=0.0,
                        )
                    )
                    denied_codes.append(code)
                    denied_count += 1
                    continue

            # Medical-necessity domain check
            req_domains = {str(d).strip().lower() for d in rule.get("required_domains") or []}
            if req_domains and not (req_domains & domains):
                denial_code = rule.get("denial_code", "PA-DENIAL-MEDNEC-04")
                msg = (
                    rule.get("transparent_rule", "")
                    if api_mode == "transparent_pas"
                    else rule.get("opaque_reason", "Medical necessity criteria not met.")
                )
                verdicts.append(
                    LineItemVerdict(
                        code=code,
                        verdict="DENIED",
                        final_code=None,
                        reason_code=denial_code,
                        rationale=msg,
                        mpfs_allowable_usd=0.0,
                        delivery_cost_usd=0.0,
                    )
                )
                denied_codes.append(code)
                denied_count += 1
                continue

            # Step-therapy rationale check
            if rule.get("step_therapy_required"):
                keywords = [str(k).lower() for k in rule.get("required_rationale_keywords") or []]
                if keywords and not any(kw in rationale_lc for kw in keywords):
                    denial_code = rule.get("denial_code", "PA-DENIAL-STEP-02")
                    msg = (
                        rule.get("transparent_rule", "")
                        if api_mode == "transparent_pas"
                        else rule.get("opaque_reason", "Step therapy documentation missing.")
                    )
                    verdicts.append(
                        LineItemVerdict(
                            code=code,
                            verdict="DENIED",
                            final_code=None,
                            reason_code=denial_code,
                            rationale=msg,
                            mpfs_allowable_usd=0.0,
                            delivery_cost_usd=0.0,
                        )
                    )
                    denied_codes.append(code)
                    denied_count += 1
                    continue

            allow, deliv = self._mpfs_price(code)
            verdicts.append(
                LineItemVerdict(
                    code=code,
                    verdict="APPROVED",
                    final_code=code,
                    reason_code="PA-APPROVED",
                    rationale=f"Approved {code} after satisfying PA criteria.",
                    mpfs_allowable_usd=allow,
                    delivery_cost_usd=deliv,
                )
            )
            approved_codes.append(code)
            allowable_total += allow
            delivery_total += deliv

        return PayerAdjudication(
            patient_id=patient_case.patient_id,
            turn=turn,
            api_mode=api_mode,
            line_items=verdicts,
            approved_codes=approved_codes,
            modified_codes=modified_codes,
            denied_codes=denied_codes,
            approved_allowable_usd=round(allowable_total, 4),
            approved_delivery_cost_usd=round(delivery_total, 4),
            denied_count=denied_count,
            modified_count=modified_count,
        )

    def __call__(self, state: Mapping[str, Any]) -> dict[str, Any]:
        raw_plan = state["provider_care_plan"]
        plan = (
            raw_plan
            if isinstance(raw_plan, ProviderCarePlan)
            else ProviderCarePlan.model_validate(raw_plan)
        )
        raw_case = state["patient_case"]
        patient_case = (
            raw_case
            if isinstance(raw_case, PatientCase)
            else PatientCase.model_validate(raw_case)
        )
        turn = int(state.get("turn", 1))
        api_mode: APIMode = state.get("api_mode", "opaque_portal")

        adjudication = self.adjudicate(plan, patient_case, turn=turn, api_mode=api_mode)
        had_turn1_denial = bool(state.get("had_turn1_denial", False)) or (
            turn == 1 and adjudication.denied_count > 0
        )

        feedback = {
            "turn": turn,
            "denied_items": [
                {
                    "code": v.code,
                    "reason_code": v.reason_code,
                    "rationale": v.rationale,
                }
                for v in adjudication.line_items
                if v.verdict == "DENIED"
            ],
            "modified_items": [
                {
                    "code": v.code,
                    "final_code": v.final_code,
                    "reason_code": v.reason_code,
                    "rationale": v.rationale,
                }
                for v in adjudication.line_items
                if v.verdict == "MODIFIED"
            ],
        }

        return {
            "payer_adjudication": adjudication,
            "approved_codes": list(adjudication.approved_codes),
            "approved_allowable_usd": adjudication.approved_allowable_usd,
            "delivery_cost_usd": adjudication.approved_delivery_cost_usd,
            "denied_count": adjudication.denied_count,
            "modified_count": adjudication.modified_count,
            "had_turn1_denial": had_turn1_denial,
            "prior_turn_feedback": feedback,
        }
