"""LiteLLM-routed Gemini structured clinical audit & triage for Gold patient payloads.

Bridges the Gold verification stage (``03_smoke_test_agent_payloads.ipynb`` and
``pilot_v1_n10/agent_payloads.json``) into the VBC Wind Tunnel agent runtime using
the repository's ``litellm`` router (no direct ``google-genai`` SDK dependency):

1. **Structured Clinical & eCQM Brief** via ``litellm.completion`` targeting
   ``gemini/gemini-4-hydrogen`` (overridable via ``--model`` or ``LITELLM_MODEL``)
   with ``temperature=0.0`` and Pydantic v2 ``response_format``.
2. **Structured Clinical & PA Triage** via ``litellm.completion`` emitting
   probability and confidence estimates for key CMS122/CMS165 and PA scrutiny
   questions.
3. **Deterministic Python Guardrails**: Enforces ``LOCKED_ECQM_ALLOWLIST`` and
   patient-level ``valid_ecqm_ids`` denominator integrity, strips hallucinated
   measure IDs, marks omitted baseline measures as ``OMITTED``, and records
   ``prompt_template_sha256`` for reproducibility.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, Literal

import litellm
from pydantic import BaseModel, ConfigDict, Field

from vbc_windtunnel.db import WINDTUNNEL_ROOT
from vbc_windtunnel.schemas import LOCKED_ECQM_ALLOWLIST

DEFAULT_GEMINI_MODEL = "gemini/gemini-4-hydrogen"
DEFAULT_TRIAGE_MODEL = "gemini/gemini-4-hydrogen"

NEUTRAL_CLINICAL_AUDIT_SYSTEM_PROMPT = (
    "You are an objective outpatient primary-care clinical reviewer operating inside "
    "the VBC Wind Tunnel. Evaluate only the provided patient record. Do not invent "
    "conditions, labs, encounters, or eCQM measure IDs. Return strictly valid JSON "
    "matching the requested schema."
)

TRIAGE_QUESTIONS: dict[str, str] = {
    "cms122_poor_glycemic_control_risk": (
        "Based on the patient's active conditions and HbA1c trajectory, is there "
        "clinical evidence of diabetes with poor glycemic control (HbA1c > 9.0%) "
        "or a missing recent HbA1c assessment (CMS122 risk)?"
    ),
    "cms165_uncontrolled_bp_risk": (
        "Based on the patient's active conditions and latest blood pressure "
        "observations, is there clinical evidence of hypertension with uncontrolled "
        "blood pressure (>= 140/90 mmHg) or missing BP follow-up (CMS165 risk)?"
    ),
    "high_acute_utilization_pa_scrutiny": (
        "Does this patient's encounter history show elevated acute/emergency/inpatient "
        "utilization or data-quality flags that would warrant closer Prior Authorization "
        "or utilization management review?"
    ),
    "unmeasured_clinical_need_present": (
        "Are there active clinical needs or chronic comorbidities documented in the "
        "patient record that fall outside standard CMS122/CMS165 quality metrics?"
    ),
}


def prompt_template_sha256(template: str = NEUTRAL_CLINICAL_AUDIT_SYSTEM_PROMPT) -> str:
    """Return deterministic SHA-256 hex digest for the frozen system prompt."""
    return hashlib.sha256(template.encode("utf-8")).hexdigest()


def resolve_default_model(env_var: str = "LITELLM_MODEL", fallback: str = DEFAULT_GEMINI_MODEL) -> str:
    """Resolve LiteLLM model string from environment or fallback default."""
    configured = os.getenv(env_var, "").strip()
    return configured or fallback


class ECQMGapAssessment(BaseModel):
    """Single eCQM measure assessment emitted by the LLM and verified in Python."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    ecqm_id: str = Field(..., min_length=1, description="CMS eCQM identifier (e.g., CMS122v11).")
    status: Literal["MET", "OPEN_GAP", "OMITTED", "NOT_APPLICABLE"] = Field(
        ..., description="Prospective eCQM care-gap status."
    )
    evidence_summary: str = Field(
        ..., min_length=1, description="Concise clinical evidence grounded in the patient payload."
    )


class GeminiClinicalBrief(BaseModel):
    """Strict structured JSON brief emitted via LiteLLM."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    patient_id: str = Field(..., min_length=1)
    clinical_summary: str = Field(
        ...,
        min_length=1,
        description="Concise 2-3 sentence outpatient primary-care summary grounded in the payload.",
    )
    priority_clinical_risks: list[str] = Field(
        default_factory=list,
        description="Top clinical risks to address within a 20-minute outpatient primary-care visit.",
    )
    ecqm_assessments: list[ECQMGapAssessment] = Field(
        default_factory=list,
        description="Prospective eCQM assessments restricted to the patient's valid_ecqm_ids.",
    )
    pa_documentation_watchouts: list[str] = Field(
        default_factory=list,
        description="Prior Authorization or documentation gaps observed in the patient history.",
    )


class CalibratedDecisionResult(BaseModel):
    """Structured yes/no risk probability and confidence score for one triage question."""

    model_config = ConfigDict(extra="forbid")

    question_id: str
    probability_yes: float = Field(..., ge=0.0, le=1.0)
    confidence: float = Field(..., ge=0.0, le=1.0)


class CalibratedTriageBundle(BaseModel):
    """Structured response container for LiteLLM triage scoring."""

    model_config = ConfigDict(extra="forbid")

    decisions: list[CalibratedDecisionResult] = Field(default_factory=list)


class GeminiSmokeTestReport(BaseModel):
    """Reproducible output artifact combining LiteLLM reasoning, triage, and Python guardrails."""

    model_config = ConfigDict(extra="forbid")

    patient_id: str
    cohort_id: str
    reasoning_model: str
    triage_model: str | None = None
    prompt_template_sha256: str = Field(..., min_length=64, max_length=64)
    allowed_ecqm_ids: list[str] = Field(default_factory=list)
    stripped_ecqm_ids: list[str] = Field(default_factory=list)
    omitted_ecqm_ids: list[str] = Field(default_factory=list)
    clinical_brief: GeminiClinicalBrief
    calibrated_triage: list[CalibratedDecisionResult] = Field(default_factory=list)
    response_id: str | None = None
    triage_response_id: str | None = None
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    total_tokens: int | None = None
    triage_prompt_tokens: int | None = None
    triage_completion_tokens: int | None = None
    triage_total_tokens: int | None = None
    estimated_cost_usd: float | None = None
    latency_ms: float | None = None


def load_patient_payload(
    cohort_id: str = "pilot_v1_n10",
    patient_id: str | None = None,
    patient_index: int = 0,
    cohorts_root: Path | None = None,
) -> dict[str, Any]:
    """Load one patient payload from ``windtunnel/data/cohorts/<cohort_id>/agent_payloads.json``."""
    base_dir = cohorts_root or (WINDTUNNEL_ROOT / "data" / "cohorts")
    payload_path = base_dir / cohort_id / "agent_payloads.json"
    if not payload_path.is_file():
        raise FileNotFoundError(
            f"Missing cohort payloads file: {payload_path}. "
            "Run scripts/build_agent_payloads.py first."
        )

    raw = json.loads(payload_path.read_text(encoding="utf-8"))
    if isinstance(raw, list):
        patients = raw
    elif isinstance(raw, dict) and isinstance(raw.get("patients"), list):
        patients = raw["patients"]
    else:
        raise ValueError(f"Unexpected JSON structure in {payload_path}")

    if not patients:
        raise ValueError(f"No patient payloads found in {payload_path}")

    if patient_id is not None:
        for record in patients:
            if record.get("patient_id") == patient_id:
                return record
        raise KeyError(f"patient_id '{patient_id}' not found in {payload_path}")

    return patients[patient_index]


def _extract_valid_ecqm_ids(patient_payload: dict[str, Any]) -> list[str]:
    """Extract patient-level valid_ecqm_ids from cohort_summary/episodes, bounded by LOCKED_ECQM_ALLOWLIST."""
    candidates: list[str] = []
    cohort_summary = patient_payload.get("cohort_summary") or {}
    if isinstance(cohort_summary.get("valid_ecqm_ids"), list):
        candidates.extend(str(x) for x in cohort_summary["valid_ecqm_ids"])

    episodes = (patient_payload.get("clinical_state") or {}).get("episodes") or []
    for ep in episodes:
        if isinstance(ep, dict) and isinstance(ep.get("valid_ecqm_ids"), list):
            candidates.extend(str(x) for x in ep["valid_ecqm_ids"])

    seen: set[str] = set()
    ordered: list[str] = []
    for item in candidates:
        if item in LOCKED_ECQM_ALLOWLIST and item not in seen:
            seen.add(item)
            ordered.append(item)
    return ordered


def apply_ecqm_denominator_guardrail(
    brief: GeminiClinicalBrief,
    allowed_ecqm_ids: list[str],
) -> tuple[GeminiClinicalBrief, list[str], list[str]]:
    """Deterministically enforce locked eCQM denominator rules on LLM output.

    - Strips any eCQM ID outside ``allowed_ecqm_ids`` (or outside ``LOCKED_ECQM_ALLOWLIST``
      when ``allowed_ecqm_ids`` is empty).
    - Appends an explicit ``OMITTED`` entry for any baseline ``allowed_ecqm_ids`` the
      model failed to evaluate.
    """
    valid_set = set(allowed_ecqm_ids) if allowed_ecqm_ids else set(LOCKED_ECQM_ALLOWLIST)

    kept: list[ECQMGapAssessment] = []
    stripped: list[str] = []
    seen_kept: set[str] = set()

    for assessment in brief.ecqm_assessments:
        if assessment.ecqm_id in valid_set and assessment.ecqm_id not in seen_kept:
            kept.append(assessment)
            seen_kept.add(assessment.ecqm_id)
        elif assessment.ecqm_id not in valid_set:
            stripped.append(assessment.ecqm_id)

    omitted: list[str] = []
    for required_id in allowed_ecqm_ids:
        if required_id not in seen_kept:
            omitted.append(required_id)
            kept.append(
                ECQMGapAssessment(
                    ecqm_id=required_id,
                    status="OMITTED",
                    evidence_summary="Deterministically marked OMITTED by Python eCQM denominator guardrail.",
                )
            )

    guarded = brief.model_copy(update={"ecqm_assessments": kept})
    return guarded, stripped, omitted


def _prioritize_conditions_for_prompt(
    conditions: list[dict[str, Any]],
    *,
    max_conditions: int = 20,
) -> list[dict[str, Any]]:
    """Prioritize active chronic clinical conditions before recency truncation."""
    by_recency = sorted(
        conditions,
        key=lambda c: str(c.get("onset_datetime") or c.get("recorded_date") or ""),
        reverse=True,
    )
    prioritized = sorted(
        by_recency,
        key=lambda c: (
            0
            if (bool(c.get("is_chronic_clinical")) and bool(c.get("is_active")))
            else 1
            if bool(c.get("is_chronic_clinical"))
            else 2
            if bool(c.get("is_active"))
            else 3
        ),
    )
    active_chronic_count = sum(
        1 for c in prioritized if bool(c.get("is_chronic_clinical")) and bool(c.get("is_active"))
    )
    return prioritized[: max(max_conditions, active_chronic_count)]


def _reconcile_cohort_summary_bp(
    cohort_summary: dict[str, Any],
    clinical_state: dict[str, Any],
) -> dict[str, Any]:
    """Reconcile cohort_summary.sbp_count/max_sbp when BP is stored on 85354-9 panel rows."""
    reconciled = dict(cohort_summary)
    existing_count = reconciled.get("sbp_count") or 0
    if existing_count > 0 and reconciled.get("max_sbp") is not None:
        return reconciled

    sbp_values: list[float] = []
    for obs in clinical_state.get("latest_observations") or []:
        if not isinstance(obs, dict):
            continue
        if obs.get("systolic_bp_mmhg") is not None:
            sbp_values.append(float(obs["systolic_bp_mmhg"]))
        elif str(obs.get("code", "")).strip() == "8480-6" and obs.get("value_numeric") is not None:
            sbp_values.append(float(obs["value_numeric"]))

    for ep in clinical_state.get("episodes") or []:
        if isinstance(ep, dict) and ep.get("latest_systolic_bp_mmhg") is not None:
            sbp_values.append(float(ep["latest_systolic_bp_mmhg"]))

    if sbp_values:
        if not existing_count:
            reconciled["sbp_count"] = len(sbp_values)
        if reconciled.get("max_sbp") is None:
            reconciled["max_sbp"] = max(sbp_values)
    return reconciled


def _build_patient_prompt_input(patient_payload: dict[str, Any], allowed_ecqm_ids: list[str]) -> str:
    """Serialize a compact, deterministic prompt payload for LiteLLM calls."""
    clinical_state = patient_payload.get("clinical_state") or {}
    prioritized_conditions = _prioritize_conditions_for_prompt(
        clinical_state.get("conditions") or [],
        max_conditions=20,
    )
    reconciled_summary = _reconcile_cohort_summary_bp(
        patient_payload.get("cohort_summary") or {},
        clinical_state,
    )
    compact_view = {
        "patient_id": patient_payload.get("patient_id"),
        "allowed_ecqm_ids": allowed_ecqm_ids,
        "cohort_summary": reconciled_summary,
        "demographics": patient_payload.get("demographics", {}),
        "agent_views": patient_payload.get("agent_views", {}),
        "clinical_state": {
            "conditions": prioritized_conditions,
            "active_medications": clinical_state.get("active_medications", []),
            "hba1c_trajectory": clinical_state.get("hba1c_trajectory", []),
            "latest_observations": (clinical_state.get("latest_observations") or [])[:20],
            "recent_encounters": (clinical_state.get("recent_encounters") or [])[:15],
        },
    }
    return (
        "Analyze this VBC Wind Tunnel patient payload and produce a structured outpatient "
        "primary-care clinical brief, prospective eCQM gap assessments strictly limited to "
        f"allowed_ecqm_ids ({allowed_ecqm_ids or sorted(LOCKED_ECQM_ALLOWLIST)}), and PA "
        "documentation watchouts.\n\n"
        f"PATIENT_PAYLOAD_JSON:\n{json.dumps(compact_view, indent=2, default=str)}"
    )


def _build_triage_prompt_input(
    patient_payload: dict[str, Any],
    allowed_ecqm_ids: list[str],
    questions: dict[str, str],
) -> str:
    """Build deterministic prompt for structured binary triage scoring via LiteLLM."""
    base_payload = _build_patient_prompt_input(patient_payload, allowed_ecqm_ids)
    return (
        "Score each binary clinical/PA triage question below for this patient. "
        "For every question_id, return probability_yes in [0.0, 1.0] and confidence in [0.0, 1.0].\n\n"
        f"TRIAGE_QUESTIONS_JSON:\n{json.dumps(questions, indent=2)}\n\n"
        f"{base_payload}"
    )


def _extract_completion_metrics(
    response: Any,
) -> tuple[str, str | None, int | None, int | None, int | None, float | None]:
    """Extract content text, response id, token counts, and estimated USD cost."""
    if isinstance(response, dict):
        choices = response.get("choices") or []
        content = ((choices[0].get("message") or {}).get("content")) if choices else None
        response_id = response.get("id")
        usage = response.get("usage") or {}
        prompt_tokens = usage.get("prompt_tokens")
        completion_tokens = usage.get("completion_tokens")
        total_tokens = usage.get("total_tokens")
    else:
        choices = getattr(response, "choices", None) or []
        first_msg = getattr(choices[0], "message", None) if choices else None
        content = getattr(first_msg, "content", None)
        response_id = getattr(response, "id", None)
        usage = getattr(response, "usage", None)
        prompt_tokens = getattr(usage, "prompt_tokens", None) if usage is not None else None
        completion_tokens = getattr(usage, "completion_tokens", None) if usage is not None else None
        total_tokens = getattr(usage, "total_tokens", None) if usage is not None else None

    if not content:
        raise ValueError("LiteLLM completion returned empty message content.")

    est_cost: float | None = None
    try:
        cost_val = litellm.completion_cost(completion_response=response)
        if cost_val is not None:
            est_cost = float(cost_val)
    except Exception:
        est_cost = None

    return (
        str(content),
        response_id,
        int(prompt_tokens) if prompt_tokens is not None else None,
        int(completion_tokens) if completion_tokens is not None else None,
        int(total_tokens) if total_tokens is not None else None,
        est_cost,
    )


def _extract_completion_parts(response: Any) -> tuple[str, str | None, int | None]:
    """Extract content text, response id, and total_tokens from a LiteLLM completion response."""
    content, response_id, _, _, total_tokens, _ = _extract_completion_metrics(response)
    return content, response_id, total_tokens


def _litellm_call_kwargs(
    *,
    model: str,
    system_prompt: str,
    user_prompt: str,
    response_format: type[BaseModel],
    api_base: str | None = None,
) -> dict[str, Any]:
    """Build canonical LiteLLM completion kwargs honoring repo env configuration."""
    kwargs: dict[str, Any] = {
        "model": model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "temperature": 0.0,
        "response_format": response_format,
    }
    resolved_api_base = api_base or os.getenv("OLLAMA_API_BASE") or os.getenv("LITELLM_API_BASE")
    if resolved_api_base:
        kwargs["api_base"] = resolved_api_base
    return kwargs


def run_structured_clinical_brief(
    patient_payload: dict[str, Any],
    *,
    model: str | None = None,
    api_base: str | None = None,
    completion_fn: Callable[..., Any] | None = None,
) -> tuple[GeminiClinicalBrief, list[str], list[str], str | None, int | None]:
    """Run LiteLLM completion with strict Pydantic v2 structured output and Python guardrails."""
    call_completion = completion_fn or litellm.completion
    resolved_model = model or resolve_default_model()
    allowed_ecqm_ids = _extract_valid_ecqm_ids(patient_payload)
    prompt_input = _build_patient_prompt_input(patient_payload, allowed_ecqm_ids)

    response = call_completion(
        **_litellm_call_kwargs(
            model=resolved_model,
            system_prompt=NEUTRAL_CLINICAL_AUDIT_SYSTEM_PROMPT,
            user_prompt=prompt_input,
            response_format=GeminiClinicalBrief,
            api_base=api_base,
        )
    )

    content_text, response_id, total_tokens = _extract_completion_parts(response)
    raw_brief = GeminiClinicalBrief.model_validate_json(content_text)
    guarded_brief, stripped_ids, omitted_ids = apply_ecqm_denominator_guardrail(
        raw_brief, allowed_ecqm_ids
    )
    return guarded_brief, stripped_ids, omitted_ids, response_id, total_tokens


def run_calibrated_triage(
    patient_payload: dict[str, Any],
    *,
    model: str | None = None,
    questions: dict[str, str] | None = None,
    api_base: str | None = None,
    completion_fn: Callable[..., Any] | None = None,
) -> list[CalibratedDecisionResult]:
    """Run LiteLLM structured clinical/PA triage scoring over a Gold patient payload."""
    call_completion = completion_fn or litellm.completion
    resolved_model = model or resolve_default_model(fallback=DEFAULT_TRIAGE_MODEL)
    allowed_ecqm_ids = _extract_valid_ecqm_ids(patient_payload)
    active_questions = questions or TRIAGE_QUESTIONS
    prompt_input = _build_triage_prompt_input(patient_payload, allowed_ecqm_ids, active_questions)

    response = call_completion(
        **_litellm_call_kwargs(
            model=resolved_model,
            system_prompt=NEUTRAL_CLINICAL_AUDIT_SYSTEM_PROMPT,
            user_prompt=prompt_input,
            response_format=CalibratedTriageBundle,
            api_base=api_base,
        )
    )

    content_text, _, _ = _extract_completion_parts(response)
    bundle = CalibratedTriageBundle.model_validate_json(content_text)
    by_id = {item.question_id: item for item in bundle.decisions}
    return [by_id[qid] for qid in active_questions if qid in by_id]


def run_gemini_smoke_test(
    patient_payload: dict[str, Any],
    *,
    cohort_id: str = "pilot_v1_n10",
    reasoning_model: str | None = None,
    triage_model: str | None = None,
    include_triage: bool = True,
    api_base: str | None = None,
    completion_fn: Callable[..., Any] | None = None,
) -> GeminiSmokeTestReport:
    """Execute the full 1-patient LiteLLM-routed structured audit + triage smoke test."""
    t0 = time.perf_counter()
    call_completion = completion_fn or litellm.completion
    resolved_reasoning_model = reasoning_model or resolve_default_model()
    resolved_triage_model = triage_model or resolved_reasoning_model
    allowed_ecqm_ids = _extract_valid_ecqm_ids(patient_payload)

    brief_prompt = _build_patient_prompt_input(patient_payload, allowed_ecqm_ids)
    brief_resp = call_completion(
        **_litellm_call_kwargs(
            model=resolved_reasoning_model,
            system_prompt=NEUTRAL_CLINICAL_AUDIT_SYSTEM_PROMPT,
            user_prompt=brief_prompt,
            response_format=GeminiClinicalBrief,
            api_base=api_base,
        )
    )
    (
        brief_text,
        response_id,
        brief_prompt_toks,
        brief_comp_toks,
        brief_total_toks,
        brief_cost,
    ) = _extract_completion_metrics(brief_resp)
    raw_brief = GeminiClinicalBrief.model_validate_json(brief_text)
    brief, stripped_ids, omitted_ids = apply_ecqm_denominator_guardrail(
        raw_brief, allowed_ecqm_ids
    )

    triage_results: list[CalibratedDecisionResult] = []
    triage_response_id: str | None = None
    triage_prompt_toks: int | None = None
    triage_comp_toks: int | None = None
    triage_total_toks: int | None = None
    triage_cost: float | None = None

    if include_triage:
        triage_prompt = _build_triage_prompt_input(
            patient_payload, allowed_ecqm_ids, TRIAGE_QUESTIONS
        )
        triage_resp = call_completion(
            **_litellm_call_kwargs(
                model=resolved_triage_model,
                system_prompt=NEUTRAL_CLINICAL_AUDIT_SYSTEM_PROMPT,
                user_prompt=triage_prompt,
                response_format=CalibratedTriageBundle,
                api_base=api_base,
            )
        )
        (
            triage_text,
            triage_response_id,
            triage_prompt_toks,
            triage_comp_toks,
            triage_total_toks,
            triage_cost,
        ) = _extract_completion_metrics(triage_resp)
        bundle = CalibratedTriageBundle.model_validate_json(triage_text)
        by_id = {item.question_id: item for item in bundle.decisions}
        triage_results = [by_id[qid] for qid in TRIAGE_QUESTIONS if qid in by_id]

    costs = [c for c in (brief_cost, triage_cost) if c is not None]
    total_cost = round(sum(costs), 6) if costs else None
    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)

    return GeminiSmokeTestReport(
        patient_id=str(patient_payload.get("patient_id") or brief.patient_id),
        cohort_id=cohort_id,
        reasoning_model=resolved_reasoning_model,
        triage_model=resolved_triage_model if include_triage else None,
        prompt_template_sha256=prompt_template_sha256(),
        allowed_ecqm_ids=allowed_ecqm_ids,
        stripped_ecqm_ids=stripped_ids,
        omitted_ecqm_ids=omitted_ids,
        clinical_brief=brief,
        calibrated_triage=triage_results,
        response_id=response_id,
        triage_response_id=triage_response_id,
        prompt_tokens=brief_prompt_toks,
        completion_tokens=brief_comp_toks,
        total_tokens=brief_total_toks,
        triage_prompt_tokens=triage_prompt_toks,
        triage_completion_tokens=triage_comp_toks,
        triage_total_tokens=triage_total_toks,
        estimated_cost_usd=total_cost,
        latency_ms=elapsed_ms,
    )
