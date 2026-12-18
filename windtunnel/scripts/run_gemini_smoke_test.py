#!/usr/bin/env python3
"""Run a 1-patient LiteLLM-routed Gemini structured audit + triage smoke test.

Usage (inside Docker per AGENTS.md):
    docker compose -f windtunnel/docker-compose.yml run --rm windtunnel \
        python scripts/run_gemini_smoke_test.py --cohort pilot_v1_n10 --patient-index 0
"""

from __future__ import annotations

import argparse
from pathlib import Path

from vbc_windtunnel.agents.gemini_smoke_tester import (
    DEFAULT_GEMINI_MODEL,
    load_patient_payload,
    resolve_default_model,
    run_gemini_smoke_test,
)
from vbc_windtunnel.db import WINDTUNNEL_ROOT


def parse_args() -> argparse.Namespace:
    default_model = resolve_default_model(fallback=DEFAULT_GEMINI_MODEL)
    parser = argparse.ArgumentParser(
        description="Run a LiteLLM-routed Gemini smoke test on one Gold patient payload."
    )
    parser.add_argument("--cohort", default="pilot_v1_n10", help="Gold cohort ID under data/cohorts/.")
    parser.add_argument("--patient-id", default=None, help="Specific patient_id to evaluate.")
    parser.add_argument(
        "--patient-index",
        type=int,
        default=0,
        help="0-based index into agent_payloads.json when --patient-id is omitted.",
    )
    parser.add_argument(
        "--model",
        default=default_model,
        help=f"LiteLLM model string (default: {default_model} or LITELLM_MODEL env var).",
    )
    parser.add_argument(
        "--triage-model",
        default=None,
        help="Optional separate LiteLLM model string for the triage pass (defaults to --model).",
    )
    parser.add_argument(
        "--api-base",
        default=None,
        help="Optional LiteLLM api_base override (e.g. http://host.docker.internal:11434).",
    )
    parser.add_argument(
        "--skip-triage",
        action="store_true",
        help="Skip the structured clinical/PA triage pass.",
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=WINDTUNNEL_ROOT / "runs" / "gemini_smoke_test",
        help="Scratch output directory (default: windtunnel/runs/gemini_smoke_test).",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    payload = load_patient_payload(
        cohort_id=args.cohort,
        patient_id=args.patient_id,
        patient_index=args.patient_index,
    )
    report = run_gemini_smoke_test(
        payload,
        cohort_id=args.cohort,
        reasoning_model=args.model,
        triage_model=args.triage_model,
        include_triage=not args.skip_triage,
        api_base=args.api_base,
    )

    args.out_dir.mkdir(parents=True, exist_ok=True)
    out_path = args.out_dir / f"{report.patient_id}.json"
    out_path.write_text(report.model_dump_json(indent=2), encoding="utf-8")

    print(f"Patient ID:      {report.patient_id}")
    print(f"Reasoning Model: {report.reasoning_model} (response_id={report.response_id})")
    print(f"Prompt SHA-256:  {report.prompt_template_sha256[:16]}...")
    print(f"Allowed eCQMs:   {report.allowed_ecqm_ids}")
    print(f"Stripped eCQMs:  {report.stripped_ecqm_ids}")
    print(f"Omitted eCQMs:   {report.omitted_ecqm_ids}")
    if report.calibrated_triage:
        print(f"Clinical/PA Triage ({report.triage_model}):")
        for item in report.calibrated_triage:
            print(
                f"  - {item.question_id}: P(yes)={item.probability_yes:.3f} "
                f"(confidence={item.confidence:.3f})"
            )
    print(f"Saved report to: {out_path}")


if __name__ == "__main__":
    main()
