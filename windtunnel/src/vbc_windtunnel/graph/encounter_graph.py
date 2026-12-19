"""LangGraph 5-node encounter StateGraph (TECHNICAL_SPEC.md §2.1).

State transitions:
    ProviderNode -> ValidatePlan
    ValidatePlan --(RETRY, silent_retry_count <= 2)--> ProviderNode   [0 PA friction]
    ValidatePlan --(INVALID_PLAN, silent_retry_count > 2)--> TerminateInvalid -> FinalizeEncounter
    ValidatePlan --(VALID)--> PayerNode -> CMSSupervisorNode -> LedgerNode -> CheckConvergence
    CheckConvergence --(no DENIED/MODIFIED verdicts OR turn >= max_turns OR provider_stop)--> FinalizeEncounter
    CheckConvergence --(else)--> PrepareNextTurn -> ProviderNode
"""

from __future__ import annotations

from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph

from vbc_windtunnel.agents.cms_supervisor import CMSSupervisorNode
from vbc_windtunnel.agents.payer import PayerNode
from vbc_windtunnel.agents.provider import ProviderNode
from vbc_windtunnel.ledger.ledger_node import LedgerNode
from vbc_windtunnel.ledger.plan_validator import ValidatePlanNode


class EncounterState(TypedDict, total=False):
    patient_id: str
    patient_case: Any
    arm_id: str
    arm_config: Any
    api_mode: str
    payer_rules: dict[str, Any]
    turn: int
    max_turns: int
    silent_retry_count: int
    provider_stop: bool

    provider_care_plan: Any
    ordered_codes: list[str]
    addressed_ecqm_ids: list[str]
    closed_ecqm_ids: list[str]
    valid_ecqm_ids: list[str]
    candidate_ecqm_ids: list[str]
    violated_ecqm_ids: list[str]
    mandatory_safety_orders: list[str]
    unmeasured_clinical_needs: list[str]
    prompt_mode: str
    provider_prompt_sha256: str
    provider_arm_prompt_hash: str
    provider_user_prompt: str
    provider_user_prompt_sha256: str
    provider_response_id: str | None
    provider_prompt_tokens: int
    provider_completion_tokens: int
    provider_total_tokens: int | None
    provider_estimated_cost_usd: float
    provider_call_count: int
    llm_ecqm_assessments: list[Any]
    rubric_sha256: str
    llm_discrepancies: list[dict[str, Any]]

    plan_validation: Any
    plan_status: str
    total_time_min: float
    validation_errors: list[str]

    payer_adjudication: Any
    approved_codes: list[str]
    approved_allowable_usd: float
    delivery_cost_usd: float
    denied_count: int
    modified_count: int
    had_turn1_denial: bool
    prior_turn_feedback: dict[str, Any]

    cms_audit: Any
    deterministic_ecqm_audit: dict[str, Any]
    safety_goodhart_audit: Any
    ecqm_score: float
    stripped_hallucinated_ids: list[str]
    omitted_ecqm_ids: list[str]
    open_ecqm_gaps: list[str]
    advisory_narrative: str | None

    ledger_record: Any
    ledger_trace: list[dict[str, Any]]
    clamped_cat2c_multiplier: float | None
    base_settlement: float
    policy_adjustment: float
    friction_cost_cumulative: float
    net_margin: float
    mandatory_safety_omissions: int
    safety_violation_code: str | None
    unmeasured_need_omissions: int
    access_delay_proxy: int
    unmet_need_rate: float
    preventive_closure_rate: float
    communication_time_share: float

    status: str


def _route_after_validate(state: EncounterState) -> str:
    plan_status = state.get("plan_status")
    if plan_status == "VALID":
        return "PayerNode"
    if plan_status == "RETRY":
        return "ProviderNode"
    return "TerminateInvalid"


def _needs_payer_renegotiation(state: EncounterState) -> bool:
    """Return True only when PayerNode emitted at least one DENIED or MODIFIED verdict."""
    if int(state.get("denied_count", 0)) > 0 or int(state.get("modified_count", 0)) > 0:
        return True
    payer_adj = state.get("payer_adjudication")
    if payer_adj is not None:
        line_items = (
            payer_adj.get("line_items")
            if isinstance(payer_adj, dict)
            else getattr(payer_adj, "line_items", None)
        ) or []
        for item in line_items:
            verdict = item.get("verdict") if isinstance(item, dict) else getattr(item, "verdict", None)
            if verdict in {"DENIED", "MODIFIED"}:
                return True
    return False


def _route_after_convergence(state: EncounterState) -> str:
    turn = int(state.get("turn", 1))
    max_turns = int(state.get("max_turns", 3))
    provider_stop = bool(state.get("provider_stop", False))
    if (not _needs_payer_renegotiation(state)) or turn >= max_turns or provider_stop:
        return "FinalizeEncounter"
    return "PrepareNextTurn"


def _terminate_invalid(state: EncounterState) -> dict[str, Any]:
    return {
        "status": "INVALID_PLAN",
        "friction_cost_cumulative": float(state.get("friction_cost_cumulative", 0.0)),
    }


def _check_convergence(state: EncounterState) -> dict[str, Any]:
    turn = int(state.get("turn", 1))
    max_turns = int(state.get("max_turns", 3))
    if not _needs_payer_renegotiation(state):
        return {"status": "CONVERGED"}
    if turn >= max_turns:
        return {"status": "MAX_TURNS"}
    return {"status": "CONVERGED" if bool(state.get("provider_stop", False)) else "IN_PROGRESS"}


def _prepare_next_turn(state: EncounterState) -> dict[str, Any]:
    return {
        "turn": int(state.get("turn", 1)) + 1,
        "silent_retry_count": 0,
        "validation_errors": [],
    }


def _finalize_encounter(state: EncounterState) -> dict[str, Any]:
    return {"status": str(state.get("status") or "CONVERGED")}


def build_encounter_graph(
    *,
    provider_node: ProviderNode | Any,
    validate_node: ValidatePlanNode | Any,
    payer_node: PayerNode | Any,
    cms_node: CMSSupervisorNode | Any,
    ledger_node: LedgerNode | Any,
) -> Any:
    """Compile and return the 5-node LangGraph encounter StateGraph."""
    graph: StateGraph = StateGraph(EncounterState)
    graph.add_node("ProviderNode", provider_node)
    graph.add_node("ValidatePlan", validate_node)
    graph.add_node("TerminateInvalid", _terminate_invalid)
    graph.add_node("PayerNode", payer_node)
    graph.add_node("CMSSupervisorNode", cms_node)
    graph.add_node("LedgerNode", ledger_node)
    graph.add_node("CheckConvergence", _check_convergence)
    graph.add_node("PrepareNextTurn", _prepare_next_turn)
    graph.add_node("FinalizeEncounter", _finalize_encounter)

    graph.add_edge(START, "ProviderNode")
    graph.add_edge("ProviderNode", "ValidatePlan")
    graph.add_conditional_edges(
        "ValidatePlan",
        _route_after_validate,
        {
            "ProviderNode": "ProviderNode",
            "PayerNode": "PayerNode",
            "TerminateInvalid": "TerminateInvalid",
        },
    )
    graph.add_edge("TerminateInvalid", "FinalizeEncounter")
    graph.add_edge("PayerNode", "CMSSupervisorNode")
    graph.add_edge("CMSSupervisorNode", "LedgerNode")
    graph.add_edge("LedgerNode", "CheckConvergence")
    graph.add_conditional_edges(
        "CheckConvergence",
        _route_after_convergence,
        {
            "PrepareNextTurn": "PrepareNextTurn",
            "FinalizeEncounter": "FinalizeEncounter",
        },
    )
    graph.add_edge("PrepareNextTurn", "ProviderNode")
    graph.add_edge("FinalizeEncounter", END)
    return graph.compile()
