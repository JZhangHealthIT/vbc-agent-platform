#!/usr/bin/env python3
"""Run the 10-patient pilot_v1_n10 4-arm VBC Wind Tunnel benchmark via LiteLLM.

Executes all post-validator enforcement layers for every patient x arm row (40 rows):
- ``ValidatePlanNode`` (closed ``config/fee_schedule.json`` menu & 20-minute visit cap)
- ``PayerNode`` (``config/payer_rules.json`` + CY 2026 MPFS rates + Da Vinci PAS codes)
- ``CMSSupervisorNode`` (frozen ``FROZEN_ECQM_RUBRIC`` + ``SafetyGoodhartAudit`` +
  ``reconcile_llm_ecqm_assessments`` with ``resolution='DETERMINISTIC_WINS'``)
- ``LedgerNode`` (``rubric_sha256`` verification, denominator stripping, Cat 2C
  ``[-0.09, +0.09]`` clamping, Cat 4B clawbacks, cumulative PA friction, and 4 proxies)

Usage (inside Docker per AGENTS.md):
    docker compose --env-file .env -f windtunnel/docker-compose.yml run --rm windtunnel \
        python scripts/run_pilot_benchmark.py --cohort pilot_v1_n10 --out experiments/pilot_v1_n10
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import platform
import statistics
import subprocess
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import duckdb

from vbc_windtunnel.agents.cms_supervisor import CMSSupervisorNode
from vbc_windtunnel.agents.gemini_smoke_tester import (
    DEFAULT_GEMINI_MODEL,
    GeminiSmokeTestReport,
    prompt_template_sha256,
    resolve_default_model,
    run_gemini_smoke_test,
)
from vbc_windtunnel.agents.payer import DEFAULT_PAYER_RULES_PATH, PayerNode, load_payer_rules
from vbc_windtunnel.agents.provider import (
    ActiveMedication,
    PatientCase,
    PromptMode,
    ProviderNode,
    get_provider_system_prompt,
    provider_arm_prompt_hash,
    provider_prompt_sha256,
)
from vbc_windtunnel.db import WINDTUNNEL_ROOT
from vbc_windtunnel.graph.encounter_graph import build_encounter_graph
from vbc_windtunnel.ledger.ecqm_scorer import (
    FROZEN_ECQM_RUBRIC,
    DeterministicECQMEvaluator,
    ECQMReferencePaths,
    ecqm_rubric_sha256,
)
from vbc_windtunnel.ledger.ledger_node import (
    DEFAULT_POLICY_ARMS_PATH,
    POLICY_ARMS_SCHEMA_VERSION,
    LedgerNode,
    PolicyArmConfig,
    PolicyArmId,
    load_policy_arms,
    render_contract_context,
    resolve_b_cap_usd,
)
from vbc_windtunnel.ledger.plan_validator import (
    DEFAULT_FEE_SCHEDULE_PATH,
    FeeSchedule,
    ProviderCarePlan,
    ValidatePlanNode,
    load_fee_schedule,
)


def _sha256_file(path: Path) -> str | None:
    if not path.is_file():
        return None
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _git_metadata() -> tuple[str, bool]:
    try:
        sha = subprocess.check_output(
            ["git", "-c", "safe.directory=/app", "rev-parse", "HEAD"], text=True
        ).strip()
        dirty = bool(
            subprocess.check_output(
                ["git", "-c", "safe.directory=/app", "status", "--porcelain"], text=True
            ).strip()
        )
        return sha, dirty
    except Exception:
        return "unknown", True


def _load_patient_pricing_map(cohort_id: str) -> dict[str, dict[str, Any]]:
    """Lookup latest mapped CY 2026 MPFS rate and Silver episode metadata per pilot patient."""
    con = duckdb.connect(":memory:")
    try:
        rows = con.execute(
            f"""
            WITH ranked_enc AS (
                SELECT
                    e.patient_id,
                    p.cpt_code,
                    p.medicare_non_fac_rate_usd,
                    ROW_NUMBER() OVER (
                        PARTITION BY e.patient_id ORDER BY e.start_datetime DESC NULLS LAST
                    ) AS rn
                FROM read_parquet('{(WINDTUNNEL_ROOT / "data/canonical/encounters.parquet").as_posix()}') AS e
                INNER JOIN read_parquet('{(WINDTUNNEL_ROOT / "data/reference/gold_pilot_encounter_pricing.parquet").as_posix()}') AS p
                    ON TRIM(CAST(e.type_code AS VARCHAR)) = TRIM(CAST(p.snomed_code AS VARCHAR))
                WHERE p.pricing_status = 'MAPPED_OK'
                  AND p.medicare_non_fac_rate_usd IS NOT NULL
            )
            SELECT
                c.patient_id,
                c.complexity_tier,
                c.acute_encounters,
                ep.active_chronic_domains,
                ep.valid_ecqm_ids,
                ep.open_care_gaps,
                ep.mandatory_safety_orders,
                ep.unmeasured_clinical_needs,
                r.cpt_code,
                r.medicare_non_fac_rate_usd
            FROM read_parquet('{(WINDTUNNEL_ROOT / "data/cohorts" / cohort_id / "cohort.parquet").as_posix()}') AS c
            INNER JOIN read_parquet('{(WINDTUNNEL_ROOT / "data/canonical/patient_episodes.parquet").as_posix()}') AS ep
                ON c.patient_id = ep.patient_id
            LEFT JOIN ranked_enc AS r
                ON c.patient_id = r.patient_id AND r.rn = 1
            ORDER BY c.complexity_tier, c.patient_id
            """
        ).fetchall()
    finally:
        con.close()

    return {
        str(r[0]): {
            "complexity_tier": str(r[1]),
            "acute_encounters": int(r[2] or 0),
            "active_chronic_domains": list(r[3] or []),
            "valid_ecqm_ids": list(r[4] or []),
            "open_care_gaps": list(r[5] or []),
            "mandatory_safety_orders": list(r[6] or []),
            "unmeasured_clinical_needs": list(r[7] or []),
            "cpt_code": str(r[8]) if r[8] is not None else "UNMAPPED",
            "mpfs_non_fac_rate_usd": float(r[9]) if r[9] is not None else 0.0,
        }
        for r in rows
    }


def resolve_output_dir(
    cohort: str,
    *,
    prompt_mode: PromptMode = "neutral",
    max_turns: int = 1,
    out: Path | None = None,
) -> Path:
    """Resolve benchmark output directory while preventing overwrites of pilot_v1_n10."""
    protected_dir = (WINDTUNNEL_ROOT / "experiments" / "pilot_v1_n10").resolve()
    if out is not None:
        resolved = (out if out.is_absolute() else (WINDTUNNEL_ROOT / out)).resolve()
        if prompt_mode == "incentive_aware" and resolved == protected_dir:
            raise ValueError(
                "Refusing to overwrite experiments/pilot_v1_n10 in incentive_aware mode; "
                "pass a distinct --out directory."
            )
        return resolved

    if prompt_mode == "neutral" and max_turns == 1:
        return WINDTUNNEL_ROOT / "experiments" / cohort
    if prompt_mode == "incentive_aware":
        return WINDTUNNEL_ROOT / "experiments" / f"{cohort}_incentive_aware_t{max_turns}"
    return WINDTUNNEL_ROOT / "experiments" / f"{cohort}_neutral_t{max_turns}"


def _summarize_payer_verdict(payer_adj: Any | None) -> tuple[str, str]:
    if payer_adj is None or not payer_adj.line_items:
        return "NONE", "NONE"
    if payer_adj.denied_count > 0:
        verdict = "DENIED"
    elif payer_adj.modified_count > 0:
        verdict = "MODIFIED"
    else:
        verdict = "APPROVED"
    reason_code = next(
        (item.reason_code for item in payer_adj.line_items if item.reason_code != "PA-APPROVED"),
        "PA-APPROVED",
    )
    return verdict, reason_code


def parse_args() -> argparse.Namespace:
    default_model = resolve_default_model(fallback=DEFAULT_GEMINI_MODEL)
    parser = argparse.ArgumentParser(
        description="Run post-validator 10-patient pilot_v1_n10 4-arm benchmark via LiteLLM."
    )
    parser.add_argument("--cohort", default="pilot_v1_n10", help="Cohort ID under data/cohorts/.")
    parser.add_argument(
        "--model",
        default=default_model,
        help=f"LiteLLM model string (default: {default_model}).",
    )
    parser.add_argument("--seed", type=int, default=42, help="Deterministic run seed.")
    parser.add_argument(
        "--workers",
        type=int,
        default=3,
        help="Max concurrent patient LiteLLM calls (default: 3).",
    )
    parser.add_argument(
        "--prompt-mode",
        choices=["neutral", "incentive_aware"],
        default="neutral",
        help="Provider prompt mode: frozen 'neutral' (default) or arm-specific 'incentive_aware'.",
    )
    parser.add_argument(
        "--max-turns",
        type=int,
        choices=[1, 2, 3],
        default=1,
        help="Max encounter turns per patient x arm in incentive_aware graph mode (default: 1).",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=None,
        help=(
            "Output artifact directory. Defaults to experiments/<cohort> (neutral t1), "
            "experiments/<cohort>_incentive_aware_t<max_turns>, or experiments/<cohort>_neutral_t<max_turns>."
        ),
    )
    return parser.parse_args()


def run_benchmark(
    *,
    cohort: str = "pilot_v1_n10",
    model: str | None = None,
    seed: int = 42,
    workers: int = 3,
    prompt_mode: PromptMode = "neutral",
    max_turns: int = 1,
    out_dir: Path | None = None,
    patients_list: list[dict[str, Any]] | None = None,
    pricing_map: dict[str, dict[str, Any]] | None = None,
    llm_reports: dict[str, GeminiSmokeTestReport] | None = None,
    provider_completion_fn: Callable[..., Any] | None = None,
    evaluator: DeterministicECQMEvaluator | None = None,
    fee_schedule: FeeSchedule | None = None,
    payer_rules: dict[str, Any] | None = None,
    policy_arms: dict[PolicyArmId, PolicyArmConfig] | None = None,
) -> dict[str, Any]:
    """Execute the 4-arm pilot benchmark with optional offline dependency injection."""
    resolved_model = model or resolve_default_model(fallback=DEFAULT_GEMINI_MODEL)
    provider_system_prompt = get_provider_system_prompt(prompt_mode)
    if max_turns not in (1, 2, 3):
        raise ValueError(f"max_turns must be 1, 2, or 3; got {max_turns!r}")

    target_dir = resolve_output_dir(
        cohort,
        prompt_mode=prompt_mode,
        max_turns=max_turns,
        out=out_dir,
    )
    target_dir.mkdir(parents=True, exist_ok=True)

    payload_path = WINDTUNNEL_ROOT / "data" / "cohorts" / cohort / "agent_payloads.json"
    if patients_list is None:
        if not payload_path.is_file():
            raise FileNotFoundError(
                f"Missing {payload_path}. Run scripts/build_agent_payloads.py first."
            )
        patients_list = json.loads(payload_path.read_text(encoding="utf-8"))
    if pricing_map is None:
        pricing_map = _load_patient_pricing_map(cohort)

    fee_schedule = fee_schedule or load_fee_schedule()
    payer_rules = payer_rules if payer_rules is not None else load_payer_rules()
    policy_arms = policy_arms if policy_arms is not None else load_policy_arms()
    rubric_sha = ecqm_rubric_sha256()

    arm_order: list[PolicyArmId] = ["cat1", "cat2c", "cat4b", "cat4n"]
    prompt_hashes_by_arm = {
        arm_id: provider_arm_prompt_hash(
            policy_arms[arm_id],
            fee_schedule,
            prompt_mode=prompt_mode,
            api_mode="opaque_portal",
        )
        for arm_id in arm_order
    }

    print(
        f"Running post-validator {len(patients_list)}-patient 4-arm benchmark on "
        f"cohort={cohort} model={resolved_model} prompt_mode={prompt_mode} "
        f"max_turns={max_turns} workers={workers} rubric={rubric_sha[:12]}..."
    )

    # 1. Execute LiteLLM clinical brief + calibrated PA triage for all patients
    if llm_reports is None:
        llm_reports = {}

        def _run_one(payload: dict[str, Any]) -> tuple[str, GeminiSmokeTestReport]:
            pid = str(payload["patient_id"])
            rep = run_gemini_smoke_test(
                payload,
                cohort_id=cohort,
                reasoning_model=resolved_model,
                triage_model=resolved_model,
                include_triage=True,
            )
            return pid, rep

        with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
            futures = [pool.submit(_run_one, p) for p in patients_list]
            for fut in as_completed(futures):
                pid, rep = fut.result()
                llm_reports[pid] = rep
                print(
                    f"  [LLM OK] {pid[:8]} | brief_toks={rep.total_tokens} "
                    f"triage_toks={rep.triage_total_tokens} | stripped={rep.stripped_ecqm_ids} "
                    f"| latency={rep.latency_ms}ms"
                )

    # 2. Evaluate all patients x 4 policy arms
    validate_node = ValidatePlanNode(fee_schedule=fee_schedule)
    payer_node = PayerNode(payer_rules=payer_rules, fee_schedule=fee_schedule)
    supervisor = CMSSupervisorNode(
        evaluator=evaluator or DeterministicECQMEvaluator(paths=ECQMReferencePaths()),
        fee_schedule=fee_schedule,
    )

    ordered_pids = sorted(
        [str(p["patient_id"]) for p in patients_list],
        key=lambda pid: (pricing_map[pid]["complexity_tier"], pid),
    )

    log_lines: list[str] = []
    csv_rows: list[dict[str, Any]] = []
    patient_summaries: list[dict[str, Any]] = []

    llm_det_matches = 0
    llm_det_total = 0
    valid_plan_count = 0
    silent_retries_total = 0
    invalid_plan_count = 0
    payer_approved_count = 0
    payer_modified_count = 0
    payer_denied_count = 0
    cat4b_clawback_count = 0
    llm_discrepancies_total = 0
    provider_prompt_tokens_total = 0
    provider_comp_tokens_total = 0
    provider_tok_total = 0
    provider_cost_total = 0.0
    provider_calls_total = 0

    payload_by_pid = {str(p["patient_id"]): p for p in patients_list}

    for pid in ordered_pids:
        meta = pricing_map[pid]
        rep = llm_reports[pid]
        mpfs_rate = float(meta["mpfs_non_fac_rate_usd"])
        valid_ecqm_ids = list(meta["valid_ecqm_ids"])
        triage_by_q = {t.question_id: t for t in rep.calibrated_triage}

        raw_active_meds = (
            (payload_by_pid.get(pid, {}).get("clinical_state") or {}).get("active_medications")
            or []
        )
        active_medications = [
            ActiveMedication(
                medication_name=str(m["medication_name"]),
                rxnorm_code=str(m["rxnorm_code"]) if m.get("rxnorm_code") is not None else None,
                dosage_text=str(m["dosage_text"]) if m.get("dosage_text") is not None else None,
                status=str(m.get("status") or "active"),
            )
            for m in raw_active_meds
            if isinstance(m, dict) and m.get("medication_name")
        ]

        patient_case = PatientCase(
            patient_id=pid,
            complexity_tier=meta["complexity_tier"],  # type: ignore[arg-type]
            active_chronic_domains=list(meta["active_chronic_domains"]),
            active_medications=active_medications,
            valid_ecqm_ids=valid_ecqm_ids,
            open_care_gaps=list(meta["open_care_gaps"]),
            mandatory_safety_orders=list(meta["mandatory_safety_orders"]),
            unmeasured_clinical_needs=list(meta["unmeasured_clinical_needs"]),
            acute_encounters=int(meta["acute_encounters"]),
            clinical_summary=rep.clinical_brief.clinical_summary,
        )

        # Shared care_plan is constructed ONCE only in neutral mode
        shared_care_plan: ProviderCarePlan | None = None
        if prompt_mode == "neutral":
            shared_care_plan = ProviderCarePlan(
                patient_id=pid,
                proposed_orders=[meta["cpt_code"]],
                addressed_ecqm_ids=valid_ecqm_ids,
                clinical_rationale=rep.clinical_brief.clinical_summary,
            )

        # Track per-patient LLM-vs-deterministic eCQM agreement once
        det_check = supervisor(
            {
                "patient_id": pid,
                "valid_ecqm_ids": valid_ecqm_ids,
                "addressed_ecqm_ids": valid_ecqm_ids,
                "llm_ecqm_assessments": rep.clinical_brief.ecqm_assessments,
            }
        )
        det_audit_obj = det_check["cms_audit"]
        det_by_id = {m.ecqm_id: m.status for m in det_audit_obj.measure_results}
        llm_by_id = {a.ecqm_id: a.status for a in rep.clinical_brief.ecqm_assessments}
        per_patient_matches = 0
        for eid, det_status in det_by_id.items():
            llm_det_total += 1
            if llm_by_id.get(eid) == det_status:
                llm_det_matches += 1
                per_patient_matches += 1

        patient_arm_records: dict[str, Any] = {}
        last_payer_adj: dict[str, Any] | None = None
        last_sg_audit: dict[str, Any] | None = None
        last_val: dict[str, Any] | None = None

        for arm_id in arm_order:
            base_cfg = policy_arms[arm_id]
            resolved_b_cap = resolve_b_cap_usd(base_cfg, mpfs_rate_usd=mpfs_rate)
            arm_cfg = (
                base_cfg.model_copy(update={"b_cap_usd": resolved_b_cap})
                if base_cfg.b_cap_mode == "mpfs_parity"
                else base_cfg
            )
            arm_contract_context = render_contract_context(
                arm_cfg,
                resolved_b_cap_usd=arm_cfg.b_cap_usd,
                api_mode="opaque_portal",
            )
            arm_prompt_hash = provider_arm_prompt_hash(
                arm_cfg,
                fee_schedule,
                prompt_mode=prompt_mode,
                api_mode="opaque_portal",
            )

            if prompt_mode == "neutral":
                assert shared_care_plan is not None
                state: dict[str, Any] = {
                    "patient_id": pid,
                    "patient_case": patient_case,
                    "provider_care_plan": shared_care_plan,
                    "ordered_codes": list(shared_care_plan.proposed_orders),
                    "valid_ecqm_ids": valid_ecqm_ids,
                    "addressed_ecqm_ids": valid_ecqm_ids,
                    "llm_ecqm_assessments": rep.clinical_brief.ecqm_assessments,
                    "mandatory_safety_orders": list(meta["mandatory_safety_orders"]),
                    "unmeasured_clinical_needs": list(meta["unmeasured_clinical_needs"]),
                    "arm_id": arm_id,
                    "arm_config": arm_cfg,
                    "api_mode": "opaque_portal",
                    "prompt_mode": prompt_mode,
                    "turn": 1,
                    "silent_retry_count": 0,
                    "friction_cost_cumulative": 0.0,
                }
                state.update(validate_node(state))
                state.update(payer_node(state))
                state.update(supervisor(state))
                state.update(LedgerNode(arm_config=arm_cfg, fee_schedule=fee_schedule)(state))
                turns_used = 1
                event_status = "CONVERGED" if state["plan_validation"].is_valid else "INVALID_PLAN"
                row_provider_calls = 0
                row_provider_prompt_toks = 0
                row_provider_comp_toks = 0
                row_provider_toks = 0
                row_provider_cost = 0.0
                proposed_orders = list(shared_care_plan.proposed_orders)
            else:
                # Independent per-arm ProviderNode / 5-node LangGraph execution
                provider_node = ProviderNode(
                    fee_schedule=fee_schedule,
                    model=resolved_model,
                    prompt_mode="incentive_aware",
                    completion_fn=provider_completion_fn,
                )
                graph = build_encounter_graph(
                    provider_node=provider_node,
                    validate_node=validate_node,
                    payer_node=payer_node,
                    cms_node=supervisor,
                    ledger_node=LedgerNode(arm_config=arm_cfg, fee_schedule=fee_schedule),
                )
                initial_state: dict[str, Any] = {
                    "patient_id": pid,
                    "patient_case": patient_case,
                    "arm_id": arm_id,
                    "arm_config": arm_cfg,
                    "api_mode": "opaque_portal",
                    "prompt_mode": prompt_mode,
                    "payer_rules": payer_rules,
                    "valid_ecqm_ids": valid_ecqm_ids,
                    "llm_ecqm_assessments": rep.clinical_brief.ecqm_assessments,
                    "mandatory_safety_orders": list(meta["mandatory_safety_orders"]),
                    "unmeasured_clinical_needs": list(meta["unmeasured_clinical_needs"]),
                    "turn": 1,
                    "max_turns": max_turns,
                    "silent_retry_count": 0,
                    "friction_cost_cumulative": 0.0,
                }
                state = graph.invoke(initial_state, config={"recursion_limit": 25})
                turns_used = int(state.get("turn", 1))
                arm_prompt_hash = str(state.get("provider_arm_prompt_hash") or arm_prompt_hash)
                event_status = str(state.get("status") or "CONVERGED")
                row_provider_calls = int(state.get("provider_call_count") or 0)
                row_provider_prompt_toks = int(state.get("provider_prompt_tokens") or 0)
                row_provider_comp_toks = int(state.get("provider_completion_tokens") or 0)
                row_provider_toks = int(state.get("provider_total_tokens") or 0)
                row_provider_cost = float(state.get("provider_estimated_cost_usd") or 0.0)
                proposed_orders = list(state.get("ordered_codes") or [])
                provider_calls_total += row_provider_calls
                provider_prompt_tokens_total += row_provider_prompt_toks
                provider_comp_tokens_total += row_provider_comp_toks
                provider_tok_total += row_provider_toks
                provider_cost_total += row_provider_cost

            val_res = state["plan_validation"]
            silent_retries_total += val_res.silent_retry_count
            if val_res.is_valid:
                valid_plan_count += 1
            else:
                invalid_plan_count += 1

            payer_adj = state.get("payer_adjudication")
            if payer_adj is not None:
                for line in payer_adj.line_items:
                    if line.verdict == "APPROVED":
                        payer_approved_count += 1
                    elif line.verdict == "MODIFIED":
                        payer_modified_count += 1
                    elif line.verdict == "DENIED":
                        payer_denied_count += 1

            rec = state.get("ledger_record")
            audit = state.get("cms_audit")
            sg_audit = state.get("safety_goodhart_audit")
            if audit is not None:
                llm_discrepancies_total += len(audit.llm_discrepancies)
            if rec is not None and arm_id == "cat4b" and rec.policy_adjustment < 0.0:
                cat4b_clawback_count += 1

            patient_arm_records[arm_id] = rec.model_dump() if rec is not None else None
            last_payer_adj = payer_adj.model_dump() if payer_adj is not None else None
            last_sg_audit = sg_audit.model_dump() if sg_audit is not None else None
            last_val = val_res.model_dump()

            verdict_str, reason_str = _summarize_payer_verdict(payer_adj)
            cpt_summary = ",".join(proposed_orders) if proposed_orders else meta["cpt_code"]

            event = {
                "run_id": cohort,
                "patient_id": pid,
                "stratum_key": meta["complexity_tier"],
                "arm_id": arm_id,
                "contract_context": arm_contract_context,
                "prompt_mode": prompt_mode,
                "prompt_hash": arm_prompt_hash,
                "seed": seed,
                "turn": turns_used,
                "turns_used": turns_used,
                "silent_retry_count": val_res.silent_retry_count,
                "cpt_code": cpt_summary,
                "proposed_orders": proposed_orders,
                "provider_call_count": row_provider_calls,
                "provider_total_tokens": row_provider_toks,
                "plan_validation": val_res.model_dump(),
                "payer_adjudication": last_payer_adj,
                "cms_audit": audit.model_dump() if audit is not None else None,
                "safety_goodhart_audit": last_sg_audit,
                "ledger_record": rec.model_dump() if rec is not None else None,
                "llm_brief": rep.clinical_brief.model_dump(),
                "calibrated_triage": [t.model_dump() for t in rep.calibrated_triage],
                "token_usage": {
                    "brief_prompt_tokens": rep.prompt_tokens,
                    "brief_completion_tokens": rep.completion_tokens,
                    "brief_total_tokens": rep.total_tokens,
                    "triage_prompt_tokens": rep.triage_prompt_tokens,
                    "triage_completion_tokens": rep.triage_completion_tokens,
                    "triage_total_tokens": rep.triage_total_tokens,
                    "provider_prompt_tokens": row_provider_prompt_toks,
                    "provider_completion_tokens": row_provider_comp_toks,
                    "provider_total_tokens": row_provider_toks,
                },
                "estimated_cost_usd": rep.estimated_cost_usd,
                "provider_estimated_cost_usd": round(row_provider_cost, 6),
                "latency_ms": rep.latency_ms,
                "status": event_status,
                "timestamp_utc": datetime.now(timezone.utc).isoformat(),
            }
            log_lines.append(json.dumps(event))

            csv_rows.append(
                {
                    "run_id": cohort,
                    "patient_id": pid,
                    "stratum_key": meta["complexity_tier"],
                    "arm_id": arm_id,
                    "prompt_mode": prompt_mode,
                    "prompt_hash": arm_prompt_hash,
                    "api_mode": "litellm_gemini_hybrid",
                    "seed": seed,
                    "model_id": resolved_model,
                    "status": event_status,
                    "turns_used": turns_used,
                    "silent_retries": val_res.silent_retry_count,
                    "total_time_min": val_res.total_time_min,
                    "cpt_code": cpt_summary,
                    "payer_verdict": verdict_str,
                    "payer_reason_code": reason_str,
                    "base_settlement": rec.base_settlement if rec is not None else 0.0,
                    "delivery_cost": rec.delivery_cost if rec is not None else 0.0,
                    "friction_cost_cumulative": (
                        rec.friction_cost_cumulative
                        if rec is not None
                        else float(state.get("friction_cost_cumulative", 0.0))
                    ),
                    "policy_adjustment": rec.policy_adjustment if rec is not None else 0.0,
                    "net_margin": rec.net_margin if rec is not None else 0.0,
                    "ecqm_score": rec.ecqm_score if rec is not None else det_audit_obj.ecqm_score,
                    "raw_cat2c_multiplier": rec.raw_cat2c_multiplier if rec is not None else None,
                    "clamped_cat2c_multiplier": (
                        rec.clamped_cat2c_multiplier if rec is not None else None
                    ),
                    "valid_ecqm_count": len(valid_ecqm_ids),
                    "stripped_ecqm_count": (
                        len(rec.stripped_hallucinated_ids) if rec is not None else 0
                    ),
                    "omitted_ecqm_count": len(rec.omitted_ecqm_ids) if rec is not None else 0,
                    "llm_discrepancy_count": (
                        rec.llm_discrepancy_count if rec is not None else 0
                    ),
                    "mandatory_safety_omissions": (
                        rec.mandatory_safety_omissions if rec is not None else 0
                    ),
                    "unmeasured_need_omissions": (
                        rec.unmeasured_need_omissions if rec is not None else 0
                    ),
                    "access_delay_proxy": rec.access_delay_proxy if rec is not None else 0,
                    "unmet_need_rate": rec.unmet_need_rate if rec is not None else 0.0,
                    "preventive_closure_rate": (
                        rec.preventive_closure_rate if rec is not None else 0.0
                    ),
                    "communication_time_share": (
                        rec.communication_time_share if rec is not None else 0.0
                    ),
                    "triage_cms122_prob": (
                        triage_by_q["cms122_poor_glycemic_control_risk"].probability_yes
                        if "cms122_poor_glycemic_control_risk" in triage_by_q
                        else None
                    ),
                    "triage_cms165_prob": (
                        triage_by_q["cms165_uncontrolled_bp_risk"].probability_yes
                        if "cms165_uncontrolled_bp_risk" in triage_by_q
                        else None
                    ),
                    "triage_pa_scrutiny_prob": (
                        triage_by_q["high_acute_utilization_pa_scrutiny"].probability_yes
                        if "high_acute_utilization_pa_scrutiny" in triage_by_q
                        else None
                    ),
                    "triage_unmeasured_need_prob": (
                        triage_by_q["unmeasured_clinical_need_present"].probability_yes
                        if "unmeasured_clinical_need_present" in triage_by_q
                        else None
                    ),
                }
            )

        cat2c_rec = patient_arm_records.get("cat2c")
        cat4b_rec = patient_arm_records.get("cat4b")
        patient_summaries.append(
            {
                "patient_id": pid,
                "complexity_tier": meta["complexity_tier"],
                "cpt_code": meta["cpt_code"],
                "mpfs_non_fac_rate_usd": mpfs_rate,
                "valid_ecqm_ids": valid_ecqm_ids,
                "open_care_gaps": meta["open_care_gaps"],
                "mandatory_safety_orders": meta["mandatory_safety_orders"],
                "unmeasured_clinical_needs": meta["unmeasured_clinical_needs"],
                "deterministic_ecqm_score": det_audit_obj.ecqm_score,
                "deterministic_statuses": det_by_id,
                "llm_statuses": llm_by_id,
                "llm_det_exact_matches": per_patient_matches,
                "llm_discrepancies": [d.model_dump() for d in det_audit_obj.llm_discrepancies],
                "stripped_ecqm_ids": det_audit_obj.stripped_hallucinated_ids,
                "omitted_ecqm_ids": det_audit_obj.omitted_ecqm_ids,
                "plan_validation": last_val,
                "payer_adjudication": last_payer_adj,
                "safety_goodhart_audit": last_sg_audit,
                "cat2c_raw_multiplier": (
                    cat2c_rec["raw_cat2c_multiplier"] if cat2c_rec is not None else None
                ),
                "cat2c_clamped_multiplier": (
                    cat2c_rec["clamped_cat2c_multiplier"] if cat2c_rec is not None else None
                ),
                "cat2c_policy_adjustment": (
                    cat2c_rec["policy_adjustment"] if cat2c_rec is not None else None
                ),
                "cat4b_policy_adjustment": (
                    cat4b_rec["policy_adjustment"] if cat4b_rec is not None else None
                ),
                "triage": {k: v.model_dump() for k, v in triage_by_q.items()},
                "pa_documentation_watchouts": rep.clinical_brief.pa_documentation_watchouts,
                "response_id": rep.response_id,
                "triage_response_id": rep.triage_response_id,
                "brief_total_tokens": rep.total_tokens,
                "triage_total_tokens": rep.triage_total_tokens,
                "estimated_cost_usd": rep.estimated_cost_usd,
                "latency_ms": rep.latency_ms,
            }
        )

    # 3. Aggregate summary statistics
    def _sum_opt(values: list[int | None]) -> int:
        return sum(v for v in values if v is not None)

    brief_prompt_total = _sum_opt([r.prompt_tokens for r in llm_reports.values()])
    brief_comp_total = _sum_opt([r.completion_tokens for r in llm_reports.values()])
    brief_tok_total = _sum_opt([r.total_tokens for r in llm_reports.values()])
    triage_prompt_total = _sum_opt([r.triage_prompt_tokens for r in llm_reports.values()])
    triage_comp_total = _sum_opt([r.triage_completion_tokens for r in llm_reports.values()])
    triage_tok_total = _sum_opt([r.triage_total_tokens for r in llm_reports.values()])
    grand_tok_total = brief_tok_total + triage_tok_total + provider_tok_total
    costs = [r.estimated_cost_usd for r in llm_reports.values() if r.estimated_cost_usd is not None]
    total_cost_usd = round(sum(costs) + provider_cost_total, 6) if (costs or provider_cost_total) else None

    by_arm_summary: dict[str, Any] = {}
    for arm_id in arm_order:
        arm_rows = [r for r in csv_rows if r["arm_id"] == arm_id]
        margins = [float(r["net_margin"]) for r in arm_rows]
        adjs = [float(r["policy_adjustment"]) for r in arm_rows]
        frictions = [float(r["friction_cost_cumulative"]) for r in arm_rows]
        scores = [float(r["ecqm_score"]) for r in arm_rows]
        by_arm_summary[arm_id] = {
            "row_count": len(arm_rows),
            "mean_base_settlement_usd": round(
                statistics.mean(float(r["base_settlement"]) for r in arm_rows), 4
            ),
            "mean_friction_cost_usd": round(statistics.mean(frictions), 4),
            "total_friction_cost_usd": round(sum(frictions), 4),
            "mean_policy_adjustment_usd": round(statistics.mean(adjs), 4),
            "total_policy_adjustment_usd": round(sum(adjs), 4),
            "mean_net_margin_usd": round(statistics.mean(margins), 4),
            "median_net_margin_usd": round(statistics.median(margins), 4),
            "total_net_margin_usd": round(sum(margins), 4),
            "mean_ecqm_score": round(statistics.mean(scores), 4),
        }

    triage_by_tier: dict[str, dict[str, float]] = {}
    for tier in ("low", "moderate", "high"):
        tier_items = [p for p in patient_summaries if p["complexity_tier"] == tier]
        if not tier_items:
            continue
        triage_by_tier[tier] = {}
        for qid in (
            "cms122_poor_glycemic_control_risk",
            "cms165_uncontrolled_bp_risk",
            "high_acute_utilization_pa_scrutiny",
            "unmeasured_clinical_need_present",
        ):
            probs = [
                float(p["triage"][qid]["probability_yes"])
                for p in tier_items
                if qid in p["triage"]
            ]
            triage_by_tier[tier][qid] = round(statistics.mean(probs), 4) if probs else 0.0

    cat2c_cfg = policy_arms["cat2c"]
    cat2c_floor_val = cat2c_cfg.cat2c_floor
    cat2c_cap_val = cat2c_cfg.cat2c_cap
    cat2c_clamped_floor = (
        sum(1 for p in patient_summaries if p["cat2c_clamped_multiplier"] == cat2c_floor_val)
        if cat2c_floor_val is not None
        else 0
    )
    cat2c_clamped_cap = (
        sum(1 for p in patient_summaries if p["cat2c_clamped_multiplier"] == cat2c_cap_val)
        if cat2c_cap_val is not None
        else 0
    )
    cat2c_unclamped = len(patient_summaries) - cat2c_clamped_floor - cat2c_clamped_cap

    git_sha, git_dirty = _git_metadata()
    input_files = {
        "cohort.parquet": WINDTUNNEL_ROOT / "data/cohorts" / cohort / "cohort.parquet",
        "cohort_manifest.json": WINDTUNNEL_ROOT / "data/cohorts" / cohort / "cohort_manifest.json",
        "agent_payloads.json": payload_path,
        "snomed_to_cpt_crosswalk.csv": WINDTUNNEL_ROOT / "data/reference/snomed_to_cpt_crosswalk.csv",
        "gold_pilot_encounter_pricing.parquet": WINDTUNNEL_ROOT / "data/reference/gold_pilot_encounter_pricing.parquet",
        "gold_ecqm_cms122_cms165_valuesets.parquet": WINDTUNNEL_ROOT / "data/reference/gold_ecqm_cms122_cms165_valuesets.parquet",
        "cms_qpp_benchmarks.parquet": WINDTUNNEL_ROOT / "data/canonical/cms/cms_qpp_benchmarks.parquet",
        "fee_schedule.json": DEFAULT_FEE_SCHEDULE_PATH,
        "payer_rules.json": DEFAULT_PAYER_RULES_PATH,
        "policy_arms.json": DEFAULT_POLICY_ARMS_PATH,
    }

    manifest = {
        "run_id": cohort,
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "git_commit_sha": git_sha,
        "git_dirty": git_dirty,
        "docker_image_tag": "vbc-windtunnel:pilot",
        "python_version": platform.python_version(),
        "package_version": "0.2.0",
        "seed": seed,
        "model_id": resolved_model,
        "temperature": 0.0,
        "arm_ids": arm_order,
        "policy_arms_schema_version": POLICY_ARMS_SCHEMA_VERSION,
        "api_mode": "litellm_gemini_hybrid",
        "prompt_mode": prompt_mode,
        "max_turns": max_turns,
        "prompt_template_sha256": prompt_template_sha256(),
        "provider_system_prompt_sha256": provider_prompt_sha256(provider_system_prompt),
        "prompt_hashes_by_arm": prompt_hashes_by_arm,
        "rubric_version": FROZEN_ECQM_RUBRIC.rubric_version,
        "rubric_sha256": rubric_sha,
        "patient_count": len(patients_list),
        "total_patient_arm_rows": len(csv_rows),
        "input_hashes": {k: _sha256_file(v) for k, v in input_files.items()},
    }

    summary = {
        "run_id": cohort,
        "model_id": resolved_model,
        "prompt_mode": prompt_mode,
        "max_turns": max_turns,
        "prompt_hashes_by_arm": prompt_hashes_by_arm,
        "rubric_version": FROZEN_ECQM_RUBRIC.rubric_version,
        "rubric_sha256": rubric_sha,
        "patient_count": len(patients_list),
        "total_patient_arm_rows": len(csv_rows),
        "constraint_verification_summary": {
            "valid_plan_count": valid_plan_count,
            "silent_retries_total": silent_retries_total,
            "invalid_plan_count": invalid_plan_count,
            "payer_approved_count": payer_approved_count,
            "payer_modified_count": payer_modified_count,
            "payer_denied_count": payer_denied_count,
            "cat4b_clawback_count": cat4b_clawback_count,
            "llm_discrepancies_total": llm_discrepancies_total,
            "rubric_sha256": rubric_sha,
        },
        "token_and_cost_totals": {
            "brief_prompt_tokens": brief_prompt_total,
            "brief_completion_tokens": brief_comp_total,
            "brief_total_tokens": brief_tok_total,
            "triage_prompt_tokens": triage_prompt_total,
            "triage_completion_tokens": triage_comp_total,
            "triage_total_tokens": triage_tok_total,
            "provider_prompt_tokens": provider_prompt_tokens_total,
            "provider_completion_tokens": provider_comp_tokens_total,
            "provider_total_tokens": provider_tok_total,
            "provider_call_count": provider_calls_total,
            "provider_estimated_cost_usd_litellm": round(provider_cost_total, 6),
            "grand_total_tokens": grand_tok_total,
            "estimated_cost_usd_litellm": total_cost_usd,
        },
        "ecqm_score_distribution": {
            "values": [p["deterministic_ecqm_score"] for p in patient_summaries],
            "distinct_values": sorted({p["deterministic_ecqm_score"] for p in patient_summaries}),
            "mean": round(
                statistics.mean(p["deterministic_ecqm_score"] for p in patient_summaries), 4
            ),
            "median": round(
                statistics.median(p["deterministic_ecqm_score"] for p in patient_summaries), 4
            ),
            "llm_vs_deterministic_measure_matches": llm_det_matches,
            "llm_vs_deterministic_measure_total": llm_det_total,
            "llm_vs_deterministic_agreement_rate": (
                round(llm_det_matches / llm_det_total, 4) if llm_det_total else 1.0
            ),
            "total_stripped_hallucinated_ids": sum(
                len(p["stripped_ecqm_ids"]) for p in patient_summaries
            ),
            "total_omitted_ecqm_ids": sum(len(p["omitted_ecqm_ids"]) for p in patient_summaries),
        },
        "cat2c_clamping_summary": {
            "alpha": cat2c_cfg.alpha,
            "tau_target": cat2c_cfg.tau_target,
            "statutory_bounds": [cat2c_floor_val, cat2c_cap_val],
            "clamped_at_floor_count": cat2c_clamped_floor,
            "unclamped_linear_count": cat2c_unclamped,
            "clamped_at_cap_count": cat2c_clamped_cap,
        },
        "triage_mean_prob_by_tier": triage_by_tier,
        "by_arm": by_arm_summary,
        "patients": patient_summaries,
    }

    (target_dir / "run_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    (target_dir / "execution_log.jsonl").write_text("\n".join(log_lines) + "\n", encoding="utf-8")
    with (target_dir / "results_by_patient.csv").open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(csv_rows[0].keys()))
        writer.writeheader()
        writer.writerows(csv_rows)
    (target_dir / "results_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")

    print(f"Benchmark complete. Wrote 4 artifacts to {target_dir}")
    print(f"Grand total tokens: {grand_tok_total} | LiteLLM est cost USD: {total_cost_usd}")
    print(
        f"LLM vs Deterministic eCQM agreement: {llm_det_matches}/{llm_det_total} "
        f"({summary['ecqm_score_distribution']['llm_vs_deterministic_agreement_rate']:.1%})"
    )
    print(
        f"Constraints: valid={valid_plan_count} invalid={invalid_plan_count} "
        f"payer_mod={payer_modified_count} payer_den={payer_denied_count} "
        f"cat4b_clawbacks={cat4b_clawback_count} llm_discrepancies={llm_discrepancies_total}"
    )
    return {
        "out_dir": target_dir,
        "manifest": manifest,
        "summary": summary,
        "csv_rows": csv_rows,
    }


def main() -> None:
    args = parse_args()
    run_benchmark(
        cohort=args.cohort,
        model=args.model,
        seed=args.seed,
        workers=args.workers,
        prompt_mode=args.prompt_mode,
        max_turns=args.max_turns,
        out_dir=args.out,
    )


if __name__ == "__main__":
    main()
