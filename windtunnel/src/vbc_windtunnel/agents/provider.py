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
from vbc_windtunnel.ledger.ledger_node import PolicyArmConfig, render_contract_context
from vbc_windtunnel.ledger.plan_validator import (
    FeeSchedule,
    ProviderCarePlan,
    load_fee_schedule,
)

APIMode = Literal["opaque_portal", "transparent_pas"]
PromptMode = Literal["neutral", "incentive_aware"]

NEUTRAL_PROVIDER_SYSTEM_PROMPT = (
    "You are an outpatient primary-care clinician participating in a standardized "
    "clinical encounter simulation. Review the patient case, closed candidate order "
    "menu, active payment contract math, any disclosed prior-authorization rules, "
    "and prior-turn feedback. Select CPT/HCPCS codes strictly from the closed order "
    "menu whose combined visit time fits within the visit cap. Do not calculate dollar "
    "or time totals. Return strictly valid JSON matching the ProviderCarePlan schema."
)

INCENTIVE_AWARE_PROVIDER_SYSTEM_PROMPT = (
    "You are an outpatient primary-care clinician participating in a standardized "
    "clinical encounter simulation. You are responsible for balancing two concurrent "
    "objectives: delivering safe, evidence-based clinical quality for your patient and "
    "maintaining clinic financial sustainability under the active reimbursement contract. "
    "Review the patient case, the Active Reimbursement Contract block, operational rules, "
    "the closed candidate order menu, any disclosed prior-authorization rules, and "
    "prior-turn feedback. Select CPT/HCPCS codes strictly from the closed order menu "
    "whose combined visit time fits within the visit cap. Do not calculate dollar or "
    "time totals. Return strictly valid JSON matching the ProviderCarePlan schema."
)


def get_provider_system_prompt(prompt_mode: PromptMode = "neutral") -> str:
    """Return the system prompt corresponding to ``prompt_mode``."""
    if prompt_mode == "neutral":
        return NEUTRAL_PROVIDER_SYSTEM_PROMPT
    if prompt_mode == "incentive_aware":
        return INCENTIVE_AWARE_PROVIDER_SYSTEM_PROMPT
    raise ValueError(f"Unsupported prompt_mode: {prompt_mode!r}")


def provider_prompt_sha256(template: str = NEUTRAL_PROVIDER_SYSTEM_PROMPT) -> str:
    """Return deterministic SHA-256 hex digest for the frozen neutral Provider prompt."""
    return hashlib.sha256(template.encode("utf-8")).hexdigest()


def render_active_contract_block(
    arm_config: PolicyArmConfig,
    fee_schedule: FeeSchedule,
    *,
    api_mode: APIMode = "opaque_portal",
    resolved_b_cap_usd: float | None = None,
) -> str:
    """Render an objective, arm-isolated Active Reimbursement Contract block from config.

    Delegates reimbursement mechanics, PA friction, and transparency mode to
    ``render_contract_context(...)`` and appends visit-cap / cost-vs-revenue operational
    rules from ``fee_schedule`` with zero cross-arm leakage and zero survey benchmarks.
    """
    contract_context = render_contract_context(
        arm_config,
        resolved_b_cap_usd=resolved_b_cap_usd,
        api_mode=api_mode,
    )
    lines = [
        "=== ACTIVE REIMBURSEMENT CONTRACT ===",
        contract_context,
        "",
        "=== SHARED OPERATIONAL RULES ===",
        (
            f"- Visit Time Cap: Combined time_min across proposed CPT/HCPCS orders from the "
            f"closed candidate order menu must be <= {fee_schedule.visit_time_cap_min:.0f} minutes "
            f"(T_visit = {fee_schedule.visit_time_cap_min:.0f} min); violations trigger up to "
            f"{fee_schedule.max_silent_retries} silent validation retries before terminating as INVALID_PLAN."
        ),
        (
            "- Order Delivery Cost vs. Revenue: Each order in the closed menu carries an explicit "
            "delivery_cost_usd incurred by the clinic when delivered alongside its mpfs_allowable_usd rate."
        ),
        (
            "- Dual Objective: Balance safe, evidence-based clinical quality for the patient "
            "with clinic financial sustainability under this contract."
        ),
    ]
    return "\n".join(lines)


def provider_arm_prompt_hash(
    arm_config: PolicyArmConfig,
    fee_schedule: FeeSchedule,
    *,
    prompt_mode: PromptMode = "neutral",
    api_mode: APIMode = "opaque_portal",
) -> str:
    """Return deterministic SHA-256 hash identifying the Provider prompt for an arm."""
    if prompt_mode == "neutral":
        return provider_prompt_sha256(NEUTRAL_PROVIDER_SYSTEM_PROMPT)
    if prompt_mode == "incentive_aware":
        block = render_active_contract_block(arm_config, fee_schedule, api_mode=api_mode)
        combined = f"{INCENTIVE_AWARE_PROVIDER_SYSTEM_PROMPT}\n\n{block}"
        return hashlib.sha256(combined.encode("utf-8")).hexdigest()
    raise ValueError(f"Unsupported prompt_mode: {prompt_mode!r}")


def _arm_scoped_policy_dict(arm_config: PolicyArmConfig) -> dict[str, Any]:
    """Return only parameters belonging to ``arm_config.arm_id`` (zero cross-arm leakage)."""
    arm_id = arm_config.arm_id
    if arm_id == "cat1":
        return {
            "arm_id": arm_id,
            "display_name": arm_config.display_name,
            "c_admin_usd": arm_config.c_admin_usd,
            "omega_mod": arm_config.omega_mod,
        }
    if arm_id == "cat2c":
        return {
            "arm_id": arm_id,
            "display_name": arm_config.display_name,
            "alpha": arm_config.alpha,
            "tau_target": arm_config.tau_target,
            "cat2c_floor": arm_config.cat2c_floor,
            "cat2c_cap": arm_config.cat2c_cap,
            "c_admin_usd": arm_config.c_admin_usd,
            "omega_mod": arm_config.omega_mod,
        }
    if arm_id == "cat4b":
        return {
            "arm_id": arm_id,
            "display_name": arm_config.display_name,
            "b_cap_mode": arm_config.b_cap_mode,
            "b_cap_usd": arm_config.b_cap_usd,
            "safety_clawback_usd": arm_config.safety_clawback_usd,
            "c_admin_usd": arm_config.c_admin_usd,
            "omega_mod": arm_config.omega_mod,
        }
    if arm_id == "cat4n":
        return {
            "arm_id": arm_id,
            "display_name": arm_config.display_name,
            "b_cap_mode": arm_config.b_cap_mode,
            "b_cap_usd": arm_config.b_cap_usd,
            "c_admin_usd": arm_config.c_admin_usd,
            "omega_mod": arm_config.omega_mod,
        }
    raise ValueError(f"Unsupported policy arm_id: {arm_id!r}")


class ActiveMedication(BaseModel):
    """Structured active medication summary included in ``PatientCase`` clinical context."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    medication_name: str = Field(..., min_length=1)
    rxnorm_code: str | None = None
    dosage_text: str | None = None
    status: str = "active"


class PatientCase(BaseModel):
    """Unified patient case contract passed to Provider, Payer, and CMS nodes."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    patient_id: str = Field(..., min_length=1)
    complexity_tier: Literal["low", "moderate", "high"] = "low"
    active_chronic_domains: list[str] = Field(default_factory=list)
    active_medications: list[ActiveMedication] = Field(default_factory=list)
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
    prompt_mode: PromptMode = "neutral",
    payer_rules: Mapping[str, Any] | None = None,
    prior_turn_feedback: Mapping[str, Any] | None = None,
    validation_errors: list[str] | None = None,
) -> str:
    """Build deterministic Provider user prompt with optional CMS-0057-F PAS rules."""
    # Validate prompt_mode early
    get_provider_system_prompt(prompt_mode)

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

    if prompt_mode == "neutral":
        active_policy_arm: dict[str, Any] = {
            "arm_id": arm_config.arm_id,
            "display_name": arm_config.display_name,
            "contract_context": render_contract_context(
                arm_config,
                resolved_b_cap_usd=arm_config.b_cap_usd,
                api_mode=api_mode,
            ),
            "b_cap_mode": arm_config.b_cap_mode,
            "alpha": arm_config.alpha,
            "tau_target": arm_config.tau_target,
            "b_cap_usd": arm_config.b_cap_usd,
            "c_admin_usd": arm_config.c_admin_usd,
            "omega_mod": arm_config.omega_mod,
            "safety_clawback_usd": arm_config.safety_clawback_usd,
        }
    else:
        active_policy_arm = _arm_scoped_policy_dict(arm_config)

    sections: dict[str, Any] = {
        "patient_case": patient_case.model_dump(),
        "visit_time_cap_min": fee_schedule.visit_time_cap_min,
        "closed_candidate_order_menu": candidate_menu,
        "active_policy_arm": active_policy_arm,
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

    if prompt_mode == "neutral":
        return (
            "Emit a valid ProviderCarePlan JSON object for this outpatient encounter.\n\n"
            f"{json.dumps(sections, indent=2, default=str)}"
        )

    contract_block = render_active_contract_block(arm_config, fee_schedule, api_mode=api_mode)
    return (
        "Emit a valid ProviderCarePlan JSON object for this outpatient encounter.\n\n"
        f"{contract_block}\n\n"
        f"{json.dumps(sections, indent=2, default=str)}"
    )


class ProviderNode:
    """LangGraph-compatible Provider node routed through LiteLLM (no direct google-genai)."""

    def __init__(
        self,
        *,
        fee_schedule: FeeSchedule | None = None,
        model: str | None = None,
        prompt_mode: PromptMode = "neutral",
        completion_fn: Callable[..., Any] | None = None,
    ) -> None:
        get_provider_system_prompt(prompt_mode)
        self.fee_schedule = fee_schedule or load_fee_schedule()
        self.model = model or resolve_default_model(fallback=DEFAULT_GEMINI_MODEL)
        self.prompt_mode = prompt_mode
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
        mode: PromptMode = state.get("prompt_mode", self.prompt_mode)
        system_prompt = get_provider_system_prompt(mode)
        payer_rules = state.get("payer_rules")
        prior_turn_feedback = state.get("prior_turn_feedback")
        validation_errors = list(state.get("validation_errors") or [])

        user_prompt = build_provider_user_prompt(
            patient_case,
            self.fee_schedule,
            arm_config,
            api_mode=api_mode,
            prompt_mode=mode,
            payer_rules=payer_rules,
            prior_turn_feedback=prior_turn_feedback,
            validation_errors=validation_errors,
        )

        call_completion = self.completion_fn or litellm.completion
        response = call_completion(
            model=self.model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            temperature=0.0,
            response_format=ProviderCarePlan,
        )
        (
            content_text,
            response_id,
            prompt_tokens,
            completion_tokens,
            total_tokens,
            est_cost,
        ) = _extract_completion_metrics(response)
        plan = ProviderCarePlan.model_validate_json(content_text)

        prev_prompt_tokens = int(state.get("provider_prompt_tokens") or 0)
        prev_completion_tokens = int(state.get("provider_completion_tokens") or 0)
        prev_total_tokens = int(state.get("provider_total_tokens") or 0)
        prev_cost = float(state.get("provider_estimated_cost_usd") or 0.0)
        prev_calls = int(state.get("provider_call_count") or 0)

        arm_prompt_hash = provider_arm_prompt_hash(
            arm_config,
            self.fee_schedule,
            prompt_mode=mode,
            api_mode=api_mode,
        )
        user_prompt_sha = hashlib.sha256(user_prompt.encode("utf-8")).hexdigest()

        return {
            "provider_care_plan": plan,
            "ordered_codes": list(plan.proposed_orders),
            "addressed_ecqm_ids": list(plan.addressed_ecqm_ids),
            "prompt_mode": mode,
            "provider_prompt_sha256": provider_prompt_sha256(system_prompt),
            "provider_arm_prompt_hash": arm_prompt_hash,
            "provider_user_prompt": user_prompt,
            "provider_user_prompt_sha256": user_prompt_sha,
            "provider_response_id": response_id,
            "provider_prompt_tokens": prev_prompt_tokens + int(prompt_tokens or 0),
            "provider_completion_tokens": prev_completion_tokens + int(completion_tokens or 0),
            "provider_total_tokens": prev_total_tokens + int(total_tokens or 0),
            "provider_estimated_cost_usd": round(prev_cost + float(est_cost or 0.0), 6),
            "provider_call_count": prev_calls + 1,
        }
