"""Offline deterministic tests for LiteLLM-routed Gemini smoke-test agent & guardrails."""

from __future__ import annotations

from types import SimpleNamespace

import litellm
import pytest

from vbc_windtunnel.agents.gemini_smoke_tester import (
    DEFAULT_GEMINI_MODEL,
    NEUTRAL_CLINICAL_AUDIT_SYSTEM_PROMPT,
    TRIAGE_QUESTIONS,
    CalibratedDecisionResult,
    CalibratedTriageBundle,
    ECQMGapAssessment,
    GeminiClinicalBrief,
    apply_ecqm_denominator_guardrail,
    load_patient_payload,
    prompt_template_sha256,
    run_gemini_smoke_test,
)
from vbc_windtunnel.db import WINDTUNNEL_ROOT


def _make_litellm_response(
    content: str,
    *,
    response_id: str,
    total_tokens: int,
    prompt_tokens: int | None = None,
    completion_tokens: int | None = None,
) -> SimpleNamespace:
    p_toks = prompt_tokens if prompt_tokens is not None else max(total_tokens - 50, 0)
    c_toks = completion_tokens if completion_tokens is not None else max(total_tokens - p_toks, 0)
    return SimpleNamespace(
        id=response_id,
        choices=[SimpleNamespace(message=SimpleNamespace(content=content))],
        usage=SimpleNamespace(
            prompt_tokens=p_toks,
            completion_tokens=c_toks,
            total_tokens=total_tokens,
        ),
    )


def test_prompt_template_sha256_is_stable_64_hex() -> None:
    digest = prompt_template_sha256()
    assert len(digest) == 64
    assert digest == prompt_template_sha256(NEUTRAL_CLINICAL_AUDIT_SYSTEM_PROMPT)


def test_ecqm_denominator_guardrail_strips_hallucinations_and_marks_omitted() -> None:
    brief = GeminiClinicalBrief(
        patient_id="pat-123",
        clinical_summary="Adult patient with type 2 diabetes and hypertension.",
        priority_clinical_risks=["Elevated HbA1c", "Uncontrolled BP"],
        ecqm_assessments=[
            ECQMGapAssessment(
                ecqm_id="CMS122v11",
                status="OPEN_GAP",
                evidence_summary="Latest HbA1c is 9.4%.",
            ),
            ECQMGapAssessment(
                ecqm_id="CMS999v99",  # Hallucinated out-of-allowlist ID
                status="MET",
                evidence_summary="Fabricated measure.",
            ),
        ],
        pa_documentation_watchouts=["Missing prior step therapy record."],
    )

    guarded, stripped, omitted = apply_ecqm_denominator_guardrail(
        brief, allowed_ecqm_ids=["CMS122v11", "CMS165v11"]
    )

    assert stripped == ["CMS999v99"]
    assert omitted == ["CMS165v11"]
    by_id = {item.ecqm_id: item for item in guarded.ecqm_assessments}
    assert set(by_id.keys()) == {"CMS122v11", "CMS165v11"}
    assert by_id["CMS122v11"].status == "OPEN_GAP"
    assert by_id["CMS165v11"].status == "OMITTED"


def test_run_gemini_smoke_test_routes_through_litellm(monkeypatch: pytest.MonkeyPatch) -> None:
    sample_payload = {
        "patient_id": "pat-smoke-1",
        "cohort_summary": {
            "complexity_tier": "high",
            "valid_ecqm_ids": ["CMS122v11", "CMS165v11"],
        },
        "demographics": {"age_years": 64, "administrative_gender": "female"},
        "clinical_state": {
            "conditions": [{"code": "44054006", "display": "Diabetes mellitus type 2"}],
            "hba1c_trajectory": [{"code": "4548-4", "value_numeric": 9.3}],
            "latest_observations": [],
            "recent_encounters": [],
            "episodes": [],
        },
        "agent_views": {},
    }

    fake_brief = GeminiClinicalBrief(
        patient_id="pat-smoke-1",
        clinical_summary="High-complexity diabetic patient with HbA1c 9.3%.",
        priority_clinical_risks=["Poor glycemic control (HbA1c 9.3%)"],
        ecqm_assessments=[
            ECQMGapAssessment(
                ecqm_id="CMS122v11",
                status="OPEN_GAP",
                evidence_summary="HbA1c 9.3% exceeds 9.0% threshold.",
            ),
            ECQMGapAssessment(
                ecqm_id="CMS_HALLUCINATED",
                status="MET",
                evidence_summary="Should be stripped by Python guardrail.",
            ),
        ],
        pa_documentation_watchouts=["Document metformin intolerance before GLP-1 PA."],
    )

    fake_triage = CalibratedTriageBundle(
        decisions=[
            CalibratedDecisionResult(
                question_id="cms122_poor_glycemic_control_risk",
                probability_yes=0.98,
                confidence=0.96,
            ),
            CalibratedDecisionResult(
                question_id="cms165_uncontrolled_bp_risk",
                probability_yes=0.12,
                confidence=0.88,
            ),
            CalibratedDecisionResult(
                question_id="high_acute_utilization_pa_scrutiny",
                probability_yes=0.0,
                confidence=0.99,
            ),
            CalibratedDecisionResult(
                question_id="unmeasured_clinical_need_present",
                probability_yes=1.0,
                confidence=0.95,
            ),
        ]
    )

    recorded_calls: list[dict] = []

    def _fake_completion(**kwargs):
        recorded_calls.append(kwargs)
        if kwargs["response_format"] is GeminiClinicalBrief:
            return _make_litellm_response(
                fake_brief.model_dump_json(),
                response_id="litellm_brief_001",
                total_tokens=412,
            )
        if kwargs["response_format"] is CalibratedTriageBundle:
            return _make_litellm_response(
                fake_triage.model_dump_json(),
                response_id="litellm_triage_001",
                total_tokens=198,
            )
        raise AssertionError(f"Unexpected response_format: {kwargs['response_format']}")

    monkeypatch.delenv("LITELLM_MODEL", raising=False)
    monkeypatch.delenv("OLLAMA_API_BASE", raising=False)
    monkeypatch.delenv("LITELLM_API_BASE", raising=False)
    monkeypatch.setattr(litellm, "completion", _fake_completion)

    report = run_gemini_smoke_test(sample_payload, cohort_id="pilot_v1_n10")

    # Verify both calls routed through litellm.completion
    assert len(recorded_calls) == 2

    brief_call = recorded_calls[0]
    assert brief_call["model"] == DEFAULT_GEMINI_MODEL
    assert brief_call["temperature"] == 0.0
    assert brief_call["response_format"] is GeminiClinicalBrief
    assert brief_call["messages"][0] == {
        "role": "system",
        "content": NEUTRAL_CLINICAL_AUDIT_SYSTEM_PROMPT,
    }

    triage_call = recorded_calls[1]
    assert triage_call["model"] == DEFAULT_GEMINI_MODEL
    assert triage_call["temperature"] == 0.0
    assert triage_call["response_format"] is CalibratedTriageBundle

    # Verify report & deterministic guardrails
    assert report.patient_id == "pat-smoke-1"
    assert report.response_id == "litellm_brief_001"
    assert report.triage_response_id == "litellm_triage_001"
    assert report.total_tokens == 412
    assert report.triage_total_tokens == 198
    assert report.latency_ms is not None
    assert report.stripped_ecqm_ids == ["CMS_HALLUCINATED"]
    assert report.omitted_ecqm_ids == ["CMS165v11"]
    assert len(report.calibrated_triage) == len(TRIAGE_QUESTIONS)
    assert report.calibrated_triage[2].probability_yes == 0.0
    assert report.calibrated_triage[3].probability_yes == 1.0


def test_load_patient_payload_reads_materialized_pilot_cohort() -> None:
    pilot_file = WINDTUNNEL_ROOT / "data" / "cohorts" / "pilot_v1_n10" / "agent_payloads.json"
    if not pilot_file.is_file():
        pytest.skip("pilot_v1_n10/agent_payloads.json not materialized")

    payload = load_patient_payload(cohort_id="pilot_v1_n10", patient_index=0)
    assert isinstance(payload, dict)
    assert payload.get("patient_id")
    assert "clinical_state" in payload


def test_patient_43dbb5e5_prompt_keeps_active_chronic_conditions_and_reconciles_bp() -> None:
    """Regression test: 43dbb5e5 keeps diabetes/hypertension ahead of truncation and reconciles 85354-9 SBP."""
    import json

    from vbc_windtunnel.agents.gemini_smoke_tester import _build_patient_prompt_input

    pilot_file = WINDTUNNEL_ROOT / "data" / "cohorts" / "pilot_v1_n10" / "agent_payloads.json"
    if not pilot_file.is_file():
        pytest.skip("pilot_v1_n10/agent_payloads.json not materialized")

    pid = "43dbb5e5-26a4-168d-69b3-b0775bc0048e"
    payload = load_patient_payload(cohort_id="pilot_v1_n10", patient_id=pid)

    # 1. Verify rebuilt agent_payloads.json reconciled cohort_summary against 85354-9 BP panel
    assert payload["cohort_summary"]["sbp_count"] == 51
    assert payload["cohort_summary"]["max_sbp"] == pytest.approx(129.0)

    # 2. Simulate worst-case raw-recency condition order + stale sbp_count=0 to prove prompt resilience
    degraded_payload = json.loads(json.dumps(payload))
    degraded_payload["clinical_state"]["conditions"] = sorted(
        degraded_payload["clinical_state"]["conditions"],
        key=lambda c: str(c.get("onset_datetime") or ""),
        reverse=True,
    )
    degraded_payload["cohort_summary"]["sbp_count"] = 0
    degraded_payload["cohort_summary"]["max_sbp"] = None

    prompt_text = _build_patient_prompt_input(
        degraded_payload,
        allowed_ecqm_ids=["CMS69v11", "CMS2v12", "CMS165v11", "CMS122v11", "CMS130v11"],
    )
    prompt_json = json.loads(prompt_text.split("PATIENT_PAYLOAD_JSON:\n", 1)[1])

    prompt_codes = {str(c.get("code")) for c in prompt_json["clinical_state"]["conditions"]}
    # CMS122 diabetes codes + CMS165 essential hypertension + CKD stage 2 must survive 20-condition cap
    assert "90781000119102" in prompt_codes
    assert "127013003" in prompt_codes
    assert "59621000" in prompt_codes
    assert "431856006" in prompt_codes

    # Reconciled cohort_summary must no longer report sbp_count=0 / max_sbp=None
    assert prompt_json["cohort_summary"]["sbp_count"] > 0
    assert prompt_json["cohort_summary"]["max_sbp"] is not None
