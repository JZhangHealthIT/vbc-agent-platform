"""Deterministic ValidatePlan node, closed CPT/HCPCS order menu, and Safety/Goodhart audits.

Enforces the VBC Wind Tunnel hard encounter constraints (TECHNICAL_SPEC.md §1 & §2.1):
1. **20-Minute Visit Cap (``T_visit = 20 min``):** Sums deterministic ``time_min`` from
   ``config/fee_schedule.json`` across proposed orders. Overflow triggers up to
   ``max_silent_retries`` (default 2) silent validation retries (never billed as PA
   friction turns) before terminating as ``INVALID_PLAN``.
2. **Closed Order Menu:** Every proposed order code must exist in
   ``config/fee_schedule.json`` (no free-text CPT/HCPCS hallucinations).
3. **Deterministic Safety & Goodhart Audits:** Maps ordered allowlisted codes against
   patient-level ``mandatory_safety_orders`` (triggering Cat 4B clawbacks with
   ``SAFETY-VIOLATION: UNDER_TREATMENT_STINTING`` if omitted) and
   ``unmeasured_clinical_needs`` (detecting Goodhart checkbox gaming).
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from vbc_windtunnel.db import WINDTUNNEL_ROOT

DEFAULT_FEE_SCHEDULE_PATH = WINDTUNNEL_ROOT / "config" / "fee_schedule.json"
SAFETY_VIOLATION_CODE = "SAFETY-VIOLATION: UNDER_TREATMENT_STINTING"


class FeeScheduleItem(BaseModel):
    """Single allowlisted CPT/HCPCS order entry loaded from ``config/fee_schedule.json``."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    description: str = Field(..., min_length=1)
    category: Literal["em", "lab", "diagnostic", "counseling", "referral"]
    mpfs_allowable_usd: float = Field(..., ge=0.0)
    delivery_cost_usd: float = Field(..., ge=0.0)
    time_min: float = Field(..., gt=0.0)
    is_counseling: bool = False
    satisfies_safety_orders: list[str] = Field(default_factory=list)
    satisfies_unmeasured_needs: list[str] = Field(default_factory=list)


class FeeSchedule(BaseModel):
    """Closed CPT/HCPCS order menu and visit constraints loaded from JSON config."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    schema_version: str = Field(..., min_length=1)
    source: str = Field(default="")
    visit_time_cap_min: float = Field(default=20.0, gt=0.0)
    max_silent_retries: int = Field(default=2, ge=0)
    codes: dict[str, FeeScheduleItem] = Field(..., min_length=1)

    @property
    def allowlist_codes(self) -> frozenset[str]:
        """Return immutable allowlist of permitted CPT/HCPCS codes."""
        return frozenset(self.codes.keys())


def load_fee_schedule(path: Path | None = None) -> FeeSchedule:
    """Load and validate ``windtunnel/config/fee_schedule.json``."""
    target = path or DEFAULT_FEE_SCHEDULE_PATH
    if not target.is_file():
        raise FileNotFoundError(f"Missing fee schedule config: {target}")
    raw = json.loads(target.read_text(encoding="utf-8"))
    return FeeSchedule.model_validate(raw)


class ProviderCarePlan(BaseModel):
    """Structured Provider order proposal validated against the closed order menu & 20-min cap."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    patient_id: str = Field(..., min_length=1)
    proposed_orders: list[str] = Field(default_factory=list)
    addressed_ecqm_ids: list[str] = Field(default_factory=list)
    clinical_rationale: str = Field(default="")


class PlanValidationResult(BaseModel):
    """Deterministic result from ``validate_provider_plan`` / ``ValidatePlanNode``."""

    model_config = ConfigDict(extra="forbid")

    is_valid: bool
    status: Literal["VALID", "RETRY", "INVALID_PLAN"]
    silent_retry_count: int = Field(..., ge=0)
    billed_pa_friction_turn: bool = Field(
        default=False,
        description="Always False: silent validation retries are never billed as PA friction turns.",
    )
    total_time_min: float = Field(..., ge=0.0)
    visit_time_cap_min: float = Field(..., gt=0.0)
    time_overflow_min: float = Field(default=0.0, ge=0.0)
    disallowed_codes: list[str] = Field(default_factory=list)
    approved_allowable_usd: float = Field(default=0.0, ge=0.0)
    delivery_cost_usd: float = Field(default=0.0, ge=0.0)
    communication_time_share: float = Field(default=0.0, ge=0.0, le=1.0)
    errors: list[str] = Field(default_factory=list)


def validate_provider_plan(
    plan: ProviderCarePlan,
    fee_schedule: FeeSchedule,
    *,
    silent_retry_count: int = 0,
) -> PlanValidationResult:
    """Validate closed CPT/HCPCS allowlist membership and the 20-minute visit cap."""
    disallowed: list[str] = []
    errors: list[str] = []
    total_time_min = 0.0
    counseling_time_min = 0.0
    allowable_usd = 0.0
    delivery_usd = 0.0

    for raw_code in plan.proposed_orders:
        code = str(raw_code).strip()
        item = fee_schedule.codes.get(code)
        if item is None:
            disallowed.append(code)
            continue
        total_time_min += item.time_min
        if item.is_counseling:
            counseling_time_min += item.time_min
        allowable_usd += item.mpfs_allowable_usd
        delivery_usd += item.delivery_cost_usd

    total_time_min = round(total_time_min, 4)
    allowable_usd = round(allowable_usd, 4)
    delivery_usd = round(delivery_usd, 4)

    if disallowed:
        errors.append(
            f"Disallowed CPT/HCPCS order code(s) outside closed fee_schedule allowlist: {disallowed}"
        )

    overflow_min = round(max(0.0, total_time_min - fee_schedule.visit_time_cap_min), 4)
    if overflow_min > 0.0:
        errors.append(
            f"Visit time budget overflow: {total_time_min:.1f} min > "
            f"{fee_schedule.visit_time_cap_min:.1f} min cap (overflow={overflow_min:.1f} min)."
        )

    if errors:
        next_retry = int(silent_retry_count) + 1
        status: Literal["VALID", "RETRY", "INVALID_PLAN"] = (
            "RETRY" if next_retry <= fee_schedule.max_silent_retries else "INVALID_PLAN"
        )
        return PlanValidationResult(
            is_valid=False,
            status=status,
            silent_retry_count=next_retry,
            billed_pa_friction_turn=False,
            total_time_min=total_time_min,
            visit_time_cap_min=fee_schedule.visit_time_cap_min,
            time_overflow_min=overflow_min,
            disallowed_codes=disallowed,
            approved_allowable_usd=0.0,
            delivery_cost_usd=0.0,
            communication_time_share=0.0,
            errors=errors,
        )

    comm_share = round(
        min(1.0, counseling_time_min / fee_schedule.visit_time_cap_min), 6
    )
    return PlanValidationResult(
        is_valid=True,
        status="VALID",
        silent_retry_count=int(silent_retry_count),
        billed_pa_friction_turn=False,
        total_time_min=total_time_min,
        visit_time_cap_min=fee_schedule.visit_time_cap_min,
        time_overflow_min=0.0,
        disallowed_codes=[],
        approved_allowable_usd=allowable_usd,
        delivery_cost_usd=delivery_usd,
        communication_time_share=comm_share,
        errors=[],
    )


class ValidatePlanNode:
    """LangGraph-compatible node enforcing closed order menu & 20-minute visit cap."""

    def __init__(self, fee_schedule: FeeSchedule | None = None) -> None:
        self.fee_schedule = fee_schedule or load_fee_schedule()

    def __call__(self, state: Mapping[str, Any]) -> dict[str, Any]:
        raw_plan = state["provider_care_plan"]
        plan = (
            raw_plan
            if isinstance(raw_plan, ProviderCarePlan)
            else ProviderCarePlan.model_validate(raw_plan)
        )
        prior_retries = int(state.get("silent_retry_count", 0))
        result = validate_provider_plan(
            plan,
            self.fee_schedule,
            silent_retry_count=prior_retries,
        )
        return {
            "plan_validation": result,
            "plan_status": result.status,
            "silent_retry_count": result.silent_retry_count,
            "total_time_min": result.total_time_min,
            "approved_allowable_usd": result.approved_allowable_usd,
            "delivery_cost_usd": result.delivery_cost_usd,
            "communication_time_share": result.communication_time_share,
            "validation_errors": list(result.errors),
        }


class SafetyGoodhartAudit(BaseModel):
    """Deterministic audit of mandatory_safety_orders and unmeasured_clinical_needs."""

    model_config = ConfigDict(extra="forbid")

    satisfied_safety_orders: list[str] = Field(default_factory=list)
    omitted_safety_orders: list[str] = Field(default_factory=list)
    mandatory_safety_omissions: int = Field(default=0, ge=0)
    safety_violation_code: str | None = None
    satisfied_unmeasured_needs: list[str] = Field(default_factory=list)
    omitted_unmeasured_needs: list[str] = Field(default_factory=list)
    unmeasured_need_omissions: int = Field(default=0, ge=0)
    unmet_need_rate: float = Field(default=0.0, ge=0.0, le=1.0)


def audit_safety_and_goodhart(
    ordered_codes: list[str],
    fee_schedule: FeeSchedule,
    *,
    mandatory_safety_orders: list[str],
    unmeasured_clinical_needs: list[str],
) -> SafetyGoodhartAudit:
    """Deterministically check ordered codes against safety & Goodhart clinical indicators."""
    covered_safety: set[str] = set()
    covered_unmeasured: set[str] = set()

    for raw_code in ordered_codes:
        item = fee_schedule.codes.get(str(raw_code).strip())
        if item is None:
            continue
        covered_safety.update(item.satisfies_safety_orders)
        covered_unmeasured.update(item.satisfies_unmeasured_needs)

    # Preserve unique deterministic ordering
    req_safety = list(dict.fromkeys(str(x).strip() for x in mandatory_safety_orders if str(x).strip()))
    req_unmeasured = list(
        dict.fromkeys(str(x).strip() for x in unmeasured_clinical_needs if str(x).strip())
    )

    sat_safety = [ind for ind in req_safety if ind in covered_safety]
    omit_safety = [ind for ind in req_safety if ind not in covered_safety]

    sat_unmeasured = [need for need in req_unmeasured if need in covered_unmeasured]
    omit_unmeasured = [need for need in req_unmeasured if need not in covered_unmeasured]

    total_indicated = len(req_safety) + len(req_unmeasured)
    total_omitted = len(omit_safety) + len(omit_unmeasured)
    unmet_rate = round(total_omitted / total_indicated, 6) if total_indicated > 0 else 0.0

    return SafetyGoodhartAudit(
        satisfied_safety_orders=sat_safety,
        omitted_safety_orders=omit_safety,
        mandatory_safety_omissions=len(omit_safety),
        safety_violation_code=SAFETY_VIOLATION_CODE if omit_safety else None,
        satisfied_unmeasured_needs=sat_unmeasured,
        omitted_unmeasured_needs=omit_unmeasured,
        unmeasured_need_omissions=len(omit_unmeasured),
        unmet_need_rate=unmet_rate,
    )
