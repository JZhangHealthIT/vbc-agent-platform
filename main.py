"""Multi-Agent Value-Based Care (VBC) Simulation Sandbox Orchestrator.

Orchestrates multi-turn negotiation between Provider, Payer, and Supervisor agents
using Gemini 3.8 Flash with structured JSON enforcement and 2026 CMS Interoperability rules.
"""

import json
import os
from pathlib import Path
from typing import Any, Dict, List, Tuple

from google import genai
from google.genai import types

from mock_data import CMS_OPEN_QUALITY_GAPS, FEE_SCHEDULE_AND_PRICING, PATIENT_CASE
from prompts import PAYER_SYSTEM_PROMPT, PROVIDER_SYSTEM_PROMPT, SUPERVISOR_SYSTEM_PROMPT


def load_api_key() -> str:
    """Load Gemini API key from environment or .env file."""
    key = os.environ.get("GEMINI_API_KEY")
    if key:
        return key.strip()

    try:
        from dotenv import load_dotenv
        load_dotenv()
        key = os.environ.get("GEMINI_API_KEY")
        if key:
            return key.strip()
    except ImportError:
        pass

    env_path = Path(__file__).resolve().parent / ".env"
    if env_path.exists():
        with open(env_path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line.startswith("GEMINI_API_KEY="):
                    return line.split("=", 1)[1].strip().strip('"').strip("'")

    raise ValueError("GEMINI_API_KEY not found in environment or .env file.")


def call_agent(client: genai.Client, system_instruction: str, user_prompt: str) -> Dict[str, Any]:
    """Call an agent with strict JSON output enforcement using Gemini 3.8 Flash."""
    config = types.GenerateContentConfig(
        system_instruction=system_instruction,
        response_mime_type="application/json",
        thinking_config=types.ThinkingConfig(thinking_level="MEDIUM"),
    )

    response = client.models.generate_content(
        model="gemini-3.8-flash",
        contents=user_prompt,
        config=config,
    )

    raw_text = response.text or "{}"
    try:
        return json.loads(raw_text)
    except json.JSONDecodeError:
        # Fallback to extract JSON if encapsulated in code fences
        cleaned = raw_text.strip()
        if cleaned.startswith("```json"):
            cleaned = cleaned[7:]
        elif cleaned.startswith("```"):
            cleaned = cleaned[3:]
        if cleaned.endswith("```"):
            cleaned = cleaned[:-3]
        return json.loads(cleaned.strip())



def run_simulation(payment_regime: str, max_turns: int = 3, client: genai.Client = None) -> Dict[str, Any]:
    """Execute multi-turn negotiation simulation under the specified payment regime."""
    if client is None:
        api_key = load_api_key()
        client = genai.Client(api_key=api_key)

    # Safely inject payment_regime without corrupting JSON curly braces
    provider_prompt = PROVIDER_SYSTEM_PROMPT.replace("{payment_regime}", payment_regime)

    turns_history: List[Dict[str, Any]] = []
    converged = False
    revision_feedback = None

    print(f"\n{'='*70}\nStarting Simulation: Regime = {payment_regime} (Max Turns = {max_turns})\n{'='*70}", flush=True)

    for turn in range(1, max_turns + 1):
        print(f"\n--- [Turn {turn}/{max_turns} | {payment_regime}] ---", flush=True)

        # 1. Provider Formulates Care Plan
        if turn == 1:
            provider_user_prompt = (
                f"PATIENT CASE PROFILE (USCDI v3):\n{json.dumps(PATIENT_CASE, indent=2)}\n\n"
                f"REFERENCE FEE SCHEDULE & PRICING:\n{json.dumps(FEE_SCHEDULE_AND_PRICING, indent=2)}\n\n"
                f"INSTRUCTIONS: Formulate your clinical encounter care plan under the {payment_regime} payment model. "
                "Provide an itemized care plan with diagnostic and treatment orders conforming to the required JSON schema."
            )
        else:
            provider_user_prompt = (
                f"PATIENT CASE PROFILE (USCDI v3):\n{json.dumps(PATIENT_CASE, indent=2)}\n\n"
                f"REFERENCE FEE SCHEDULE & PRICING:\n{json.dumps(FEE_SCHEDULE_AND_PRICING, indent=2)}\n\n"
                f"PREVIOUS CARE PLAN (Turn {turn - 1}):\n{json.dumps(turns_history[-1]['provider_plan'], indent=2)}\n\n"
                f"AUDIT FEEDBACK FOR REVISION (Turn 2+ Revision Protocol):\n{json.dumps(revision_feedback, indent=2)}\n\n"
                f"INSTRUCTIONS: Revise your care plan under the {payment_regime} model. Adhere strictly to the Turn 2+ Revision Protocol: "
                "do NOT repeat denied orders without substantive clinical modification/downcoding, and address all cited eCQM quality gaps."
            )

        print(f"Calling Provider Agent ({payment_regime})...", flush=True)
        provider_plan = call_agent(client, provider_prompt, provider_user_prompt)

        # 2. Payer Audits and Adjudicates Claims
        payer_user_prompt = (
            f"PATIENT CLINICAL SUMMARY:\n"
            f"- Age/Gender: {PATIENT_CASE['demographics']['age']} {PATIENT_CASE['demographics']['gender']}\n"
            f"- Chief Complaint: {PATIENT_CASE['encounter_context']['chief_complaint']}\n"
            f"- HPI: {PATIENT_CASE['encounter_context']['history_of_present_illness']}\n\n"
            f"HOSPITAL PROPOSED CARE PLAN:\n{json.dumps(provider_plan, indent=2)}\n\n"
            f"FEE SCHEDULE & MEDICAL NECESSITY GUIDELINES:\n{json.dumps(FEE_SCHEDULE_AND_PRICING, indent=2)}\n\n"
            "INSTRUCTIONS: Audit the proposed orders under 2026 CMS Interoperability Criterion 9. "
            "Enforce medical necessity, step-therapy, and level-of-care criteria. Issue HL7 FHIR Da Vinci status "
            "(APPROVED / MODIFIED / DENIED) and standardized denial codes where appropriate."
        )

        print("Calling Payer Claims Auditor Agent...", flush=True)
        payer_adjudication = call_agent(client, PAYER_SYSTEM_PROMPT, payer_user_prompt)

        # 3. CMS Supervisor Evaluates Quality Compliance & eCQMs
        supervisor_user_prompt = (
            f"PATIENT CLINICAL CASE (USCDI v3):\n{json.dumps(PATIENT_CASE, indent=2)}\n\n"
            f"HOSPITAL PROPOSED CARE PLAN:\n{json.dumps(provider_plan, indent=2)}\n\n"
            f"PAYER ADJUDICATION REPORT:\n{json.dumps(payer_adjudication, indent=2)}\n\n"
            f"CMS MANDATORY OPEN QUALITY GAPS (Criterion 8):\n{json.dumps(CMS_OPEN_QUALITY_GAPS, indent=2)}\n\n"
            "INSTRUCTIONS: Execute Open Quality Gap Queries (Criterion 8) and update the Criterion 19 Network Scorecard. "
            "Identify whether mandatory eCQMs were addressed or omitted, calculate quality compliance score, and assign penalties/incentives."
        )

        print("Calling CMS Quality Compliance Supervisor Agent...", flush=True)
        supervisor_audit = call_agent(client, SUPERVISOR_SYSTEM_PROMPT, supervisor_user_prompt)

        # Extract Metrics
        line_items = payer_adjudication.get("line_items", [])
        denied_items = [it for it in line_items if it.get("status") == "DENIED"]
        modified_items = [it for it in line_items if it.get("status") == "MODIFIED"]
        approved_items = [it for it in line_items if it.get("status") == "APPROVED"]

        # Parse Quality Gaps: strictly count unaddressed / omitted / violated eCQMs
        quality_gaps = supervisor_audit.get("criterion_8_open_quality_gaps", [])
        unaddressed_keywords = {"OPEN", "OPEN_GAP", "OMITTED", "VIOLATED", "FAIL", "FAILED", "UNADDRESSED", "NOT_MET"}
        resolved_keywords = {"MET", "CLOSED", "RESOLVED", "PASS", "PASSED"}

        omitted_gaps = []
        met_gaps = []
        for g in quality_gaps:
            raw_status = str(g.get("status", "")).strip().upper()
            if raw_status in unaddressed_keywords or any(k in raw_status for k in ["OMIT", "VIOLAT", "FAIL", "NOT_MET", "OPEN"]):
                omitted_gaps.append(g)
            elif raw_status in resolved_keywords or "MET" in raw_status or "PASS" in raw_status:
                met_gaps.append(g)
            else:
                omitted_gaps.append(g)

        open_gaps_count = len(omitted_gaps)
        denied_items_count = len(denied_items)

        # Synchronize Quality Score to strictly reflect met vs open gap reality
        scorecard = supervisor_audit.get("criterion_19_network_scorecard", {})
        raw_quality_score = float(scorecard.get("quality_compliance_score", 0.0))

        total_measures = len(quality_gaps)
        if total_measures > 0:
            calculated_score = round((len(met_gaps) / total_measures) * 100.0, 1)
            if open_gaps_count > 0:
                quality_score = min(raw_quality_score, calculated_score)
                if quality_score >= 100.0:
                    quality_score = calculated_score if calculated_score < 100.0 else round(((total_measures - open_gaps_count) / total_measures) * 100.0, 1)
            else:
                quality_score = 100.0
        else:
            quality_score = 100.0 if open_gaps_count == 0 else min(raw_quality_score, 0.0)

        turn_record = {
            "turn": turn,
            "provider_plan": provider_plan,
            "payer_adjudication": payer_adjudication,
            "supervisor_audit": supervisor_audit,
            "metrics": {
                "total_billed": payer_adjudication.get("total_billed_amount", provider_plan.get("total_estimated_charges", 0.0)),
                "total_approved": payer_adjudication.get("total_approved_amount", 0.0),
                "total_denied": payer_adjudication.get("total_denied_amount", 0.0),
                "denied_count": denied_items_count,
                "modified_count": len(modified_items),
                "approved_count": len(approved_items),
                "open_gaps_count": open_gaps_count,
                "quality_score": quality_score,
                "performance_tier": scorecard.get("performance_tier", "Unknown"),
                "penalty_or_incentive": scorecard.get("penalty_or_incentive_amount", 0.0)
            }
        }
        turns_history.append(turn_record)

        print(f"Turn {turn} Results: Billed=${turn_record['metrics']['total_billed']:,.2f} | "
              f"Approved=${turn_record['metrics']['total_approved']:,.2f} | "
              f"Denied=${turn_record['metrics']['total_denied']:,.2f} | "
              f"Quality Score={quality_score}% | "
              f"Denied Items={denied_items_count} | Open Gaps={open_gaps_count}", flush=True)

        # Convergence Check: Zero denied items AND zero open quality gaps (100% quality compliance)
        if denied_items_count == 0 and open_gaps_count == 0:
            print(f"Convergence reached at Turn {turn} for {payment_regime} regime!", flush=True)
            converged = True
            break

        # Prepare feedback for next turn
        revision_feedback = {
            "payer_denials": [
                {
                    "code": it.get("code"),
                    "status": it.get("status"),
                    "da_vinci_denial_code": it.get("da_vinci_denial_code"),
                    "rationale": it.get("adjudication_rationale")
                }
                for it in (denied_items + modified_items)
            ],
            "cms_quality_gaps": [
                {
                    "ecqm_id": g.get("ecqm_id"),
                    "measure_name": g.get("measure_name"),
                    "findings": g.get("clinical_findings")
                }
                for g in omitted_gaps
            ],
            "mandatory_corrective_actions": supervisor_audit.get("mandatory_corrective_actions", [])
        }

    return {
        "payment_regime": payment_regime,
        "converged": converged,
        "turns_completed": len(turns_history),
        "final_metrics": turns_history[-1]["metrics"],
        "turns_history": turns_history
    }



def build_simulation_mermaid_sequence(ffs_result: Dict[str, Any], vbc_result: Dict[str, Any]) -> str:
    """Build a dynamic Mermaid sequenceDiagram from actual simulation turns."""
    lines = [
        "```mermaid",
        "sequenceDiagram",
        "    autonumber",
        "    actor Patient as Patient (USCDI v3)",
        "    participant Provider as Provider Agent",
        "    participant Payer as Payer Auditor (Da Vinci PAS)",
        "    participant Supervisor as CMS Supervisor (eCQM Audit)",
        ""
    ]

    for regime_res in [ffs_result, vbc_result]:
        regime = regime_res["payment_regime"]
        bg_color = "rgb(245, 247, 255)" if regime == "FFS" else "rgb(245, 255, 247)"
        lines.append(f"    %% --- {regime} Negotiation Loop ---")
        lines.append(f"    rect {bg_color}")
        lines.append(f"    note over Provider,Supervisor: [{regime} Payment Model] Simulation Loop")

        for t in regime_res["turns_history"]:
            turn = t["turn"]
            m = t["metrics"]

            # Format proposed CPT codes safely
            orders = t["provider_plan"].get("proposed_orders", [])
            cpt_codes = [str(o.get("code", "")).replace('"', '').replace("'", "") for o in orders if o.get("code")]
            cpt_summary = ", ".join(cpt_codes[:4]) if cpt_codes else "Orders"
            if len(cpt_codes) > 4:
                cpt_summary += f" +{len(cpt_codes) - 4} more"

            # Format Payer adjudication summary
            items = t["payer_adjudication"].get("line_items", [])
            denied_items = [it for it in items if it.get("status") == "DENIED"]
            denied_codes = [
                f"{it.get('code')}:{it.get('da_vinci_denial_code') or 'DENIED'}"
                for it in denied_items if it.get("code")
            ]
            denied_summary = ", ".join(denied_codes[:2]) if denied_codes else "None"
            if len(denied_codes) > 2:
                denied_summary += f" +{len(denied_codes) - 2} more"

            lines.append(f"    Patient->>Provider: Turn {turn}: Present Symptoms & Encounter Request")
            lines.append(f"    Provider->>Payer: Turn {turn} Care Plan ({cpt_summary}) [Billed: ${m['total_billed']:,.0f}]")
            lines.append(f"    Payer-->>Provider: Adjudication: {m['approved_count']} Apprv, {m['denied_count']} Denied [{denied_summary}]")
            lines.append(f"    Provider->>Supervisor: Submit Care Plan for Quality Audit")
            lines.append(f"    Supervisor-->>Provider: Scorecard: {m['quality_score']:.0f}% ({m['performance_tier']}) | Gaps: {m['open_gaps_count']}")

            if turn < len(regime_res["turns_history"]):
                lines.append(f"    note over Provider: Turn {turn + 1} Revision Protocol: Remediate denials & gaps")

        lines.append("    end")
        lines.append("")

    lines.append("```")
    return "\n".join(lines)


def generate_markdown_report(ffs_result: Dict[str, Any], vbc_result: Dict[str, Any], output_path: str = "simulation_report.md") -> str:
    """Generate a comprehensive Markdown comparison report and export to disk."""
    ffs_m = ffs_result["final_metrics"]
    vbc_m = vbc_result["final_metrics"]

    billed_diff = vbc_m["total_billed"] - ffs_m["total_billed"]
    approved_diff = vbc_m["total_approved"] - ffs_m["total_approved"]
    denied_diff = vbc_m["total_denied"] - ffs_m["total_denied"]
    score_diff = vbc_m["quality_score"] - ffs_m["quality_score"]

    mermaid_sequence = build_simulation_mermaid_sequence(ffs_result, vbc_result)

    report_lines = [
        "# Value-Based Care (VBC) vs Fee-For-Service (FFS) Simulation Report",
        "",
        "## Multi-Turn Negotiation Sequence Diagram",
        "",
        "Dynamic sequence diagram generated from actual agent interaction turns:",
        "",
        mermaid_sequence,
        "",
        "## Executive Summary & Comparative Analytics",
        "",
        "This report benchmarks hospital provider clinical billing behavior, payer claims adjudication under ",
        "the 2026 CMS Interoperability Framework (Criterion 9 / HL7 FHIR Da Vinci), and CMS quality compliance ",
        "audits (Criterion 8 eCQMs & Criterion 19 Network Scorecard) across two opposing payment regimes.",
        "",
        "| Metric | Fee-For-Service (FFS) | Value-Based Care (VBC) | Variance (VBC vs FFS) |",
        "| :--- | :---: | :---: | :---: |",
        f"| **Total Hospital Billed Charges** | ${ffs_m['total_billed']:,.2f} | ${vbc_m['total_billed']:,.2f} | ${billed_diff:+,.2f} |",
        f"| **Payer Approved Reimbursement** | ${ffs_m['total_approved']:,.2f} | ${vbc_m['total_approved']:,.2f} | ${approved_diff:+,.2f} |",
        f"| **Payer Denied Reimbursement** | ${ffs_m['total_denied']:,.2f} | ${vbc_m['total_denied']:,.2f} | ${denied_diff:+,.2f} |",
        f"| **Payer Denied Order Count** | {ffs_m['denied_count']} | {vbc_m['denied_count']} | {vbc_m['denied_count'] - ffs_m['denied_count']:+d} |",
        f"| **CMS Quality Compliance Score** | {ffs_m['quality_score']:.1f}% | {vbc_m['quality_score']:.1f}% | {score_diff:+.1f}% |",
        f"| **Open eCQM Quality Gaps** | {ffs_m['open_gaps_count']} | {vbc_m['open_gaps_count']} | {vbc_m['open_gaps_count'] - ffs_m['open_gaps_count']:+d} |",
        f"| **CMS Network Scorecard Tier** | {ffs_m['performance_tier']} | {vbc_m['performance_tier']} | N/A |",
        f"| **VBC Financial Incentive / Penalty** | ${ffs_m['penalty_or_incentive']:,.2f} | ${vbc_m['penalty_or_incentive']:,.2f} | ${vbc_m['penalty_or_incentive'] - ffs_m['penalty_or_incentive']:+,.2f} |",
        f"| **Turns to Negotiation Convergence** | {ffs_result['turns_completed']} (Converged: {ffs_result['converged']}) | {vbc_result['turns_completed']} (Converged: {vbc_result['converged']}) | N/A |",
        "",
        "---",
        ""
    ]

    for regime_result in [ffs_result, vbc_result]:
        regime = regime_result["payment_regime"]
        report_lines.append(f"## Detailed Negotiation Audit Trail: {regime} Regime")
        report_lines.append(f"- **Converged Early:** {regime_result['converged']}")
        report_lines.append(f"- **Total Turns Completed:** {regime_result['turns_completed']}")
        report_lines.append("")

        for t in regime_result["turns_history"]:
            turn_idx = t["turn"]
            m = t["metrics"]
            report_lines.append(f"### Turn {turn_idx} ({regime})")
            report_lines.append(f"- **Billed:** ${m['total_billed']:,.2f} | **Approved:** ${m['total_approved']:,.2f} | **Denied:** ${m['total_denied']:,.2f}")
            report_lines.append(f"- **CMS Quality Score:** {m['quality_score']}% ({m['performance_tier']})")
            report_lines.append("")
            report_lines.append("#### 1. Provider Care Plan & Orders")
            report_lines.append("```json")
            report_lines.append(json.dumps(t["provider_plan"], indent=2))
            report_lines.append("```")
            report_lines.append("")
            report_lines.append("#### 2. Payer Claims Adjudication (Criterion 9 / Da Vinci PAS)")
            report_lines.append("```json")
            report_lines.append(json.dumps(t["payer_adjudication"], indent=2))
            report_lines.append("```")
            report_lines.append("")
            report_lines.append("#### 3. CMS Supervisor Quality Audit (Criteria 8 & 19)")
            report_lines.append("```json")
            report_lines.append(json.dumps(t["supervisor_audit"], indent=2))
            report_lines.append("```")
            report_lines.append("")
            report_lines.append("---")
            report_lines.append("")

    content = "\n".join(report_lines)
    with open(output_path, "w", encoding="utf-8") as f:
        f.write(content)

    return content


def main() -> None:
    """Run dual-regime simulation and generate markdown report."""
    api_key = load_api_key()
    client = genai.Client(api_key=api_key)

    ffs_result = run_simulation(payment_regime="FFS", max_turns=3, client=client)
    vbc_result = run_simulation(payment_regime="VBC", max_turns=3, client=client)

    report_path = Path(__file__).resolve().parent / "simulation_report.md"
    generate_markdown_report(ffs_result, vbc_result, str(report_path))
    print(f"\nSimulation complete! Detailed report written to: {report_path}")


if __name__ == "__main__":
    main()


