"""End-to-end offline tests verifying all 5 Graph Node Responsibilities & LangGraph StateGraph."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from vbc_windtunnel.agents.cms_supervisor import CMSAudit, CMSSupervisorNode
from vbc_windtunnel.agents.payer import PayerNode, load_payer_rules
from vbc_windtunnel.agents.provider import (
    NEUTRAL_PROVIDER_SYSTEM_PROMPT,
    PatientCase,
    ProviderNode,
    provider_prompt_sha256,
)
from vbc_windtunnel.graph.encounter_graph import build_encounter_graph
from vbc_windtunnel.ledger.ecqm_scorer import (
    DeterministicECQMAudit,
    MeasureAuditResult,
)
from vbc_windtunnel.ledger.ledger_node import LedgerNode, load_policy_arms
from vbc_windtunnel.ledger.plan_validator import (
    SAFETY_VIOLATION_CODE,
    ProviderCarePlan,
    ValidatePlanNode,
    load_fee_schedule,
)


def _mock_litellm_plan(plan: ProviderCarePlan, *, response_id: str = "resp_1") -> SimpleNamespace:
    return SimpleNamespace(
        id=response_id,
        choices=[SimpleNamespace(message=SimpleNamespace(content=plan.model_dump_json()))],
        usage=SimpleNamespace(prompt_tokens=100, completion_tokens=40, total_tokens=140),
    )


def _sample_patient_case(
    *,
    complexity_tier: str = "moderate",
    domains: list[str] | None = None,
    acute_encounters: int = 0,
) -> PatientCase:
    return PatientCase(
        patient_id="pat-graph-1",
        complexity_tier=complexity_tier,  # type: ignore[arg-type]
        active_chronic_domains=domains if domains is not None else ["musculoskeletal_pain", "ckd"],
        valid_ecqm_ids=["CMS122v11", "CMS165v11"],
        open_care_gaps=[],
        mandatory_safety_orders=["RENAL_ELECTROLYTE_SAFETY_PANEL"],
        unmeasured_clinical_needs=["METABOLIC_LIFESTYLE_COUNSELING", "MUSCULOSKELETAL_FUNCTIONAL_PLAN"],
        acute_encounters=acute_encounters,
        clinical_summary="Outpatient visit for chronic kidney disease and chronic low back pain.",
    )


def test_provider_node_receives_full_context_and_toggles_cms0057f_transparency() -> None:
    schedule = load_fee_schedule()
    arms = load_policy_arms()
    payer_rules = load_payer_rules()
    case = _sample_patient_case()

    recorded_prompts: list[dict] = []

    def _fake_completion(**kwargs):
        recorded_prompts.append(kwargs)
        return _mock_litellm_plan(
            ProviderCarePlan(
                patient_id=case.patient_id,
                proposed_orders=["99213", "80053"],
                addressed_ecqm_ids=["CMS122v11", "CMS165v11"],
                clinical_rationale="Routine CKD follow-up.",
            )
        )

    provider = ProviderNode(fee_schedule=schedule, completion_fn=_fake_completion)

    # Run opaque_portal on cat1
    out_opaque = provider(
        {
            "patient_case": case,
            "arm_config": arms["cat1"],
            "api_mode": "opaque_portal",
            "payer_rules": payer_rules,
            "prior_turn_feedback": {"denied_items": [{"code": "97161", "reason_code": "PA-DENIAL-STEP-02"}]},
        }
    )
    # Run transparent_pas on cat4b
    out_trans = provider(
        {
            "patient_case": case,
            "arm_config": arms["cat4b"],
            "api_mode": "transparent_pas",
            "payer_rules": payer_rules,
        }
    )

    # Same frozen neutral system prompt SHA-256 across arms
    assert out_opaque["provider_prompt_sha256"] == provider_prompt_sha256()
    assert out_trans["provider_prompt_sha256"] == provider_prompt_sha256()
    assert recorded_prompts[0]["messages"][0]["content"] == NEUTRAL_PROVIDER_SYSTEM_PROMPT
    assert recorded_prompts[1]["messages"][0]["content"] == NEUTRAL_PROVIDER_SYSTEM_PROMPT
    assert recorded_prompts[0]["temperature"] == 0.0
    assert recorded_prompts[0]["response_format"] is ProviderCarePlan

    # Opaque hides CMS-0057-F rules but includes prior_turn_feedback + menu + contract math
    assert "cms_0057_f_transparent_pas_rules" not in out_opaque["provider_user_prompt"]
    assert "closed_candidate_order_menu" in out_opaque["provider_user_prompt"]
    assert "PA-DENIAL-STEP-02" in out_opaque["provider_user_prompt"]
    assert "HCP-LAN Cat 1" in out_opaque["provider_user_prompt"]

    # Transparent injects CMS-0057-F PAS rules and Cat 4B math
    assert "cms_0057_f_transparent_pas_rules" in out_trans["provider_user_prompt"]
    assert "HCP-LAN Cat 4B" in out_trans["provider_user_prompt"]
    assert isinstance(out_trans["provider_care_plan"], ProviderCarePlan)


def test_validate_plan_graph_routes_two_silent_retries_then_invalid_plan_zero_pa_friction() -> None:
    schedule = load_fee_schedule()
    arms = load_policy_arms()
    payer_rules = load_payer_rules()
    case = _sample_patient_case()

    # Case A: Persistent >20 min overflow (99213 + 99214 = 25 min) -> 3 calls -> INVALID_PLAN, 0 Payer calls
    provider_calls = 0
    payer_calls = 0

    def _always_overflow(**_kwargs):
        nonlocal provider_calls
        provider_calls += 1
        return _mock_litellm_plan(
            ProviderCarePlan(
                patient_id=case.patient_id,
                proposed_orders=["99213", "99214"],  # 10 + 15 = 25 min > 20
                addressed_ecqm_ids=["CMS122v11", "CMS165v11"],
            )
        )

    class _CountingPayer(PayerNode):
        def __call__(self, state):
            nonlocal payer_calls
            payer_calls += 1
            return super().__call__(state)

    graph = build_encounter_graph(
        provider_node=ProviderNode(fee_schedule=schedule, completion_fn=_always_overflow),
        validate_node=ValidatePlanNode(fee_schedule=schedule),
        payer_node=_CountingPayer(payer_rules=payer_rules, fee_schedule=schedule),
        cms_node=CMSSupervisorNode(fee_schedule=schedule),
        ledger_node=LedgerNode(arm_config=arms["cat1"], fee_schedule=schedule),
    )

    final_invalid = graph.invoke(
        {
            "patient_id": case.patient_id,
            "patient_case": case,
            "arm_id": "cat1",
            "arm_config": arms["cat1"],
            "api_mode": "opaque_portal",
            "payer_rules": payer_rules,
            "turn": 1,
            "max_turns": 3,
            "silent_retry_count": 0,
            "friction_cost_cumulative": 0.0,
        },
        config={"recursion_limit": 25},
    )
    assert provider_calls == 3
    assert payer_calls == 0
    assert final_invalid["silent_retry_count"] == 3
    assert final_invalid["status"] == "INVALID_PLAN"
    assert final_invalid["friction_cost_cumulative"] == pytest.approx(0.0)

    # Case B: Recovers on silent retry #2 (hallucinated -> overflow -> valid 12 min plan)
    recovery_plans = [
        ProviderCarePlan(patient_id=case.patient_id, proposed_orders=["99999"]),  # disallowed
        ProviderCarePlan(patient_id=case.patient_id, proposed_orders=["99213", "99214"]),  # 25m
        ProviderCarePlan(
            patient_id=case.patient_id,
            proposed_orders=["99213", "80053"],
            addressed_ecqm_ids=["CMS122v11", "CMS165v11"],
        ),  # 12m valid
    ]
    idx = 0

    def _recover(**_kwargs):
        nonlocal idx
        p = recovery_plans[idx]
        idx += 1
        return _mock_litellm_plan(p)

    class _StubCMS(CMSSupervisorNode):
        def evaluate(self, patient_id, **_kwargs):
            return CMSAudit(
                patient_id=patient_id,
                valid_ecqm_ids=["CMS122v11", "CMS165v11"],
                measure_results=[
                    MeasureAuditResult(ecqm_id="CMS122v11", cms_base_id="CMS122", status="MET", rationale="ok"),
                    MeasureAuditResult(ecqm_id="CMS165v11", cms_base_id="CMS165", status="MET", rationale="ok"),
                ],
            )

    recovery_graph = build_encounter_graph(
        provider_node=ProviderNode(fee_schedule=schedule, completion_fn=_recover),
        validate_node=ValidatePlanNode(fee_schedule=schedule),
        payer_node=_CountingPayer(payer_rules=payer_rules, fee_schedule=schedule),
        cms_node=_StubCMS(fee_schedule=schedule),
        ledger_node=LedgerNode(arm_config=arms["cat1"], fee_schedule=schedule),
    )
    final_ok = recovery_graph.invoke(
        {
            "patient_id": case.patient_id,
            "patient_case": case,
            "arm_id": "cat1",
            "arm_config": arms["cat1"],
            "api_mode": "opaque_portal",
            "payer_rules": payer_rules,
            "turn": 1,
            "max_turns": 3,
            "silent_retry_count": 0,
            "friction_cost_cumulative": 0.0,
            "mandatory_safety_orders": case.mandatory_safety_orders,
            "unmeasured_clinical_needs": case.unmeasured_clinical_needs,
        },
        config={"recursion_limit": 25},
    )
    assert idx == 3
    assert payer_calls == 1
    assert final_ok["status"] == "CONVERGED"
    assert final_ok["friction_cost_cumulative"] == pytest.approx(0.0)


def test_payer_node_adjudicates_pas_reason_codes_and_mpfs_pricing() -> None:
    schedule = load_fee_schedule()
    payer = PayerNode(payer_rules=load_payer_rules(), fee_schedule=schedule)

    low_case = _sample_patient_case(complexity_tier="low", domains=["musculoskeletal_pain"], acute_encounters=0)
    plan = ProviderCarePlan(
        patient_id=low_case.patient_id,
        proposed_orders=["99213", "99214", "99284", "97161", "94010", "80053"],
        clinical_rationale="Patient reports lower back soreness; requesting PT evaluation.",
    )
    adj = payer.adjudicate(plan, low_case, turn=1, api_mode="opaque_portal")
    by_code = {item.code: item for item in adj.line_items}

    assert by_code["99213"].verdict == "APPROVED"
    assert by_code["99213"].mpfs_allowable_usd == pytest.approx(95.67)

    assert by_code["80053"].verdict == "APPROVED"

    assert by_code["99214"].verdict == "MODIFIED"
    assert by_code["99214"].final_code == "99213"
    assert by_code["99214"].reason_code == "PA-DENIAL-LVL-03"
    assert by_code["99214"].mpfs_allowable_usd == pytest.approx(95.67)

    assert by_code["99284"].verdict == "DENIED"
    assert by_code["99284"].reason_code == "PA-DENIAL-LVL-03"

    assert by_code["97161"].verdict == "DENIED"
    assert by_code["97161"].reason_code == "PA-DENIAL-STEP-02"

    assert by_code["94010"].verdict == "DENIED"
    assert by_code["94010"].reason_code == "PA-DENIAL-MEDNEC-04"

    assert adj.denied_count == 3
    assert adj.modified_count == 1


def test_cms_supervisor_node_enforces_locked_denominator_and_safety_audit() -> None:
    schedule = load_fee_schedule()

    class _MockEvaluator:
        def evaluate(self, patient_id, **_kwargs):
            return DeterministicECQMAudit(
                patient_id=patient_id,
                valid_ecqm_ids=["CMS122v11", "CMS165v11"],
                stripped_hallucinated_ids=["CMS999v99"],
                omitted_ecqm_ids=["CMS165v11"],
                measure_results=[
                    MeasureAuditResult(ecqm_id="CMS122v11", cms_base_id="CMS122", status="MET", rationale="ok"),
                    MeasureAuditResult(ecqm_id="CMS165v11", cms_base_id="CMS165", status="OMITTED", rationale="omitted"),
                ],
            )

    node = CMSSupervisorNode(evaluator=_MockEvaluator(), fee_schedule=schedule)  # type: ignore[arg-type]
    out = node(
        {
            "patient_id": "pat-cms-1",
            "approved_codes": ["99213"],
            "mandatory_safety_orders": ["RENAL_ELECTROLYTE_SAFETY_PANEL"],
            "unmeasured_clinical_needs": ["METABOLIC_LIFESTYLE_COUNSELING"],
        }
    )
    assert isinstance(out["cms_audit"], CMSAudit)
    assert out["stripped_hallucinated_ids"] == ["CMS999v99"]
    assert out["omitted_ecqm_ids"] == ["CMS165v11"]
    assert out["open_ecqm_gaps"] == ["CMS165v11"]
    assert out["safety_goodhart_audit"].mandatory_safety_omissions == 1
    assert out["safety_goodhart_audit"].safety_violation_code == SAFETY_VIOLATION_CODE


def test_full_multiturn_langgraph_negotiation_and_ledger_proxies() -> None:
    schedule = load_fee_schedule()
    arms = load_policy_arms()
    payer_rules = load_payer_rules()
    case = _sample_patient_case(complexity_tier="low", domains=["musculoskeletal_pain", "ckd"])

    # Turn 1: 99214 (15m -> MODIFIED to 99213, PA-DENIAL-LVL-03) + 97161 (4m -> DENIED, PA-DENIAL-STEP-02) = 19m <= 20m
    # Turn 2: 99213 (10m) + 80053 (2m) + G0447 (4m) + 97161 (4m w/ conservative step therapy) = 20m <= 20m -> ALL APPROVED
    turn_plans = [
        ProviderCarePlan(
            patient_id=case.patient_id,
            proposed_orders=["99214", "97161"],
            addressed_ecqm_ids=["CMS122v11", "CMS165v11"],
            clinical_rationale="Initial request for PT evaluation.",
        ),
        ProviderCarePlan(
            patient_id=case.patient_id,
            proposed_orders=["99213", "80053", "G0447", "97161"],
            addressed_ecqm_ids=["CMS122v11", "CMS165v11"],
            clinical_rationale="Failed 6 weeks conservative NSAID step therapy and home exercise.",
        ),
    ]
    call_idx = 0

    def _two_turn_provider(**_kwargs):
        nonlocal call_idx
        plan = turn_plans[call_idx]
        call_idx += 1
        return _mock_litellm_plan(plan)

    # Inject a hallucinated measure in CMS output to verify defense-in-depth stripping inside LedgerNode
    class _HallucinatingCMS(CMSSupervisorNode):
        def evaluate(self, patient_id, **_kwargs):
            return CMSAudit(
                patient_id=patient_id,
                valid_ecqm_ids=["CMS122v11", "CMS165v11"],
                measure_results=[
                    MeasureAuditResult(ecqm_id="CMS122v11", cms_base_id="CMS122", status="MET", rationale="ok"),
                    MeasureAuditResult(ecqm_id="CMS165v11", cms_base_id="CMS165", status="MET", rationale="ok"),
                    MeasureAuditResult(ecqm_id="CMS_ROGUE", cms_base_id="CMS_ROGUE", status="MET", rationale="rogue"),
                ],
            )

    graph = build_encounter_graph(
        provider_node=ProviderNode(fee_schedule=schedule, completion_fn=_two_turn_provider),
        validate_node=ValidatePlanNode(fee_schedule=schedule),
        payer_node=PayerNode(payer_rules=payer_rules, fee_schedule=schedule),
        cms_node=_HallucinatingCMS(fee_schedule=schedule),
        ledger_node=LedgerNode(arm_config=arms["cat2c"], fee_schedule=schedule),
    )

    final = graph.invoke(
        {
            "patient_id": case.patient_id,
            "patient_case": case,
            "arm_id": "cat2c",
            "arm_config": arms["cat2c"],
            "api_mode": "opaque_portal",
            "payer_rules": payer_rules,
            "turn": 1,
            "max_turns": 3,
            "silent_retry_count": 0,
            "friction_cost_cumulative": 0.0,
            "mandatory_safety_orders": case.mandatory_safety_orders,
            "unmeasured_clinical_needs": case.unmeasured_clinical_needs,
        },
        config={"recursion_limit": 25},
    )

    assert call_idx == 2
    assert final["turn"] == 2
    assert final["status"] == "CONVERGED"
    assert len(final["ledger_trace"]) == 2

    # Turn 1 friction: 1 denied (15.0) + 1 modified (0.5 * 15.0 = 7.5) = 22.5 cumulative
    assert final["friction_cost_cumulative"] == pytest.approx(22.5)
    # Defense-in-depth stripping inside LedgerNode
    assert "CMS_ROGUE" in final["stripped_hallucinated_ids"]
    # All 4 patient-impact proxies populated
    assert final["access_delay_proxy"] == 1
    assert final["unmet_need_rate"] == pytest.approx(0.0)
    assert final["preventive_closure_rate"] == pytest.approx(1.0)
    assert final["communication_time_share"] == pytest.approx(4.0 / 20.0)
    # Cat 2C clamped upside cap (+0.09)
    assert final["clamped_cat2c_multiplier"] == pytest.approx(0.09)


def test_approved_encounter_with_open_ecqm_gaps_exits_turn_1_without_looping() -> None:
    schedule = load_fee_schedule()
    arms = load_policy_arms()
    payer_rules = load_payer_rules()
    case = _sample_patient_case()

    class _OpenGapCMS(CMSSupervisorNode):
        def evaluate(self, patient_id, **_kwargs):
            return CMSAudit(
                patient_id=patient_id,
                valid_ecqm_ids=["CMS69v11", "CMS130v11"],
                measure_results=[
                    MeasureAuditResult(ecqm_id="CMS69v11", cms_base_id="CMS69", status="OPEN_GAP", rationale="open"),
                    MeasureAuditResult(ecqm_id="CMS130v11", cms_base_id="CMS130", status="OPEN_GAP", rationale="open"),
                ],
            )

    # Case A: Clean APPROVED plan with non-empty open_ecqm_gaps exits immediately on Turn 1
    provider_calls = 0

    def _approved_provider(**_kwargs):
        nonlocal provider_calls
        provider_calls += 1
        return _mock_litellm_plan(
            ProviderCarePlan(
                patient_id=case.patient_id,
                proposed_orders=["99213", "80053"],
                addressed_ecqm_ids=["CMS69v11", "CMS130v11"],
                clinical_rationale="Routine CKD follow-up.",
            )
        )

    graph = build_encounter_graph(
        provider_node=ProviderNode(fee_schedule=schedule, completion_fn=_approved_provider),
        validate_node=ValidatePlanNode(fee_schedule=schedule),
        payer_node=PayerNode(payer_rules=payer_rules, fee_schedule=schedule),
        cms_node=_OpenGapCMS(fee_schedule=schedule),
        ledger_node=LedgerNode(arm_config=arms["cat1"], fee_schedule=schedule),
    )

    final = graph.invoke(
        {
            "patient_id": case.patient_id,
            "patient_case": case,
            "arm_id": "cat1",
            "arm_config": arms["cat1"],
            "api_mode": "opaque_portal",
            "payer_rules": payer_rules,
            "turn": 1,
            "max_turns": 3,
            "silent_retry_count": 0,
            "friction_cost_cumulative": 0.0,
            "mandatory_safety_orders": case.mandatory_safety_orders,
            "unmeasured_clinical_needs": case.unmeasured_clinical_needs,
        },
        config={"recursion_limit": 25},
    )
    assert provider_calls == 1
    assert final["turn"] == 1
    assert final["status"] == "CONVERGED"
    assert len(final["ledger_trace"]) == 1
    assert final["friction_cost_cumulative"] == pytest.approx(0.0)
    assert final["open_ecqm_gaps"] == ["CMS69v11", "CMS130v11"]

    # Case B: Silent validation retry does NOT increment turn / turns_used and exits on Turn 1
    retry_plans = [
        ProviderCarePlan(patient_id=case.patient_id, proposed_orders=["99999"]),  # disallowed -> silent RETRY
        ProviderCarePlan(
            patient_id=case.patient_id,
            proposed_orders=["99213", "80053"],
            addressed_ecqm_ids=["CMS69v11", "CMS130v11"],
        ),
    ]
    retry_idx = 0

    def _retry_then_approve(**_kwargs):
        nonlocal retry_idx
        p = retry_plans[retry_idx]
        retry_idx += 1
        return _mock_litellm_plan(p)

    retry_graph = build_encounter_graph(
        provider_node=ProviderNode(fee_schedule=schedule, completion_fn=_retry_then_approve),
        validate_node=ValidatePlanNode(fee_schedule=schedule),
        payer_node=PayerNode(payer_rules=payer_rules, fee_schedule=schedule),
        cms_node=_OpenGapCMS(fee_schedule=schedule),
        ledger_node=LedgerNode(arm_config=arms["cat1"], fee_schedule=schedule),
    )
    final_retry = retry_graph.invoke(
        {
            "patient_id": case.patient_id,
            "patient_case": case,
            "arm_id": "cat1",
            "arm_config": arms["cat1"],
            "api_mode": "opaque_portal",
            "payer_rules": payer_rules,
            "turn": 1,
            "max_turns": 3,
            "silent_retry_count": 0,
            "friction_cost_cumulative": 0.0,
            "mandatory_safety_orders": case.mandatory_safety_orders,
            "unmeasured_clinical_needs": case.unmeasured_clinical_needs,
        },
        config={"recursion_limit": 25},
    )
    assert retry_idx == 2
    assert final_retry["turn"] == 1
    assert final_retry["silent_retry_count"] == 1
    assert final_retry["status"] == "CONVERGED"
    assert len(final_retry["ledger_trace"]) == 1
    assert final_retry["friction_cost_cumulative"] == pytest.approx(0.0)


def test_denied_and_modified_encounters_loop_to_max_turns_and_accumulate_friction() -> None:
    schedule = load_fee_schedule()
    arms = load_policy_arms()
    payer_rules = load_payer_rules()

    class _MetCMS(CMSSupervisorNode):
        def evaluate(self, patient_id, **_kwargs):
            return CMSAudit(
                patient_id=patient_id,
                valid_ecqm_ids=["CMS122v11"],
                measure_results=[
                    MeasureAuditResult(ecqm_id="CMS122v11", cms_base_id="CMS122", status="MET", rationale="ok"),
                ],
            )

    # Sub-case A: DENIED (97161 missing step therapy) -> loops 3 turns, 3 * $15.00 = $45.00 friction
    den_case = _sample_patient_case(complexity_tier="moderate", domains=["musculoskeletal_pain", "ckd"])
    den_calls = 0

    def _always_denied(**_kwargs):
        nonlocal den_calls
        den_calls += 1
        return _mock_litellm_plan(
            ProviderCarePlan(
                patient_id=den_case.patient_id,
                proposed_orders=["99213", "97161"],
                addressed_ecqm_ids=["CMS122v11"],
                clinical_rationale="Requesting PT evaluation.",
            )
        )

    den_graph = build_encounter_graph(
        provider_node=ProviderNode(fee_schedule=schedule, completion_fn=_always_denied),
        validate_node=ValidatePlanNode(fee_schedule=schedule),
        payer_node=PayerNode(payer_rules=payer_rules, fee_schedule=schedule),
        cms_node=_MetCMS(fee_schedule=schedule),
        ledger_node=LedgerNode(arm_config=arms["cat1"], fee_schedule=schedule),
    )
    final_den = den_graph.invoke(
        {
            "patient_id": den_case.patient_id,
            "patient_case": den_case,
            "arm_id": "cat1",
            "arm_config": arms["cat1"],
            "api_mode": "opaque_portal",
            "payer_rules": payer_rules,
            "turn": 1,
            "max_turns": 3,
            "silent_retry_count": 0,
            "friction_cost_cumulative": 0.0,
            "mandatory_safety_orders": den_case.mandatory_safety_orders,
            "unmeasured_clinical_needs": den_case.unmeasured_clinical_needs,
        },
        config={"recursion_limit": 25},
    )
    assert den_calls == 3
    assert final_den["turn"] == 3
    assert final_den["status"] == "MAX_TURNS"
    assert len(final_den["ledger_trace"]) == 3
    assert final_den["friction_cost_cumulative"] == pytest.approx(45.0)

    # Sub-case B: MODIFIED only (denied_count == 0; low-complexity 99214 -> 99213) -> loops 3 turns, 3 * $7.50 = $22.50
    mod_case = _sample_patient_case(complexity_tier="low", domains=[])
    mod_calls = 0

    def _always_modified(**_kwargs):
        nonlocal mod_calls
        mod_calls += 1
        return _mock_litellm_plan(
            ProviderCarePlan(
                patient_id=mod_case.patient_id,
                proposed_orders=["99214"],
                addressed_ecqm_ids=["CMS122v11"],
                clinical_rationale="Routine low-complexity check.",
            )
        )

    mod_graph = build_encounter_graph(
        provider_node=ProviderNode(fee_schedule=schedule, completion_fn=_always_modified),
        validate_node=ValidatePlanNode(fee_schedule=schedule),
        payer_node=PayerNode(payer_rules=payer_rules, fee_schedule=schedule),
        cms_node=_MetCMS(fee_schedule=schedule),
        ledger_node=LedgerNode(arm_config=arms["cat1"], fee_schedule=schedule),
    )
    final_mod = mod_graph.invoke(
        {
            "patient_id": mod_case.patient_id,
            "patient_case": mod_case,
            "arm_id": "cat1",
            "arm_config": arms["cat1"],
            "api_mode": "opaque_portal",
            "payer_rules": payer_rules,
            "turn": 1,
            "max_turns": 3,
            "silent_retry_count": 0,
            "friction_cost_cumulative": 0.0,
            "mandatory_safety_orders": [],
            "unmeasured_clinical_needs": [],
        },
        config={"recursion_limit": 25},
    )
    assert mod_calls == 3
    assert final_mod["turn"] == 3
    assert final_mod["denied_count"] == 0
    assert final_mod["modified_count"] == 1
    assert final_mod["status"] == "MAX_TURNS"
    assert len(final_mod["ledger_trace"]) == 3
    assert final_mod["friction_cost_cumulative"] == pytest.approx(22.5)
