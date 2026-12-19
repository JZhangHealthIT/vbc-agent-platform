#!/usr/bin/env python3
"""
Phase 2b: Join the 10 sampled pilot patients in cohort.parquet back to the
Silver Parquet tables using DuckDB (con.execute().fetchall()) and serialize
each patient into a structured JSON payload for the Provider, Payer Auditor,
and CMS Supervisor agents.
"""

from __future__ import annotations

import json
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import duckdb

# --- Paths (adjust ROOT if running from a different directory) ---
ROOT = Path(__file__).resolve().parents[1]  # .../windtunnel
CANONICAL_DIR = ROOT / "data" / "canonical"
COHORT_DIR = ROOT / "data" / "cohorts" / "pilot_v1_n10"
COHORT_PARQUET = COHORT_DIR / "cohort.parquet"
PAYLOAD_DIR = COHORT_DIR / "payloads"

# Token-budget caps for LLM prompts
MAX_RECENT_ENCOUNTERS = 25
MAX_LATEST_OBSERVATIONS = 40


def json_default(obj: Any) -> Any:
    if isinstance(obj, (datetime, date)):
        return obj.isoformat()
    if isinstance(obj, Decimal):
        return float(obj)
    return str(obj)


def get_columns(con: duckdb.DuckDBPyConnection, table: str) -> list[str]:
    return [r[0] for r in con.execute(f"DESCRIBE {table}").fetchall()]


def pick_col(cols: list[str], candidates: list[str]) -> str | None:
    for c in candidates:
        if c in cols:
            return c
    return None


def fetch_dicts(
    con: duckdb.DuckDBPyConnection, sql: str, params: list[Any] | None = None
) -> list[dict[str, Any]]:
    cur = con.execute(sql, params or [])
    cols = [desc[0] for desc in cur.description]
    rows = cur.fetchall()
    return [dict(zip(cols, r)) for r in rows]


def register_silver_views(con: duckdb.DuckDBPyConnection) -> list[str]:
    registered = []
    for p in sorted(CANONICAL_DIR.glob("*.parquet")):
        view_name = f"silver_{p.stem}"
        con.execute(
            f"CREATE OR REPLACE VIEW {view_name} AS "
            f"SELECT * FROM read_parquet('{p.as_posix()}')"
        )
        registered.append(view_name)
    return registered


def build_payloads() -> None:
    PAYLOAD_DIR.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(":memory:")

    views = register_silver_views(con)
    print(f"Registered Silver views: {views}")

    # 1. Load the 10 sampled patients from Gold cohort.parquet
    cohort_rows = fetch_dicts(
        con, f"SELECT * FROM read_parquet('{COHORT_PARQUET.as_posix()}')"
    )
    print(f"Loaded {len(cohort_rows)} pilot patients from {COHORT_PARQUET}")

    # Auto-detect date/time columns so chronological sorting never hits BinderException
    enc_cols = get_columns(con, "silver_encounters")
    obs_cols = get_columns(con, "silver_observations")
    cond_cols = get_columns(con, "silver_conditions")

    enc_date_col = pick_col(
        enc_cols, ["period_start", "start_datetime", "start_date", "encounter_date", "start"]
    )
    obs_date_col = pick_col(
        obs_cols, ["effective_datetime", "effective_date", "observation_date", "issued", "date"]
    )
    cond_date_col = pick_col(
        cond_cols, ["onset_datetime", "recorded_date", "onset_date", "start_date"]
    )

    enc_order = f"ORDER BY {enc_date_col} DESC NULLS LAST" if enc_date_col else ""
    obs_order = f"ORDER BY {obs_date_col} DESC NULLS LAST" if obs_date_col else ""
    cond_order = f"ORDER BY {cond_date_col} DESC NULLS LAST" if cond_date_col else ""
    has_cond_chronic = "is_chronic_clinical" in cond_cols
    has_cond_active = "is_active" in cond_cols
    has_obs_sbp = "systolic_bp_mmhg" in obs_cols

    cond_priority_terms: list[str] = []
    if has_cond_chronic and has_cond_active:
        cond_priority_terms.append(
            "CASE WHEN COALESCE(is_chronic_clinical, FALSE) AND COALESCE(is_active, FALSE) THEN 0 "
            "WHEN COALESCE(is_chronic_clinical, FALSE) THEN 1 "
            "WHEN COALESCE(is_active, FALSE) THEN 2 ELSE 3 END ASC"
        )
    elif has_cond_chronic:
        cond_priority_terms.append("COALESCE(is_chronic_clinical, FALSE) DESC")
    elif has_cond_active:
        cond_priority_terms.append("COALESCE(is_active, FALSE) DESC")
    if cond_date_col:
        cond_priority_terms.append(f"{cond_date_col} DESC NULLS LAST")
    cond_priority_order = (
        f"ORDER BY {', '.join(cond_priority_terms)}" if cond_priority_terms else ""
    )

    all_payloads: list[dict[str, Any]] = []

    for cohort_meta in cohort_rows:
        pid = cohort_meta["patient_id"]
        reconciled_cohort_meta = dict(cohort_meta)

        # Reconcile cohort_summary.sbp_count / max_sbp against 85354-9 BP panel systolic_bp_mmhg
        if has_obs_sbp:
            bp_stats = fetch_dicts(
                con,
                """
                SELECT
                    COUNT(*) FILTER (
                        WHERE systolic_bp_mmhg IS NOT NULL
                           OR (TRIM(CAST(code AS VARCHAR)) = '8480-6' AND value_numeric IS NOT NULL)
                    ) AS sbp_count,
                    MAX(
                        COALESCE(
                            systolic_bp_mmhg,
                            CASE WHEN TRIM(CAST(code AS VARCHAR)) = '8480-6' THEN value_numeric END
                        )
                    ) AS max_sbp
                FROM silver_observations
                WHERE patient_id = ?
                """,
                [pid],
            )
            if bp_stats:
                reconciled_cohort_meta["sbp_count"] = int(bp_stats[0]["sbp_count"] or 0)
                reconciled_cohort_meta["max_sbp"] = (
                    float(bp_stats[0]["max_sbp"])
                    if bp_stats[0]["max_sbp"] is not None
                    else None
                )

        # 2. Demographics (silver_patients)
        pat_list = fetch_dicts(
            con, "SELECT * FROM silver_patients WHERE patient_id = ? LIMIT 1", [pid]
        )
        demographics = pat_list[0] if pat_list else {"patient_id": pid}

        # 3. Conditions (deduplicated by SNOMED code; active chronic clinical conditions prioritized)
        conditions = fetch_dicts(
            con,
            f"""
            WITH ranked AS (
                SELECT
                    *,
                    ROW_NUMBER() OVER (PARTITION BY code {cond_order}) AS rn
                FROM silver_conditions
                WHERE patient_id = ?
            )
            SELECT * EXCLUDE (rn)
            FROM ranked
            WHERE rn = 1
            {cond_priority_order}
            """,
            [pid],
        )

        # 4. Encounters (all acute/inpatient/ER + most recent ambulatory up to cap)
        encounters = fetch_dicts(
            con,
            f"""
            SELECT *
            FROM silver_encounters
            WHERE patient_id = ?
            ORDER BY
                CASE
                    WHEN UPPER(COALESCE(CAST(class_code AS VARCHAR), ''))
                         IN ('IMP', 'EMER', 'INPATIENT', 'EMERGENCY') THEN 0
                    ELSE 1
                END ASC
                {f", {enc_date_col} DESC NULLS LAST" if enc_date_col else ""}
            LIMIT {MAX_RECENT_ENCOUNTERS}
            """,
            [pid],
        )

        # 5. Latest observation per LOINC code (keeps prompt compact for Provider & Auditor)
        latest_observations = fetch_dicts(
            con,
            f"""
            WITH ranked AS (
                SELECT
                    *,
                    ROW_NUMBER() OVER (PARTITION BY code {obs_order}) AS rn
                FROM silver_observations
                WHERE patient_id = ?
            )
            SELECT * EXCLUDE (rn)
            FROM ranked
            WHERE rn = 1
            ORDER BY
                CASE WHEN code IN ('4548-4', '85354-9', '39156-5', '2093-3', '2085-9') THEN 0 ELSE 1 END ASC
                {f", {obs_date_col} DESC NULLS LAST" if obs_date_col else ""}
            LIMIT {MAX_LATEST_OBSERVATIONS}
            """,
            [pid],
        )

        # 6. Full HbA1c trajectory (for CMS Supervisor eCQM longitudinal trend scoring)
        hba1c_history = fetch_dicts(
            con,
            f"""
            SELECT
                code,
                display,
                value_numeric
                {f", {obs_date_col} AS effective_date" if obs_date_col else ""}
            FROM silver_observations
            WHERE patient_id = ?
              AND (code = '4548-4' OR LOWER(COALESCE(display, '')) LIKE '%a1c%')
            {obs_order}
            LIMIT 10
            """,
            [pid],
        )

        # 7. Episodes (silver_patient_episodes, if present)
        episodes = []
        if "silver_patient_episodes" in views:
            episodes = fetch_dicts(
                con,
                "SELECT * FROM silver_patient_episodes WHERE patient_id = ? LIMIT 25",
                [pid],
            )

        # 8. Medications (silver_medications, if present)
        medications: list[dict[str, Any]] = []
        active_medications: list[dict[str, Any]] = []
        if "silver_medications" in views:
            med_rows = fetch_dicts(
                con,
                """
                SELECT
                    medication_id,
                    resource_type,
                    medication_name,
                    rxnorm_code,
                    code_system,
                    dosage_text,
                    status,
                    intent,
                    authored_datetime,
                    is_active
                FROM silver_medications
                WHERE patient_id = ?
                ORDER BY is_active DESC, authored_datetime DESC NULLS LAST, medication_id ASC
                """,
                [pid],
            )
            medications = med_rows
            active_medications = [
                {
                    "medication_name": m["medication_name"],
                    "rxnorm_code": m["rxnorm_code"],
                    "dosage_text": m["dosage_text"],
                    "status": m["status"] or "active",
                    "authored_datetime": m["authored_datetime"],
                }
                for m in med_rows
                if bool(m.get("is_active"))
            ]

        # Assemble unified Gold payload consumed by all 3 agents
        payload = {
            "schema_version": "gold_pilot_v1",
            "patient_id": pid,
            "cohort_summary": reconciled_cohort_meta,
            "demographics": demographics,
            "clinical_state": {
                "conditions": conditions,
                "active_medications": active_medications,
                "medications": medications,
                "recent_encounters": encounters,
                "latest_observations": latest_observations,
                "hba1c_trajectory": hba1c_history,
                "episodes": episodes,
            },
            "agent_views": {
                "provider_focus": {
                    "complexity_tier": cohort_meta.get("complexity_tier"),
                    "active_condition_count": len(conditions),
                    "active_medication_count": len(active_medications),
                    "active_medications": [
                        {
                            "medication_name": m["medication_name"],
                            "rxnorm_code": m["rxnorm_code"],
                            "dosage_text": m["dosage_text"],
                            "status": m["status"],
                        }
                        for m in active_medications
                    ],
                    "latest_hba1c": hba1c_history[0] if hba1c_history else None,
                },
                "payer_auditor_focus": {
                    "total_lifetime_encounters": cohort_meta.get("total_encounters"),
                    "acute_encounters": cohort_meta.get("acute_encounters"),
                    "flagged_encounters_count": cohort_meta.get("flagged_encounters"),
                    "encounters_with_dq_flags": [
                        e.get("encounter_id")
                        for e in encounters
                        if e.get("data_quality_flags")
                    ],
                },
                "cms_supervisor_focus": {
                    "complexity_tier": cohort_meta.get("complexity_tier"),
                    "hba1c_readings_count": cohort_meta.get("hba1c_count"),
                    "max_hba1c": cohort_meta.get("max_hba1c"),
                },
            },
        }

        out_file = PAYLOAD_DIR / f"{pid}.json"
        out_file.write_text(json.dumps(payload, indent=2, default=json_default))
        all_payloads.append(payload)

    # Save combined cohort file for batch simulation / CMS Supervisor rollup
    combined_path = COHORT_DIR / "agent_payloads.json"
    combined_path.write_text(json.dumps(all_payloads, indent=2, default=json_default))

    print(f"Wrote {len(all_payloads)} individual payloads to {PAYLOAD_DIR}")
    print(f"Wrote combined cohort payload to {combined_path}")


if __name__ == "__main__":
    build_payloads()