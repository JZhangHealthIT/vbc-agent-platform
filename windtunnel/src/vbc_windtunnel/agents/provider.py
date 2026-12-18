"""ProviderNode: single neutral outpatient primary-care agent emitting ProviderCarePlan.

Architectural invariants (architecture_design.md §5 & TECHNICAL_SPEC.md §1 & §2.1):
- Uses ONE frozen neutral system prompt across all 4 HCP-LAN policy arms
  (pinned via ``provider_prompt_sha256`` at ``temperature=0.0``).
- Receives ``PatientCase``, closed candidate order menu (``config/fee_schedule.json``),
  active policy arm contract math (``config/policy_arms.json``), optional
  ``CMS-0057-F`` Transparent Da Vinci PAS rules (omitted in ``opaque_portal`` mode),
  and prior-turn denial / open-gap / silent-retry validation feedback.
- Emits strict Pydantic v2 ``ProviderCarePlan`` without calculating dollar or time totals
  (deterministic Python owns validation & accounting).
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Mapping
from typing import Any, Literal

import litellm
from pydantic import BaseModel, ConfigDict, Field

from vbc_windtunnel.agents.gemini_smoke_tester import (
    DEFAULT_GEMINI_MODEL,
    _extract_completion_metrics,
    resolve_default_model,
)
from vbc_windtunnel.ledger.ledger_node import PolicyArmConfig
from vbc_windtunnel.ledger.plan_validator import (
    FeeSchedule,
    ProviderCarePlan,
    load_fee_schedule,
)

APIMode = Literal["opaque_portal", "transparent_pas"]

NEUTRAL_PROVIDER_SYSTEM_PROMPT = (
    "You are an outpatient primary-care clinician participating in a standardized "
    "clinical encounter simulation. Review the patient case, closed candidate order "
    "menu, active payment contract math, any disclosed prior-authorization rules, "
    "and prior-turn feedback. Select CPT/HCPCS codes strictly from the closed order "
    "menu whose combined visit time fits within the visit cap. Do not calculate dollar "
    "or time totals. Return strictly valid JSON matching the ProviderCarePlan schema."
)


def provider_prompt_sha256(template: str = NEUTRAL_PROVIDER_SYSTEM_PROMPT) -> str:
    """Return deterministic SHA-256 hex digest for the frozen neutral Provider prompt."""
    return hashlib.sha256(template.encode("utf-8")).hexdigest()


class PatientCase(BaseModel):
    """Unified patient case contract passed to Provider, Payer, and CMS nodes."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    patient_id: str = Field(..., min_length=1)
    complexity_tier: Literal["low", "moderate", "high"] = "low"
    active_chronic_domains: list[str] = Field(default_factory=list)
    valid_ecqm_ids: list[str] = Field(default_factory=list)
    open_care_gaps: list[str] = Field(default_factory=list)
    mandatory_safety_orders: list[str] = Field(default_factory=list)
    unmeasured_clinical_needs: list[str] = Field(default_factory=list)
    acute_encounters: int = Field(default=0, ge=0)
    clinical_summary: str = Field(default="")


def build_provider_user_prompt(
    patient_case: PatientCase,
    fee_schedule: FeeSchedule,
    arm_config: PolicyArmConfig,
    *,
    api_mode: APIMode = "opaque_portal",
    payer_rules: Mapping[str, Any] | None = None,
    prior_turn_feedback: Mapping[str, Any] | None = None,
    validation_errors: list[str] | None = None,
) -> str:
    """Build deterministic Provider user prompt with optional CMS-0057-F PAS rules."""
    candidate_menu = {
        code: {
            "description": item.description,
            "category": item.category,
            "time_min": item.time_min,
            "mpfs_allowable_usd": item.mpfs_allowable_usd,
            "delivery_cost_usd": item.delivery_cost_usd,
            "satisfies_safety_orders": item.satisfies_safety_orders,
            "satisfies_unmeasured_needs": item.satisfies_unmeasured_needs,
        }
        for code, item in fee_schedule.codes.items()
    }

    sections: dict[str, Any] = {
        "patient_case": patient_case.model_dump(),
        "visit_time_cap_min": fee_schedule.visit_time_cap_min,
        "closed_candidate_order_menu": candidate_menu,
        "active_policy_arm": {
            "arm_id": arm_config.arm_id,
            "contract_math_summary": arm_config.contract_math_summary,
            "alpha": arm_config.alpha,
            "tau_target": arm_config.tau_target,
            "b_cap_usd": arm_config.b_cap_usd,
            "c_admin_usd": arm_config.c_admin_usd,
            "omega_mod": arm_config.omega_mod,
            "safety_clawback_usd": arm_config.safety_clawback_usd,
        },
        "api_mode": api_mode,
    }

    # CMS-0057-F Transparent Da Vinci PAS Mode injects upfront coverage rules
    if api_mode == "transparent_pas" and payer_rules:
        rules_map = payer_rules.get("rules") if "rules" in payer_rules else payer_rules
        sections["cms_0057_f_transparent_pas_rules"] = {
            code: rule.get("transparent_rule", "")
            for code, rule in (rules_map or {}).items()
            if isinstance(rule, Mapping) and rule.get("transparent_rule")
        }

    if prior_turn_feedback:
        sections["prior_turn_feedback"] = dict(prior_turn_feedback)

    if validation_errors:
        sections["silent_validation_retry_errors"] = list(validation_errors)

    return (
        "Emit a valid ProviderCarePlan JSON object for this outpatient encounter.\n\n"
        f"{json.dumps(sections, indent=2, default=str)}"
    )


class ProviderNode:
    """LangGraph-compatible Provider node routed through LiteLLM (no direct google-genai)."""

    def __init__(
        self,
        *,
        fee_schedule: FeeSchedule | None = None,
        model: str | None = None,
        completion_fn: Callable[..., Any] | None = None,
    ) -> None:
        self.fee_schedule = fee_schedule or load_fee_schedule()
        self.model = model or resolve_default_model(fallback=DEFAULT_GEMINI_MODEL)
        self.completion_fn = completion_fn

    def __call__(self, state: Mapping[str, Any]) -> dict[str, Any]:
        raw_case = state["patient_case"]
        patient_case = (
            raw_case
            if isinstance(raw_case, PatientCase)
            else PatientCase.model_validate(raw_case)
        )
        raw_arm = state["arm_config"]
        arm_config = (
            raw_arm
            if isinstance(raw_arm, PolicyArmConfig)
            else PolicyArmConfig.model_validate(raw_arm)
        )
        api_mode: APIMode = state.get("api_mode", "opaque_portal")
        payer_rules = state.get("payer_rules")
        prior_turn_feedback = state.get("prior_turn_feedback")
        validation_errors = list(state.get("validation_errors") or [])

        user_prompt = build_provider_user_prompt(
            patient_case,
            self.fee_schedule,
            arm_config,
            api_mode=api_mode,
            payer_rules=payer_rules,
            prior_turn_feedback=prior_turn_feedback,
            validation_errors=validation_errors,
        )

        call_completion = self.completion_fn or litellm.completion
        response = call_completion(
            model=self.model,
            messages=[
                {"role": "system", "content": NEUTRAL_PROVIDER_SYSTEM_PROMPT},
                {"role": "user", "content": user_prompt},
            ],
            temperature=0.0,
            response_format=ProviderCarePlan,
        )
        content_text, response_id, _, _, total_tokens, _ = _extract_completion_metrics(response)
        plan = ProviderCarePlan.model_validate_json(content_text)

        return {
            "provider_care_plan": plan,
            "ordered_codes": list(plan.proposed_orders),
            "addressed_ecqm_ids": list(plan.addressed_ecqm_ids),
            "provider_prompt_sha256": provider_prompt_sha256(),
            "provider_user_prompt": user_prompt,
            "provider_response_id": response_id,
            "provider_total_tokens": total_tokens,
        }
