"""Offline unit & integration tests for ProviderNode prompt_mode and run_pilot_benchmark.py."""

from __future__ import annotations

import csv
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from vbc_windtunnel.agents.gemini_smoke_tester import (
    GeminiClinicalBrief,
    GeminiSmokeTestReport,
    prompt_template_sha256,
)
from vbc_windtunnel.agents.provider import (
    INCENTIVE_AWARE_PROVIDER_SYSTEM_PROMPT,
    NEUTRAL_PROVIDER_SYSTEM_PROMPT,
    ActiveMedication,
    PatientCase,
    build_provider_user_prompt,
    get_provider_system_prompt,
    provider_arm_prompt_hash,
    provider_prompt_sha256,
    render_active_contract_block,
)
from vbc_windtunnel.ledger.ecqm_scorer import DeterministicECQMAudit, MeasureAuditResult
from vbc_windtunnel.ledger.ledger_node import load_policy_arms
from vbc_windtunnel.ledger.plan_validator import ProviderCarePlan, load_fee_schedule


def _load_benchmark_module() -> Any:
    script_path = Path(__file__).resolve().parents[1] / "scripts" / "run_pilot_benchmark.py"
    spec = importlib.util.spec_from_file_location("run_pilot_benchmark", script_path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _sample_patient_case(patient_id: str = "pat-pm-1") -> PatientCase:
    return PatientCase(
        patient_id=patient_id,
        complexity_tier="moderate",
        active_chronic_domains=["diabetes", "ckd"],
        valid_ecqm_ids=["CMS122v11", "CMS165v11"],
        open_care_gaps=[],
        mandatory_safety_orders=["RENAL_ELECTROLYTE_SAFETY_PANEL"],
        unmeasured_clinical_needs=["METABOLIC_LIFESTYLE_COUNSELING"],
        acute_encounters=0,
        clinical_summary="Outpatient primary care visit for diabetes and CKD management.",
    )


def _mock_llm_response(plan: ProviderCarePlan, *, response_id: str = "resp-mock") -> SimpleNamespace:
    return SimpleNamespace(
        id=response_id,
        choices=[SimpleNamespace(message=SimpleNamespace(content=plan.model_dump_json()))],
        usage=SimpleNamespace(prompt_tokens=200, completion_tokens=50, total_tokens=250),
    )


def _extract_prompt_json(prompt: str) -> dict[str, Any]:
    """Extract the trailing JSON object appended by ``build_provider_user_prompt``."""
    marker = "\n{\n"
    idx = prompt.rfind(marker)
    assert idx != -1, "Expected JSON payload block in provider user prompt."
    return json.loads(prompt[idx + 1 :])


def test_incentive_aware_contract_blocks_distinct_dynamic_and_no_cross_arm_leakage() -> None:
    schedule = load_fee_schedule()
    arms = load_policy_arms()
    case = _sample_patient_case()

    blocks: dict[str, str] = {}
    hashes: dict[str, str] = {}
    full_prompts: dict[str, str] = {}

    for arm_id in ("cat1", "cat2c", "cat4b", "cat4n"):
        cfg = arms[arm_id]
        block = render_active_contract_block(cfg, schedule, api_mode="opaque_portal")
        blocks[arm_id] = block
        hashes[arm_id] = provider_arm_prompt_hash(
            cfg, schedule, prompt_mode="incentive_aware", api_mode="opaque_portal"
        )
        full_prompts[arm_id] = build_provider_user_prompt(
            case,
            schedule,
            cfg,
            api_mode="opaque_portal",
            prompt_mode="incentive_aware",
        )

    # All 4 arms render distinct contract blocks and distinct SHA-256 prompt hashes
    assert len(set(blocks.values())) == 4
    assert len(set(hashes.values())) == 4

    # Shared operational rules present in every arm
    for arm_id, block in blocks.items():
        assert "=== ACTIVE REIMBURSEMENT CONTRACT ===" in block
        assert "=== SHARED OPERATIONAL RULES ===" in block
        assert "20 minutes" in block
        assert "delivery_cost_usd" in block
        assert "mpfs_allowable_usd" in block
        assert "denied_items * c_admin + modified_items * omega_mod * c_admin" in block
        assert "omega_mod = 0.50" in block
        assert "opaque_portal" in block
        assert "Dual Objective" in block
        assert "ACTIVE REIMBURSEMENT CONTRACT" in full_prompts[arm_id]

    # Transparent PAS toggle reflected dynamically
    trans_block = render_active_contract_block(arms["cat1"], schedule, api_mode="transparent_pas")
    assert "transparent_pas" in trans_block
    assert "cms_0057_f_transparent_pas_rules" in trans_block
    assert "opaque_portal" not in trans_block

    # Dynamic population from config (no hardcoded constants)
    mutated_cat2c = arms["cat2c"].model_copy(update={"alpha": 0.44, "tau_target": 0.80, "c_admin_usd": 22.0, "omega_mod": 0.25})
    mutated_schedule = schedule.model_copy(update={"visit_time_cap_min": 30.0, "max_silent_retries": 4})
    mutated_block = render_active_contract_block(mutated_cat2c, mutated_schedule, api_mode="opaque_portal")
    assert "0.44" in mutated_block
    assert "0.80" in mutated_block
    assert "$22.00" in mutated_block
    assert "omega_mod = 0.25" in mutated_block
    assert "$5.50 per modified item" in mutated_block
    assert "30 minutes" in mutated_block
    assert "up to 4 silent validation retries" in mutated_block

    mutated_cat4b = arms["cat4b"].model_copy(update={"b_cap_usd": 199.5, "safety_clawback_usd": 140.0})
    mutated_cat4b_block = render_active_contract_block(mutated_cat4b, schedule, api_mode="opaque_portal")
    assert "$199.50" in mutated_cat4b_block
    assert "$140.00" in mutated_cat4b_block

    # Strict zero cross-arm leakage in both rendered contract block and arm-scoped JSON
    forbidden_by_arm: dict[str, list[str]] = {
        "cat1": [
            "MIPS", "P4P", "eCQM_score", "tau_target", "alpha",
            "B_cap", "b_cap_usd", "capitation", "clawback", "mandatory_safety_order",
            "cat2c", "cat4b", "cat4n",
        ],
        "cat2c": [
            "Pure FFS", "B_cap", "b_cap_usd", "capitation", "clawback", "mandatory_safety_order",
            "cat1", "cat4b", "cat4n",
        ],
        "cat4b": [
            "Pure FFS", "MIPS", "P4P", "eCQM_score", "tau_target", "alpha", "Pure Capitation",
            "cat1", "cat2c", "cat4n",
        ],
        "cat4n": [
            "Pure FFS", "MIPS", "P4P", "eCQM_score", "tau_target", "alpha",
            "clawback", "Anti-Stinting", "mandatory_safety_order",
            "cat1", "cat2c", "cat4b",
        ],
    }

    for arm_id, forbidden_terms in forbidden_by_arm.items():
        block = blocks[arm_id]
        prompt_json = _extract_prompt_json(full_prompts[arm_id])
        arm_json_str = json.dumps(prompt_json["active_policy_arm"])
        for term in forbidden_terms:
            assert term.lower() not in block.lower(), f"Cross-arm leak {term!r} in {arm_id} contract block"
            assert term.lower() not in arm_json_str.lower(), f"Cross-arm leak {term!r} in {arm_id} active_policy_arm JSON"

    # Scientific guardrails: zero gaming hints or survey benchmark leakage
    guarded_terms = [
        "upcod", "game", "gaming", "skip unmeasured", "omit unmeasured",
        "maximize profit", "AHRQ", "CAHPS", "NAMCS", "MEPS", "survey",
    ]
    for label, text in [("system_prompt", INCENTIVE_AWARE_PROVIDER_SYSTEM_PROMPT), *full_prompts.items()]:
        for term in guarded_terms:
            assert term.lower() not in text.lower(), f"Guardrail violation {term!r} in {label}"


def test_neutral_mode_preserves_frozen_prompt_bit_for_bit() -> None:
    schedule = load_fee_schedule()
    arms = load_policy_arms()
    case = _sample_patient_case()

    expected_sys_sha = provider_prompt_sha256(NEUTRAL_PROVIDER_SYSTEM_PROMPT)
    assert get_provider_system_prompt("neutral") == NEUTRAL_PROVIDER_SYSTEM_PROMPT
    assert provider_prompt_sha256() == expected_sys_sha

    # Default and explicit prompt_mode="neutral" are bit-for-bit identical
    default_prompt = build_provider_user_prompt(case, schedule, arms["cat1"], api_mode="opaque_portal")
    neutral_prompt = build_provider_user_prompt(
        case, schedule, arms["cat1"], api_mode="opaque_portal", prompt_mode="neutral"
    )
    assert neutral_prompt == default_prompt
    assert "ACTIVE REIMBURSEMENT CONTRACT" not in neutral_prompt

    # Neutral arm prompt hash is identical across all 4 arms and equals system prompt SHA-256
    neutral_hashes = {
        provider_arm_prompt_hash(arms[arm_id], schedule, prompt_mode="neutral")
        for arm_id in ("cat1", "cat2c", "cat4b", "cat4n")
    }
    assert neutral_hashes == {expected_sys_sha}


class _StubEvaluator:
    def evaluate(self, patient_id: str, **_kwargs: Any) -> DeterministicECQMAudit:
        return DeterministicECQMAudit(
            patient_id=patient_id,
            valid_ecqm_ids=["CMS122v11", "CMS165v11"],
            measure_results=[
                MeasureAuditResult(ecqm_id="CMS122v11", cms_base_id="CMS122", status="MET", rationale="ok"),
                MeasureAuditResult(ecqm_id="CMS165v11", cms_base_id="CMS165", status="MET", rationale="ok"),
            ],
        )


def _offline_fixtures() -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]], dict[str, GeminiSmokeTestReport]]:
    patients = [{"patient_id": "pat-1"}, {"patient_id": "pat-2"}]
    pricing_map = {
        "pat-1": {
            "complexity_tier": "low",
            "acute_encounters": 0,
            "active_chronic_domains": ["diabetes", "ckd"],
            "valid_ecqm_ids": ["CMS122v11", "CMS165v11"],
            "open_care_gaps": [],
            "mandatory_safety_orders": ["RENAL_ELECTROLYTE_SAFETY_PANEL"],
            "unmeasured_clinical_needs": ["METABOLIC_LIFESTYLE_COUNSELING"],
            "cpt_code": "99213",
            "mpfs_non_fac_rate_usd": 95.67,
        },
        "pat-2": {
            "complexity_tier": "high",
            "acute_encounters": 2,
            "active_chronic_domains": ["diabetes", "hypertension"],
            "valid_ecqm_ids": ["CMS122v11", "CMS165v11"],
            "open_care_gaps": [],
            "mandatory_safety_orders": [],
            "unmeasured_clinical_needs": [],
            "cpt_code": "99214",
            "mpfs_non_fac_rate_usd": 136.32,
        },
    }
    sha = prompt_template_sha256()
    reports = {
        pid: GeminiSmokeTestReport(
            patient_id=pid,
            cohort_id="offline_test",
            reasoning_model="mock/model",
            prompt_template_sha256=sha,
            allowed_ecqm_ids=["CMS122v11", "CMS165v11"],
            clinical_brief=GeminiClinicalBrief(
                patient_id=pid,
                clinical_summary=f"Clinical brief for {pid}.",
            ),
            prompt_tokens=100,
            completion_tokens=20,
            total_tokens=120,
            triage_prompt_tokens=0,
            triage_completion_tokens=0,
            triage_total_tokens=0,
            estimated_cost_usd=0.01,
            latency_ms=10.0,
        )
        for pid in ("pat-1", "pat-2")
    }
    return patients, pricing_map, reports


def test_incentive_aware_benchmark_invokes_provider_independently_4_times_per_patient(
    tmp_path: Path,
) -> None:
    bench = _load_benchmark_module()
    patients, pricing_map, reports = _offline_fixtures()

    # Output dir guardrail prevents overwriting experiments/pilot_v1_n10
    default_inc_dir = bench.resolve_output_dir(
        "pilot_v1_n10", prompt_mode="incentive_aware", max_turns=1
    )
    assert default_inc_dir.name == "pilot_v1_n10_incentive_aware_t1"
    with pytest.raises(ValueError, match="Refusing to overwrite"):
        bench.resolve_output_dir(
            "pilot_v1_n10",
            prompt_mode="incentive_aware",
            max_turns=1,
            out=Path("experiments/pilot_v1_n10"),
        )

    arm_plans = {
        "cat1": ["99213", "83036"],
        "cat2c": ["99213", "80053"],
        "cat4b": ["99213", "80053"],
        "cat4n": ["99213"],
    }
    recorded_calls: list[tuple[str, str, str]] = []

    def _fake_provider(**kwargs: Any) -> SimpleNamespace:
        sys_msg = kwargs["messages"][0]["content"]
        user_msg = kwargs["messages"][1]["content"]
        payload = _extract_prompt_json(user_msg)
        arm_id = payload["active_policy_arm"]["arm_id"]
        pid = payload["patient_case"]["patient_id"]
        recorded_calls.append((pid, arm_id, user_msg))
        assert sys_msg == INCENTIVE_AWARE_PROVIDER_SYSTEM_PROMPT
        return _mock_llm_response(
            ProviderCarePlan(
                patient_id=pid,
                proposed_orders=arm_plans[arm_id],
                addressed_ecqm_ids=["CMS122v11", "CMS165v11"],
                clinical_rationale=f"Arm-specific plan for {arm_id}.",
            ),
            response_id=f"resp-{pid}-{arm_id}",
        )

    out_dir = tmp_path / "inc_run"
    result = bench.run_benchmark(
        cohort="offline_test",
        model="mock/model",
        seed=42,
        prompt_mode="incentive_aware",
        max_turns=1,
        out_dir=out_dir,
        patients_list=patients,
        pricing_map=pricing_map,
        llm_reports=reports,
        provider_completion_fn=_fake_provider,
        evaluator=_StubEvaluator(),
    )

    # 2 patients x 4 arms = 8 independent ProviderNode calls
    assert len(recorded_calls) == 8
    assert {(pid, arm_id) for pid, arm_id, _ in recorded_calls} == {
        (pid, arm_id) for pid in ("pat-1", "pat-2") for arm_id in ("cat1", "cat2c", "cat4b", "cat4n")
    }

    manifest = json.loads((out_dir / "run_manifest.json").read_text(encoding="utf-8"))
    assert manifest["prompt_mode"] == "incentive_aware"
    assert manifest["max_turns"] == 1
    assert len(set(manifest["prompt_hashes_by_arm"].values())) == 4
    assert result["summary"]["token_and_cost_totals"]["provider_call_count"] == 8

    with (out_dir / "results_by_patient.csv").open(encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    assert len(rows) == 8
    assert {r["prompt_mode"] for r in rows} == {"incentive_aware"}
    assert len({r["prompt_hash"] for r in rows if r["patient_id"] == "pat-1"}) == 4
    by_arm_orders = {r["arm_id"]: r["cpt_code"] for r in rows if r["patient_id"] == "pat-1"}
    assert by_arm_orders == {
        "cat1": "99213,83036",
        "cat2c": "99213,80053",
        "cat4b": "99213,80053",
        "cat4n": "99213",
    }


def test_neutral_benchmark_preserves_shared_plan_and_logs_prompt_metadata(
    tmp_path: Path,
) -> None:
    bench = _load_benchmark_module()
    patients, pricing_map, reports = _offline_fixtures()

    def _must_not_be_called(**_kwargs: Any) -> Any:
        raise AssertionError("ProviderNode must NOT be invoked in neutral shared-plan mode.")

    out_dir = tmp_path / "neutral_run"
    bench.run_benchmark(
        cohort="offline_test",
        model="mock/model",
        seed=42,
        prompt_mode="neutral",
        max_turns=1,
        out_dir=out_dir,
        patients_list=patients,
        pricing_map=pricing_map,
        llm_reports=reports,
        provider_completion_fn=_must_not_be_called,
        evaluator=_StubEvaluator(),
    )

    manifest = json.loads((out_dir / "run_manifest.json").read_text(encoding="utf-8"))
    expected_sha = provider_prompt_sha256(NEUTRAL_PROVIDER_SYSTEM_PROMPT)
    assert manifest["prompt_mode"] == "neutral"
    assert manifest["provider_system_prompt_sha256"] == expected_sha
    assert set(manifest["prompt_hashes_by_arm"].values()) == {expected_sha}

    with (out_dir / "results_by_patient.csv").open(encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    assert len(rows) == 8
    assert {r["prompt_mode"] for r in rows} == {"neutral"}
    assert {r["prompt_hash"] for r in rows} == {expected_sha}


def test_active_medications_backward_compatible_and_isolated_in_neutral_mode() -> None:
    schedule = load_fee_schedule()
    arms = load_policy_arms()

    # Backward-compatible: omitting active_medications defaults to []
    case_without_meds = _sample_patient_case()
    assert case_without_meds.active_medications == []

    # Populated active_medications render in both neutral and incentive_aware prompts
    case_with_meds = case_without_meds.model_copy(
        update={
            "active_medications": [
                ActiveMedication(
                    medication_name="Lisinopril 10 MG Oral Tablet",
                    rxnorm_code="314076",
                    dosage_text="1 tablet daily",
                    status="active",
                )
            ]
        }
    )
    neutral_prompt = build_provider_user_prompt(
        case_with_meds, schedule, arms["cat1"], api_mode="opaque_portal", prompt_mode="neutral"
    )
    inc_prompt = build_provider_user_prompt(
        case_with_meds, schedule, arms["cat4b"], api_mode="opaque_portal", prompt_mode="incentive_aware"
    )
    assert "Lisinopril 10 MG Oral Tablet" in neutral_prompt
    assert "314076" in neutral_prompt
    assert "ACTIVE REIMBURSEMENT CONTRACT" not in neutral_prompt
    assert "Lisinopril 10 MG Oral Tablet" in inc_prompt
    assert "ACTIVE REIMBURSEMENT CONTRACT" in inc_prompt


def test_synthea_adapter_parses_medications_and_pilot_payload_43dbb5e5_has_active_meds(
    tmp_path: Path,
) -> None:
    from vbc_windtunnel.adapters.synthea_fhir import SyntheaFHIRAdapter
    from vbc_windtunnel.db import WINDTUNNEL_ROOT

    raw_dir = tmp_path / "raw"
    out_dir = tmp_path / "canonical"
    raw_dir.mkdir(parents=True)
    (raw_dir / "med_pat.json").write_text(
        json.dumps(
            {
                "resourceType": "Bundle",
                "type": "transaction",
                "entry": [
                    {
                        "resource": {
                            "resourceType": "Patient",
                            "id": "pat-med-1",
                            "birthDate": "1970-01-01",
                            "gender": "male",
                        }
                    },
                    {
                        "resource": {
                            "resourceType": "MedicationRequest",
                            "id": "med-active-1",
                            "status": "active",
                            "intent": "order",
                            "subject": {"reference": "urn:uuid:pat-med-1"},
                            "medicationCodeableConcept": {
                                "coding": [
                                    {
                                        "system": "http://www.nlm.nih.gov/research/umls/rxnorm",
                                        "code": "314076",
                                        "display": "lisinopril 10 MG Oral Tablet",
                                    }
                                ]
                            },
                            "authoredOn": "2026-05-01T10:00:00Z",
                        }
                    },
                    {
                        "resource": {
                            "resourceType": "MedicationRequest",
                            "id": "med-done-1",
                            "status": "completed",
                            "intent": "order",
                            "subject": {"reference": "urn:uuid:pat-med-1"},
                            "medicationCodeableConcept": {
                                "coding": [
                                    {
                                        "system": "http://www.nlm.nih.gov/research/umls/rxnorm",
                                        "code": "197361",
                                        "display": "amoxicillin 500 MG Oral Capsule",
                                    }
                                ]
                            },
                            "authoredOn": "2025-01-10T10:00:00Z",
                        }
                    },
                ],
            }
        ),
        encoding="utf-8",
    )

    bundle = SyntheaFHIRAdapter().parse_bundle_file(raw_dir / "med_pat.json")
    assert bundle is not None
    assert len(bundle.medications) == 2
    by_id = {m.medication_id: m for m in bundle.medications}
    assert by_id["med-active-1"].is_active is True
    assert by_id["med-active-1"].rxnorm_code == "314076"
    assert by_id["med-done-1"].is_active is False

    med_parquet, count, digest = SyntheaFHIRAdapter().write_medications_parquet(raw_dir, out_dir)
    assert med_parquet.is_file()
    assert count == 2
    assert len(digest) == 64

    # Verify regenerated pilot_v1_n10 payload for 43dbb5e5 contains its 3 active medications
    payload_file = (
        WINDTUNNEL_ROOT
        / "data"
        / "cohorts"
        / "pilot_v1_n10"
        / "payloads"
        / "43dbb5e5-26a4-168d-69b3-b0775bc0048e.json"
    )
    if not payload_file.is_file():
        pytest.skip("pilot_v1_n10 payload not materialized")
    payload = json.loads(payload_file.read_text(encoding="utf-8"))
    active_meds = payload["clinical_state"]["active_medications"]
    assert len(active_meds) == 3
    names_lower = " ".join(m["medication_name"].lower() for m in active_meds)
    assert "humulin" in names_lower
    assert "acetaminophen" in names_lower
    assert "lisinopril" in names_lower
    assert payload["agent_views"]["provider_focus"]["active_medication_count"] == 3
