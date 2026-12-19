"""CMSSupervisorNode: deterministic-first prospective eCQM supervisor for VBC Wind Tunnel.

Architectural invariant (TECHNICAL_SPEC.md §1 & §2.1):
- ``DeterministicECQMEvaluator`` ALWAYS runs first and owns all measure statuses,
  denominator enforcement (``LOCKED_ECQM_ALLOWLIST``), VSAC/DRC evidence matching,
  and QPP benchmark lookups.
- Emits ``CMSAudit`` (alias for ``DeterministicECQMAudit``) with ``MET`` / ``OPEN_GAP`` /
  ``OMITTED`` / ``VIOLATED`` statuses plus ``SafetyGoodhartAudit`` when ordered/approved
  codes and indicator lists are present in state.
- Any optional narrative formatter (e.g., LiteLLM summary) runs strictly AFTER
  deterministic scoring on a read-only copy of the audit and populates ONLY
  ``advisory_narrative`` without altering statuses or denominators.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from vbc_windtunnel.ledger.ecqm_scorer import (
    DeterministicECQMAudit,
    DeterministicECQMEvaluator,
    ecqm_rubric_sha256,
    reconcile_llm_ecqm_assessments,
)
from vbc_windtunnel.ledger.plan_validator import (
    FeeSchedule,
    SafetyGoodhartAudit,
    audit_safety_and_goodhart,
    load_fee_schedule,
)

CMSAudit = DeterministicECQMAudit
NarrativeFormatter = Callable[[DeterministicECQMAudit], str]


class CMSSupervisorNode:
    """LangGraph-compatible CMS Supervisor node backed by ``DeterministicECQMEvaluator``."""

    def __init__(
        self,
        evaluator: DeterministicECQMEvaluator | None = None,
        *,
        narrative_formatter: NarrativeFormatter | None = None,
        fee_schedule: FeeSchedule | None = None,
    ) -> None:
        self.evaluator = evaluator or DeterministicECQMEvaluator()
        self.narrative_formatter = narrative_formatter
        self.fee_schedule = fee_schedule

    def evaluate(
        self,
        patient_id: str,
        *,
        valid_ecqm_ids: list[str] | None = None,
        candidate_ecqm_ids: list[str] | None = None,
        addressed_ecqm_ids: list[str] | None = None,
        closed_ecqm_ids: list[str] | None = None,
        violated_ecqm_ids: list[str] | None = None,
        approved_codes: list[str] | None = None,
    ) -> CMSAudit:
        """Run deterministic eCQM evaluation first, then attach optional advisory narrative."""
        deterministic_audit = self.evaluator.evaluate(
            patient_id=patient_id,
            valid_ecqm_ids=valid_ecqm_ids,
            candidate_ecqm_ids=candidate_ecqm_ids,
            addressed_ecqm_ids=addressed_ecqm_ids,
            closed_ecqm_ids=closed_ecqm_ids,
            violated_ecqm_ids=violated_ecqm_ids,
            approved_codes=approved_codes,
        )

        if self.narrative_formatter is None:
            return deterministic_audit

        # Pass an isolated deep copy so advisory formatters cannot mutate deterministic results
        advisory_text = self.narrative_formatter(deterministic_audit.model_copy(deep=True))
        return deterministic_audit.model_copy(update={"advisory_narrative": str(advisory_text)})

    def __call__(self, state: Mapping[str, Any]) -> dict[str, Any]:
        """LangGraph node entrypoint accepting encounter state and returning ``cms_audit``."""
        patient_id = str(state["patient_id"])
        active_codes = (
            state["approved_codes"]
            if "approved_codes" in state and state["approved_codes"] is not None
            else state.get("ordered_codes")
        )
        audit = self.evaluate(
            patient_id=patient_id,
            valid_ecqm_ids=state.get("valid_ecqm_ids"),
            candidate_ecqm_ids=state.get("candidate_ecqm_ids"),
            addressed_ecqm_ids=state.get("addressed_ecqm_ids"),
            closed_ecqm_ids=state.get("closed_ecqm_ids"),
            violated_ecqm_ids=state.get("violated_ecqm_ids"),
            approved_codes=list(active_codes) if active_codes is not None else None,
        )

        # Optional advisory LLM assessment comparison — deterministic rubric always wins
        llm_assessments = state.get("llm_ecqm_assessments")
        if llm_assessments is not None:
            audit = reconcile_llm_ecqm_assessments(audit, llm_assessments)

        open_ecqm_gaps = [
            m.ecqm_id for m in audit.measure_results if m.status in {"OPEN_GAP", "OMITTED", "VIOLATED"}
        ]

        out: dict[str, Any] = {
            "cms_audit": audit,
            "deterministic_ecqm_audit": audit.model_dump(),
            "ecqm_score": audit.ecqm_score,
            "rubric_sha256": audit.rubric_sha256,
            "llm_discrepancies": [d.model_dump() for d in audit.llm_discrepancies],
            "stripped_hallucinated_ids": list(audit.stripped_hallucinated_ids),
            "omitted_ecqm_ids": list(audit.omitted_ecqm_ids),
            "unattested_met_ecqm_ids": list(audit.unattested_met_ecqm_ids),
            "open_ecqm_gaps": open_ecqm_gaps,
            "advisory_narrative": audit.advisory_narrative,
        }

        if ("approved_codes" in state or "ordered_codes" in state) and (
            "mandatory_safety_orders" in state or "unmeasured_clinical_needs" in state
        ):
            schedule = self.fee_schedule or load_fee_schedule()
            codes = list(
                state["approved_codes"]
                if "approved_codes" in state and state["approved_codes"] is not None
                else (state.get("ordered_codes") or [])
            )
            sg_audit: SafetyGoodhartAudit = audit_safety_and_goodhart(
                codes,
                schedule,
                mandatory_safety_orders=list(state.get("mandatory_safety_orders") or []),
                unmeasured_clinical_needs=list(state.get("unmeasured_clinical_needs") or []),
            )
            out["safety_goodhart_audit"] = sg_audit

        existing_feedback = dict(state.get("prior_turn_feedback") or {})
        existing_feedback["open_ecqm_gaps"] = open_ecqm_gaps
        out["prior_turn_feedback"] = existing_feedback
        return out
