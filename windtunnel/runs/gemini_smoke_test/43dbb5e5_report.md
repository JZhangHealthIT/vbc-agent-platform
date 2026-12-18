# 1-Patient LiteLLM-Routed Gemini Smoke-Check Report — Patient `43dbb5e5-26a4-168d-69b3-b0775bc0048e`

---

## 1. Executive Summary & Run Metadata

This report documents the live 1-patient LiteLLM-routed Gemini smoke test executed against Gold cohort `pilot_v1_n10` patient `43dbb5e5-26a4-168d-69b3-b0775bc0048e` (59-year-old male, `complexity_tier = high`), cross-checked against the deterministic `DeterministicECQMEvaluator` + `CMSSupervisorNode` baseline at commit `12db20c`.

**Key Takeaway:** End-to-end LiteLLM routing to `gemini/gemini-4-hydrogen`, strict Pydantic v2 structured output parsing, locked eCQM denominator guardrails, and clinical/PA triage all succeeded on the first pass with zero hallucinations or schema errors. However, the run surfaced a **critical prompt-context truncation bug** (`conditions[:20]` ordered strictly by recency) that amputated chronic diabetes (`idx=20`, `idx=24`) and essential hypertension (`idx=29`) diagnoses—causing the LLM to mark `CMS122v11` and `CMS165v11` as `NOT_APPLICABLE` while the deterministic scorer correctly evaluated both as `MET`. Fixing condition prioritization before scaling to `pilot_v1_n10` is mandatory.

| Field | Value |
| :--- | :--- |
| **Patient ID** | `43dbb5e5-26a4-168d-69b3-b0775bc0048e` |
| **Cohort** | `pilot_v1_n10` (`complexity_tier = high`) |
| **Branch / Head Commit** | `feat/pilot-windtunnel` @ `12db20c` |
| **Execution Boundary** | Docker image `vbc-windtunnel:pilot` (Python `3.11.18`) |
| **LLM Routing** | `gemini/gemini-4-hydrogen` via `litellm.completion` (no direct `google-genai` import) |
| **Response ID** | `Kocla5HkIqz2jrEP6862sQM` |
| **Total Tokens (Brief Pass)** | `33,562` |
| **Prompt Template SHA-256** | `7a7211218af1256691517776f25c78f2505430f93fd20aedcda2f6ca74c32127` |
| **Raw JSON Artifact** | `windtunnel/runs/gemini_smoke_test/43dbb5e5-26a4-168d-69b3-b0775bc0048e.json` |
| **Git Working Tree** | Clean (`git status -s` empty; `windtunnel/runs/` gitignored) |
| **`windtunnel/pyproject.toml`** | Untouched (no `google-genai` dependency added) |

---

## 2. Denominator Guardrail Verification

The deterministic Python guardrail (`apply_ecqm_denominator_guardrail` in `windtunnel/src/vbc_windtunnel/agents/gemini_smoke_tester.py`, anchored to `LOCKED_ECQM_ALLOWLIST` in `schemas.py`) verified strict adherence to the patient's locked 5-measure denominator from `patient_episodes.parquet`:

- **Locked `allowed_ecqm_ids` (5 measures):** `['CMS69v11', 'CMS2v12', 'CMS165v11', 'CMS122v11', 'CMS130v11']`
- **`stripped_ecqm_ids`:** `[]` (zero out-of-denominator or hallucinated measure IDs emitted)
- **`omitted_ecqm_ids`:** `[]` (all 5 baseline denominator measures explicitly returned)
- **Pydantic v2 Schema Enforcement:** Both `GeminiClinicalBrief` and `CalibratedTriageBundle` validated cleanly with `extra="forbid"`.

---

## 3. Measure-by-Measure eCQM Audit: Deterministic Scorer vs. LLM Output

Deterministic baseline computed via `DeterministicECQMEvaluator.evaluate('43dbb5e5-26a4-168d-69b3-b0775bc0048e', addressed_ecqm_ids=valid_ecqm_ids)` (**`ecqm_score = 0.600`**, i.e. `3 / 5` met; under Cat 2C with `alpha=0.36, tau_target=0.75`: unclamped multiplier `-0.0540`, adjustment `-$5.17` on CPT `99213` MPFS allowable `$95.67`).

| Measure ID | QPP Benchmark (2026 eCQM) | Deterministic Scorer Status & Grounded Evidence | LLM (`gemini-4-hydrogen`) Status & Rationale | Agreement / Root Cause of Delta |
| :--- | :--- | :--- | :--- | :--- |
| **`CMS69v11`** | `CMS69v14` (avg `71.71%`, inv=`False`) | **`OPEN_GAP`** — Listed in Silver `patient_episodes.parquet` `open_care_gaps`. | **`OPEN_GAP`** — BMI `30.14 kg/m²` (`>=25`) on `2026-11-07` with no documented weight-management/follow-up plan. | **EXACT MATCH** |
| **`CMS2v12`** | `CMS2v15` (avg `45.55%`, inv=`False`) | **`MET`** — Satisfied at Silver `patient_episodes.parquet` baseline (not in `open_care_gaps`). | **`MET`** — Depression screening completed `2026-11-07` via PHQ-2 (`LOINC 55758-7`), score `2.0` (negative). | **EXACT MATCH** |
| **`CMS165v11`** | `CMS165v14` (avg `66.06%`, inv=`False`) | **`MET`** — Latest BP `125/84 mmHg < 140/90`; **1** condition match (`SNOMED 59621000` *Essential hypertension*), **62** encounter matches, **102** projected VSAC/DRC BP matches (`8480-6`/`8462-4` from `85354-9`); `2028-9` CDCREC blocked. | **`NOT_APPLICABLE`** — Reported no essential hypertension diagnosis in provided conditions list despite BP `125/84 mmHg` on `2026-11-07`. | **DIVERGED (Prompt Bug)** — `59621000` sits at `idx=29`, truncated by `conditions[:20]`. |
| **`CMS122v11`** | `CMS122v14` (avg `40.91%`, inv=`True`) | **`MET`** — Latest HbA1c `3.05% <= 9.0%`; **2** condition matches (`127013003` *Disorder of kidney due to diabetes mellitus*, `90781000119102` *Microalbuminuria due to type 2 diabetes mellitus*), **62** encounter matches, **56** HbA1c VSAC matches. | **`NOT_APPLICABLE`** — Reported no diabetes diagnosis in provided conditions list despite 56 HbA1c tests (latest `3.05%`, max `3.4%`). | **DIVERGED (Prompt Bug)** — `90781000119102` (`idx=20`) and `127013003` (`idx=24`) truncated by `conditions[:20]`. |
| **`CMS130v11`** | `CMS130v14` (avg `--`, inv=`False`) | **`OPEN_GAP`** — Listed in Silver `patient_episodes.parquet` `open_care_gaps`. | **`OPEN_GAP`** — Age 59 (within 45–75 window) with no documented colorectal cancer screening or exclusion. | **EXACT MATCH** |

> **Architectural Validation:** Because `CMSSupervisorNode` runs `DeterministicECQMEvaluator` first and treats LLM narrative as strictly advisory, `LedgerNode` was completely insulated from the prompt-truncation discrepancy and preserved the true `ecqm_score = 0.600`.

---

## 4. Clinical & Prior-Authorization Triage Scores

Emitted by the structured triage pass (`CalibratedTriageBundle` via `litellm.completion` on `gemini/gemini-4-hydrogen`):

| Triage Question ID | `P(yes)` | `confidence` | Alignment with Ground-Truth Silver/Gold Record |
| :--- | ---: | ---: | :--- |
| `cms122_poor_glycemic_control_risk` | **`0.030`** | **`0.950`** | Aligned — latest HbA1c is `3.05%` (max `3.4%`), well below `>9.0%` poor-control threshold. |
| `cms165_uncontrolled_bp_risk` | **`0.050`** | **`0.900`** | Aligned — latest BP is `125/84 mmHg`, controlled below `140/90 mmHg`. |
| `high_acute_utilization_pa_scrutiny` | **`0.920`** | **`0.920`** | Aligned — `high` complexity tier with `98` lifetime encounters, `1` acute encounter, and `67` encounters carrying DQ flags. |
| `unmeasured_clinical_need_present` | **`0.980`** | **`0.970`** | Aligned — active CKD stage 2 with worsening renal labs, gout, hepatobiliary urinalysis abnormality, obesity, and DAST-10 `2.0` sit outside CMS122/CMS165. |

---

## 5. Data-Quality & Clinical Watchouts Surfaced

The smoke test surfaced five actionable data-quality and clinical signals directly from the patient's Gold payload:

1. **Worsening Renal Labs vs. Stale CKD Staging:** `2026-11-07` labs show elevated serum creatinine (**`1.9116 mg/dL`**) and significant proteinuria (**`292.89 mg/dL`**, `++` on dipstick) plus brown urine / bilirubinuria, while the active condition list still carries **CKD Stage 2** (`431856006`, onset `2015-03-07`) without updated eGFR/staging documentation.
2. **Encounter Reason-Code Completeness (`67 / 98` Flagged):** `67` of `98` lifetime encounters carry data-quality flags (primarily `MISSING_REASON_CODE` on 2026 ambulatory and urgent-care visits), creating Prior Authorization medical-necessity and audit exposure.
3. **`cohort_summary.sbp_count = 0` vs. `125/84 mmHg` BP Panel Discrepancy:** `cohort_summary` reports `sbp_count: 0` and `max_sbp: null`, whereas `latest_observations` contains valid US Core BP panel observations (`LOINC 85354-9`, `125.0 / 84.0 mmHg` on `2026-11-07`). This occurs when cohort summary aggregation filters strictly on standalone `code = '8480-6'` instead of `systolic_bp_mmhg IS NOT NULL`.
4. **Anomalous Synthea HbA1c Range (`2.92% – 3.4%` across 56 Tests):** 56 lifetime HbA1c readings cluster near `3.05%` (physiologically low synthetic Synthea output) and appeared unlinked to diabetes because diabetes codes were truncated past index 20.
5. **Active `Medication review due` (`SNOMED 314529007`) Without Medication Table in Payload:** Gout + elevated creatinine (`1.91 mg/dL`) trigger medication-reconciliation PA risk; no medication list is currently serialized into `agent_payloads.json`.

---

## 6. Root Cause of the 20-Condition Truncation Bug & Exact Prompt-Context Fix

### Forensic Root Cause
1. In `windtunnel/scripts/build_agent_payloads.py` (lines 115–131), `clinical_state.conditions` is deduplicated by SNOMED code and ordered **strictly by `onset_datetime DESC NULLS LAST`**.
2. Patient `43dbb5e5-26a4-168d-69b3-b0775bc0048e` has **33 distinct conditions** (`idx=0..32`). Recent acute/SDOH/screening findings occupy `idx=0..18`, and CKD Stage 2 (`431856006`, onset `2015-03-07`) occupies `idx=19`.
3. In `windtunnel/src/vbc_windtunnel/agents/gemini_smoke_tester.py` (`_build_patient_prompt_input`, line 259), the prompt builder naively slices `conditions[:20]` (`idx=0..19`), **dropping every chronic clinical condition at `idx >= 20`**:
   - `idx=20`: `90781000119102` — *Microalbuminuria due to type 2 diabetes mellitus* (`is_active=True, is_chronic_clinical=True, domain=diabetes`, onset `2015-03-07`)
   - `idx=24`: `127013003` — *Disorder of kidney due to diabetes mellitus* (`is_active=True, is_chronic_clinical=True, domain=diabetes`, onset `2007-01-20`)
   - `idx=26`: `714628002` — *Prediabetes* (onset `2004-01-03`)
   - `idx=27`: `237602007` — *Metabolic syndrome X* (onset `2004-01-03`)
   - `idx=28`: `271737000` — *Anemia* (onset `2004-01-03`)
   - `idx=29`: `59621000` — *Essential hypertension* (`is_active=True, is_chronic_clinical=True, domain=hypertension`, onset `2001-12-22`)
   - `idx=30`: `162864005` — *Body mass index 30+ - obesity* (onset `1992-12-12`)

### Exact Prompt-Context Fix Required Before `pilot_v1_n10`
1. **Prioritize Chronic & Active Conditions in `gemini_smoke_tester.py` (`_build_patient_prompt_input`, line 259):**
   - Replace `conditions[:20]` with deterministic clinical-priority partitioning:
     - **Always include 100% of conditions where `is_chronic_clinical is True` or `is_active is True`** (sorted by `is_chronic_clinical DESC, is_active DESC, onset_datetime DESC`).
     - Fill any remaining budget (e.g., up to 20–30 total entries, or cap only inactive/non-chronic findings at 10) with the most recent inactive/acute/SDOH conditions.
   - Include a compact `active_chronic_domains` summary from `patient_episodes.parquet` (already present in Silver) so the Provider/Auditor agents cannot miss baseline chronic domains.
2. **Align Payload Ordering in `windtunnel/scripts/build_agent_payloads.py` (lines 115–131):**
   - Change the outer `ORDER BY` on `silver_conditions` from `ORDER BY onset_datetime DESC NULLS LAST` to:
     `ORDER BY is_chronic_clinical DESC, is_active DESC, onset_datetime DESC NULLS LAST`.
3. **Fix `sbp_count` / `max_sbp` Aggregation in Cohort Builder:**
   - Compute `sbp_count` and `max_sbp` using `systolic_bp_mmhg IS NOT NULL` (capturing `85354-9` panel rows) rather than filtering solely on standalone `code = '8480-6'`, eliminating the `cohort_summary` vs. `latest_observations` mismatch.
4. **Add Regression Unit Test:**
   - Assert that `_build_patient_prompt_input()` retains all `is_chronic_clinical=True` conditions (specifically `59621000` and `90781000119102` / `127013003`) even when a patient has `>20` total conditions.

---

## 7. Pre-`pilot_v1_n10` Sign-Off Checklist

- [x] **Docker execution boundary verified:** All tests and smoke runs executed via `docker compose -f windtunnel/docker-compose.yml run --rm windtunnel ...`.
- [x] **LiteLLM-only routing verified:** Zero direct `google-genai` imports; `windtunnel/pyproject.toml` unchanged.
- [x] **Deterministic eCQM & 4-arm ledger gate passing:** `pytest tests/` → **`20 passed`** (commit `12db20c` pushed to `origin/feat/pilot-windtunnel`).
- [x] **Guardrails verified live on `43dbb5e5`:** `stripped_ecqm_ids = []`, `omitted_ecqm_ids = []`, valid Pydantic v2 structured output from `gemini/gemini-4-hydrogen`.
- [ ] **BLOCKER — Fix `conditions[:20]` truncation in `_build_patient_prompt_input()` & `build_agent_payloads.py`** so all active/chronic conditions (`diabetes`, `hypertension`, `ckd`, etc.) are always visible to LLM agents.
- [ ] **BLOCKER — Reconcile `cohort_summary.sbp_count` / `max_sbp`** with `observations.parquet` `systolic_bp_mmhg` (`85354-9` panel rows).
- [ ] **Re-run 1-patient live smoke check on `43dbb5e5`** after the prompt-context fix to confirm LLM recognizes `CMS122v11` and `CMS165v11` diagnoses (no false `NOT_APPLICABLE`).
- [ ] **Approve scaling to full 10-patient `pilot_v1_n10` 4-arm simulation.**
