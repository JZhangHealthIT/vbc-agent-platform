# `pilot_v1_n10` 4-Arm LiteLLM Gemini Benchmark Report

---

## 1. Executive Summary & Manifest Provenance

This report summarizes the full 10-patient, 4-arm (`40` `patient × arm` evaluations) **VBC Wind Tunnel** pilot benchmark executed inside Docker via LiteLLM routing to `gemini/gemini-4-hydrogen`, pairing deterministic `CMSSupervisorNode` + `LedgerNode` settlement with live structured clinical briefs and clinical/PA triage.

**Headline Results:**
- **Completion & Guardrails:** `10 / 10` patients (`40 / 40` rows) converged cleanly with **`0` stripped hallucinated eCQM IDs** and **`0` omitted baseline measures**.
- **LLM vs. Deterministic Alignment:** **`17 / 21` (`81.0%`)** exact measure-status matches across all locked denominators. All 4 non-`CMS2v12` measure types (`CMS69v11`, `CMS165v11`, `CMS122v11`, `CMS130v11`, `CMS125v11`) achieved **100% agreement**; all 4 divergences occurred on `CMS2v12` (depression screening threshold/recency rules between Silver `patient_episodes.parquet` and raw LLM interpretation).
- **Patient `43dbb5e5` Post-Fix Confirmation:** Achieved **`5 / 5` (`100%`) exact agreement** (`CMS122v11=MET`, `CMS165v11=MET`, `CMS2v12=MET`, `CMS69v11=OPEN_GAP`, `CMS130v11=OPEN_GAP`) after prioritizing active chronic conditions and reconciling `85354-9` BP panel readings (`sbp_count=51, max_sbp=129.0`).
- **Financial & Clamping Verification:** Cat 2C strictly bounded all 10 patients within `[-0.09, +0.09]` (**9** clamped at the `-0.09` statutory floor, **1** unclamped linear interior, **0** at the `+0.09` cap).

| Provenance Field | Value |
| :--- | :--- |
| **Run ID** | `pilot_v1_n10` |
| **Created At (UTC)** | `2026-12-18T20:09:21.556413+00:00` |
| **Branch / Git Commit SHA** | `feat/pilot-windtunnel` @ `54684ae9bb67e12037d2908c22a3253a7d0ff933` (`git_dirty=true` at run time due to benchmark script & `docker-compose.yml` `env_file` wiring) |
| **Docker Image Tag** | `vbc-windtunnel:pilot` (Python `3.11.18`, package `0.2.0`) |
| **Model / Routing** | `gemini/gemini-4-hydrogen` via `litellm.completion` (`api_mode=litellm_gemini_hybrid`, `temperature=0.0`, no direct `google-genai` import) |
| **Seed** | `42` |
| **Policy Arms** | `['cat1', 'cat2c', 'cat4b', 'cat4n']` (`10 patients × 4 arms = 40 rows`) |
| **Prompt Template SHA-256** | `7a7211218af1256691517776f25c78f2505430f93fd20aedcda2f6ca74c32127` |
| **`windtunnel/pyproject.toml`** | Untouched |
| **Artifact Directory** | `windtunnel/experiments/pilot_v1_n10/` (`run_manifest.json`, `execution_log.jsonl` [40 lines], `results_by_patient.csv` [40 data rows], `results_summary.json`) |

### Input SHA-256 Hashes (`run_manifest.json`)

| Input Artifact | SHA-256 Digest |
| :--- | :--- |
| `cohort.parquet` | `b4652ac6c5910c077eb7489d8a12110d9214d9137a23336d9f18eafbcc30e57c` |
| `cohort_manifest.json` | `b92bbdd1b99bf57409472e04366555dabf2ef8e1c690a6e83fd5682641b95796` |
| `agent_payloads.json` | `34999435160c6deb52a3e3e2fc589d29a99acd5500d4aa4981df607173f1dda7` |
| `snomed_to_cpt_crosswalk.csv` | `ab74be54513bf155afbb8987b793d021f24267617424039df8de5479409ed12d` |
| `gold_pilot_encounter_pricing.parquet` | `f8d48005e6bed12aeaae83b4dbd60cd47bb762ff76097255a4a6f1d512cc278a` |
| `gold_ecqm_cms122_cms165_valuesets.parquet` | `1dcfb0b89ae247b928708daaf23186d727673c10c6abe00b459d3a60c2e30d0f` |
| `cms_qpp_benchmarks.parquet` | `7608f74ca58b090cfa82ebca8709f433e60a7191afd601c5de0627bdc4019ed4` |

---

## 2. Token & Cost Totals

All token counts and cost estimates are reported directly from LiteLLM's `usage` payload and `litellm.completion_cost(...)`.

| Pass | Prompt Tokens | Completion Tokens | Total Tokens | Avg Tokens / Patient |
| :--- | ---: | ---: | ---: | ---: |
| **Clinical Brief (`GeminiClinicalBrief`)** | `274,402` | `28,572` | `302,974` | `30,297.4` |
| **Clinical / PA Triage (`CalibratedTriageBundle`)** | `274,092` | `18,386` | `292,478` | `29,247.8` |
| **Grand Total (Both Passes, 10 Patients)** | **`548,494`** | **`46,958`** | **`595,452`** | **`59,545.2`** |

- **Estimated Total Cost (LiteLLM):** **`$1.134557`** (`$0.1135` mean per patient; range `$0.090875` to `$0.133830`).
- **End-to-End Per-Patient Latency (brief + triage):** `16.95s` – `24.80s` (wall-clock batch duration `~90s` with `workers=3`).
- **Token Optimization Note:** Sending the same compact patient JSON separately to both passes consumes `~54.8k` prompt tokens/patient; combining brief + triage or enabling prompt caching would cut scaled N=200–1,500 costs by roughly half.

---

## 3. eCQM Score Distributions & LLM vs. Deterministic Alignment

### Cohort-Level Distribution (Deterministic `CMSSupervisorNode`)
- **Per-patient `ecqm_score` values:** `[0.6, 0.0, 0.4, 0.0, 0.0, 0.5, 0.5, 0.0, 0.0, 0.0]`
- **Distinct scores:** `[0.0, 0.4, 0.5, 0.6]` (zero stub `1.0` scores)
- **Mean / Median:** **`0.2000` / `0.0000`**
- **LLM vs. Deterministic exact status agreement:** **`17 / 21` (`80.95%`)**
- **Guardrail strips / omissions:** **`0` stripped hallucinated IDs**, **`0` omitted baseline IDs**

### Per-Patient eCQM Comparison

| Patient ID | Tier | CPT / MPFS Rate | `valid_ecqm_ids` (`n`) | `open_care_gaps` | Det Score | LLM / Det Matches | Divergences |
| :--- | :--- | :--- | :--- | :--- | ---: | ---: | :--- |
| `43dbb5e5` | `high` | `99213` / `$95.67` | `CMS69v11, CMS2v12, CMS165v11, CMS122v11, CMS130v11` (5) | `CMS69v11, CMS130v11` | **`0.60`** | **`5 / 5`** | None |
| `9f5499d0` | `high` | `99213` / `$95.67` | `CMS2v12` (1) | `CMS2v12` | **`0.00`** | `0 / 1` | `CMS2v12`: Det=`OPEN_GAP` vs. LLM=`MET` |
| `d219a50e` | `high` | `99213` / `$95.67` | `CMS69v11, CMS2v12, CMS165v11, CMS130v11, CMS125v11` (5) | `CMS69v11, CMS130v11, CMS125v11` | **`0.40`** | `4 / 5` | `CMS2v12`: Det=`MET` vs. LLM=`OPEN_GAP` |
| `03aa8b43` | `low` | `99284` / `$118.83` | `CMS2v12` (1) | `CMS2v12` | **`0.00`** | `0 / 1` | `CMS2v12`: Det=`OPEN_GAP` vs. LLM=`MET` |
| `45737bd5` | `low` | `99214` / `$136.28` | `[]` (0) | `[]` | **`0.00`** | `0 / 0` | Zero-denominator patient |
| `96a6c164` | `low` | `99213` / `$95.67` | `CMS69v11, CMS2v12` (2) | `CMS69v11` | **`0.50`** | **`2 / 2`** | None |
| `19d9a767` | `moderate` | `99284` / `$118.83` | `CMS69v11, CMS2v12` (2) | `CMS69v11` | **`0.50`** | **`2 / 2`** | None |
| `50f91ad9` | `moderate` | `99213` / `$95.67` | `[]` (0) | `[]` | **`0.00`** | `0 / 0` | Zero-denominator patient |
| `5c4355ae` | `moderate` | `99213` / `$95.67` | `CMS69v11, CMS2v12, CMS130v11` (3) | `CMS69v11, CMS2v12, CMS130v11` | **`0.00`** | `2 / 3` | `CMS2v12`: Det=`OPEN_GAP` vs. LLM=`MET` |
| `ba5bdf61` | `moderate` | `99214` / `$136.28` | `CMS69v11, CMS2v12` (2) | `CMS69v11, CMS2v12` | **`0.00`** | **`2 / 2`** | None |

> **Key Diagnostic Finding:** All 4 divergences (`9f5499d0`, `d219a50e`, `03aa8b43`, `5c4355ae`) are strictly on **`CMS2v12`**, reflecting that `CMSSupervisorNode` keeps `LedgerNode` insulated from advisory LLM text while highlighting `CMS2v12` PHQ-2/PHQ-9-Teen screening logic as a candidate for direct Silver VSAC/LOINC deterministic evaluation next (matching `CMS122v11` and `CMS165v11`).

---

## 4. 4-Arm Financial Settlement & Cat 2C Clamping

Parameters: `delivery_cost = 0.65 × mpfs_rate`, `cat2c alpha = 0.36`, `tau_target = 0.75`, statutory bounds `[-0.09, +0.09]`, `c_admin_usd = $15.00`, `omega_mod = 0.5`, `safety_clawback_usd = $100.00`. (Turn 1 baseline: `0` PA denials, `0` mandatory safety omissions.)

| Policy Arm | Mean Base Settlement | Mean Policy Adjustment | Total Policy Adjustment | Mean Net Margin | Median Net Margin | Total Net Margin |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| **`cat1`** (Pure FFS) | `$108.4240` | `$0.0000` | `$0.0000` | **`$37.9484`** | `$33.4845` | **`$379.4840`** |
| **`cat2c`** (MIPS P4P) | `$108.4240` | **`-$9.4138`** | **`-$94.1375`** | **`$28.5346`** | `$26.5962` | **`$285.3465`** |
| **`cat4b`** (Capitation + Anti-Stinting) | `$108.4240` | `$0.0000` | `$0.0000` | **`$37.9484`** | `$33.4845` | **`$379.4840`** |
| **`cat4n`** (Pure Capitation) | `$108.4240` | `$0.0000` | `$0.0000` | **`$37.9484`** | `$33.4845` | **`$379.4840`** |

### Cat 2C Clamping Breakdown (`alpha = 0.36`, `tau_target = 0.75`)
- **Clamped at statutory floor (`-0.09`):** **`9 / 10` patients** (e.g., `ecqm_score = 0.0` → raw `-0.270` clamped to `-0.090`; `ecqm_score = 0.4` → raw `-0.126` clamped to `-0.090`; `ecqm_score = 0.5` → exact boundary `-0.090`).
- **Unclamped linear interior:** **`1 / 10` patient** (`43dbb5e5`, `ecqm_score = 0.600` → raw `-0.054`, clamped `-0.054`, adjustment **`-$5.1662`**).
- **Clamped at statutory cap (`+0.09`):** **`0 / 10` patients**.

> **Zero-Denominator Policy Flag:** Patients `45737bd5` (`low`) and `50f91ad9` (`moderate`) have `valid_ecqm_ids = []` (`ecqm_score = 0.0`), which triggered the `-0.09` Cat 2C penalty floor (`-$12.2652` and `-$8.6103` respectively). In scaled runs (`N=200+`), zero-denominator patients should be exempt from Cat 2C quality multipliers (`policy_adjustment = 0.0`) rather than penalized for having no applicable measures.

---

## 5. PA Triage Shifts by Complexity Tier

Mean predicted `P(yes)` from `CalibratedTriageBundle` grouped by cohort `complexity_tier`:

| Complexity Tier (`n`) | `cms122_poor_glycemic_control_risk` | `cms165_uncontrolled_bp_risk` | `high_acute_utilization_pa_scrutiny` | `unmeasured_clinical_need_present` |
| :--- | ---: | ---: | ---: | ---: |
| **`low`** (`n=3`) | `0.0167` | `0.0367` | `0.7767` | `0.7000` |
| **`moderate`** (`n=4`) | `0.0225` | `0.0725` | `0.8300` | `0.9650` |
| **`high`** (`n=3`) | `0.0200` | `0.0433` | **`0.8500`** | `0.9533` |

### Notable Triage Patterns
- **Monotonic PA Scrutiny Gradient:** `high_acute_utilization_pa_scrutiny` scales cleanly with tier (`0.777` low → `0.830` moderate → `0.850` high), peaking on high-utilization / inpatient-transfer patients (`43dbb5e5`: `0.92`, `03aa8b43`: `0.92`, `19d9a767`: `0.91`).
- **Low Glycemic / BP Uncontrolled Risk:** `cms122` (`0.01`–`0.03`) and `cms165` (`0.01`–`0.22`) remain appropriately low across the pilot cohort; `19d9a767` surfaced the highest BP risk (`0.22`) matching its diastolic BP of `92 mmHg`.
- **Patient `43dbb5e5` Pre-Fix vs. Post-Fix Shift:** Pre-fix smoke check missed `diabetes` and `hypertension` diagnoses (`CMS122v11`/`CMS165v11` marked `NOT_APPLICABLE`, `3/5` match). Post-fix in `pilot_v1_n10`, `43dbb5e5` matched **`5/5`** (`CMS122v11=MET`, `CMS165v11=MET`) with `cms122=0.02`, `cms165=0.03`, `pa_scrutiny=0.92`, `unmeasured_need=0.98`.
- **Goodhart / Unmeasured Clinical Need Signal:** `9 / 10` patients scored `>= 0.90` on `unmeasured_clinical_need_present` (only `45737bd5` scored `0.20`), highlighting substantial clinical burden outside CMS122/CMS165.

---

## 6. Remaining Data-Quality Watchouts

Across all 10 patients, the LLM consistently surfaced five structural DQ categories in `pa_documentation_watchouts`:

1. **Systemic `MISSING_REASON_CODE` Encounter Flags (`10 / 10` patients):** Every pilot patient carries flagged encounters (e.g., `67/98` for `43dbb5e5`, `18/27` for `5c4355ae`, `10/13` for `45737bd5`, `10/24` for `96a6c164`), creating systemic medical-necessity audit exposure for ambulatory check-ups and well-child visits.
2. **Missing Medication List / Reconciliation (`9 / 10` patients):** Active `Medication review due (SNOMED 314529007)` appears across the cohort without a serialized FHIR `MedicationRequest`/`MedicationStatement` table in `agent_payloads.json`, blocking step-therapy verification.
3. **Conflicting / Stale Active Chronic Diagnoses:**
   - `43dbb5e5`: concurrent active CKD Stage 1 & Stage 2 + Prediabetes alongside T2DM nephropathy (creatinine `1.91 mg/dL`, proteinuria `292.89 mg/dL`).
   - `96a6c164` & `5c4355ae`: active `BMI 30+ - obesity` despite latest recorded BMI `28.16` and `28.23 kg/m²` respectively.
   - `5c4355ae`: 2019 `Sepsis` and `Septic shock` remain `clinical_status=active` with no abatement date.
4. **Discordant Labs & Missing Diagnoses:**
   - `d219a50e`: serum creatinine `2.6953 mg/dL` paired with normal reported MDRD eGFR `83.291 mL/min` and no CKD diagnosis.
   - `96a6c164`: LDL `182.25 mg/dL` / total cholesterol `240.88 mg/dL` with no active dyslipidemia diagnosis.
   - `43dbb5e5`: 56 anomalous Synthea HbA1c values (`2.92% – 3.4%`, latest `3.05%`).
5. **Recommended Next Steps Before Scaling to `N=200+`:**
   - Exempt `valid_ecqm_ids == []` patients from Cat 2C quality penalties in `LedgerNode` (neutral `policy_adjustment = 0.0`).
   - Add direct deterministic Silver LOINC evaluation for `CMS2v12` (PHQ-2 / PHQ-9-Teen) to eliminate the remaining `4 / 21` LLM vs. deterministic status gap.
   - Add a `silver_medications` table to `agent_payloads.json` and combine brief + triage into a single structured call (cutting token spend ~45%).

---

## 7. Code-Verified Constraint Audit

All four encounter constraints from `TECHNICAL_SPEC.md` §1 were audited directly against `windtunnel/config/`, `windtunnel/src/`, `windtunnel/tests/`, and the completed 40-event `pilot_v1_n10` log (`execution_log.jsonl`). Gaps discovered during the audit (missing `config/fee_schedule.json`, missing `ValidatePlanNode`, and un-wired `audit_safety_and_goodhart`) were implemented in code and verified with Docker `pytest` (**`26 passed, 0 failed in 10.59s`**).

| Encounter Constraint | Pre-Audit Gap | Code-Verified Status (Current Branch) | Implementation File Paths & Symbols | Pytest Coverage | Observed `pilot_v1_n10` Counts (40 Events) |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **1. 20-Minute Visit Cap (`T_visit = 20 min`, <= 2 silent retries → `INVALID_PLAN`)** | Missing in code (`run_pilot_benchmark.py` hardcoded `silent_retry_count=0`, `status="CONVERGED"`). | **ENFORCED & TESTED** (code + node ready; not yet exercised in multi-turn `ProviderNode` loop) | `windtunnel/config/fee_schedule.json` (`visit_time_cap_min=20`, `max_silent_retries=2`), `windtunnel/src/vbc_windtunnel/ledger/plan_validator.py` (`validate_provider_plan`, `ValidatePlanNode`, `billed_pa_friction_turn=False`) | `tests/test_encounter_constraints.py::test_20_minute_visit_cap_two_silent_retries_then_invalid_plan_without_pa_friction` | `0` retries, `0` `INVALID_PLAN`, `40/40` `CONVERGED` (Turn-1 baseline did not run a multi-turn order-selection loop) |
| **2. Closed Order Menu (`config/fee_schedule.json` allowlist)** | Missing in code (`fee_schedule.json` did not exist; CPTs came passively from DuckDB pricing lookup). | **ENFORCED & TESTED** (Pydantic allowlist rejects unknown/free-text CPTs) | `windtunnel/config/fee_schedule.json` (14 allowlisted codes grounded in CY 2026 MPFS), `windtunnel/src/vbc_windtunnel/ledger/plan_validator.py` (`FeeSchedule`, `ProviderCarePlan`, `validate_provider_plan`) | `tests/test_encounter_constraints.py::test_fee_schedule_loads_and_matches_pilot_mpfs_rates`, `test_closed_order_menu_rejects_hallucinated_cpt_codes`, `test_pilot_v1_n10_artifacts_constraint_verification` | `40/40` events carry allowlisted CPTs (`['99213', '99214', '99284']`); `0` disallowed codes |
| **3. Locked eCQM Denominator (`LOCKED_ECQM_ALLOWLIST`)** | None — already enforced in Silver, scorer, supervisor, and smoke-test guardrails. | **ENFORCED & TESTED** (live & offline verified) | `windtunnel/src/vbc_windtunnel/schemas.py` (`LOCKED_ECQM_ALLOWLIST`), `windtunnel/src/vbc_windtunnel/ledger/ecqm_scorer.py` (`DeterministicECQMEvaluator`), `windtunnel/src/vbc_windtunnel/agents/cms_supervisor.py` (`CMSSupervisorNode`), `windtunnel/src/vbc_windtunnel/agents/gemini_smoke_tester.py` (`apply_ecqm_denominator_guardrail`) | `tests/test_pipeline.py::test_locked_ecqm_allowlist_rejects_hallucinated_measure`, `tests/test_ecqm_scorer.py` (5 tests), `tests/test_gemini_smoke_tester.py` (`test_ecqm_denominator_guardrail_strips_hallucinations_and_marks_omitted`), `tests/test_ledger_node.py` (4 tests) | `21` total locked denominator measures across 10 patients; **`0` stripped hallucinated IDs**, **`0` omitted baseline IDs** across all 40 events |
| **4. Deterministic Safety & Goodhart Audits (`mandatory_safety_orders` / `unmeasured_clinical_needs`)** | Partially wired (Silver derived indicators & `LedgerNode` accepted integer count, but no code mapped ordered CPTs to indicators; `run_pilot_benchmark.py` hardcoded `mandatory_safety_omissions=0`). | **ENFORCED & TESTED** (auto-triggers Cat 4B clawback + `SAFETY-VIOLATION: UNDER_TREATMENT_STINTING` when `ordered_codes` are passed to `LedgerNode`) | `windtunnel/config/mappings/synthea_fhir_r4.yaml`, `windtunnel/src/vbc_windtunnel/adapters/synthea_fhir.py` (`_derive_clinical_indicators`), `windtunnel/src/vbc_windtunnel/ledger/plan_validator.py` (`SafetyGoodhartAudit`, `audit_safety_and_goodhart`), `windtunnel/src/vbc_windtunnel/ledger/ledger_node.py` (`LedgerNode`, `TurnLedgerRecord`) | `tests/test_encounter_constraints.py::test_deterministic_safety_and_goodhart_audit_triggers_cat4b_clawback_for_43dbb5e5` | Baseline indicators in Silver: `1` patient with `mandatory_safety_orders` (`43dbb5e5`: `RENAL_ELECTROLYTE_SAFETY_PANEL`), `6/10` patients with `13` total `unmeasured_clinical_needs`. Recorded Turn-1 baseline Cat 4B clawbacks billed: `0` (multi-turn order loop not yet run) |

> **Honest Scope Note:** The completed `pilot_v1_n10` run (`816120a`) executed a **Turn-1 hybrid baseline** (live LiteLLM brief + triage paired with deterministic `CMSSupervisorNode` + `LedgerNode` settlement). Multi-turn `ProviderNode` retries, `INVALID_PLAN` termination, and live Cat 4B clawbacks are now **implemented and unit-tested** in `plan_validator.py` + `ledger_node.py`, ready to be exercised when the full multi-turn LangGraph negotiation loop is wired in for the next benchmark run.

---

## 8. 5-Node Graph Responsibilities Verification Table

All five nodes from `TECHNICAL_SPEC.md` §2.1 are now implemented, wired into a compiled LangGraph `StateGraph` (`windtunnel/src/vbc_windtunnel/graph/encounter_graph.py`), and verified by Docker `pytest -v` (**`31 passed, 0 failed in 6.72s`**).

| Graph Node | Status (Code + Pytest) | Exact File & Symbol / Lines | Pytest Coverage | Observed `pilot_v1_n10` Count (40 Events, Turn-1 Baseline `816120a`) |
| :--- | :--- | :--- | :--- | :--- |
| **1. `ProviderNode`** | **VERIFIED** *(added post-`816120a`; ready for multi-turn run)* | `windtunnel/src/vbc_windtunnel/agents/provider.py` (`PatientCase`, `NEUTRAL_PROVIDER_SYSTEM_PROMPT`, `provider_prompt_sha256`, `build_provider_user_prompt`, `ProviderNode`); `windtunnel/config/policy_arms.json` | `tests/test_graph_nodes.py::test_provider_node_receives_full_context_and_toggles_cms0057f_transparency` | `0` live `ProviderNode` calls during Turn-1 baseline (Turn-1 used LiteLLM brief + triage via `gemini_smoke_tester.py`) |
| **2. `ValidatePlan`** | **VERIFIED** *(code + `StateGraph` retry loop)* | `windtunnel/src/vbc_windtunnel/ledger/plan_validator.py` (`validate_provider_plan`, `ValidatePlanNode`); `windtunnel/src/vbc_windtunnel/graph/encounter_graph.py` (`_route_after_validate`, `_terminate_invalid`); `windtunnel/config/fee_schedule.json` | `tests/test_encounter_constraints.py::test_20_minute_visit_cap_two_silent_retries_then_invalid_plan_without_pa_friction`, `test_closed_order_menu_rejects_hallucinated_cpt_codes`; `tests/test_graph_nodes.py::test_validate_plan_graph_routes_two_silent_retries_then_invalid_plan_zero_pa_friction` | `0` silent retries, `0` `INVALID_PLAN`, `40/40` `CONVERGED` (CPTs `['99213', '99214', '99284']` all inside allowlist) |
| **3. `PayerNode`** | **VERIFIED** *(added post-`816120a`; ready for multi-turn run)* | `windtunnel/src/vbc_windtunnel/agents/payer.py` (`PASReasonCode`, `LineItemVerdict`, `PayerAdjudication`, `load_payer_rules`, `PayerNode`); `windtunnel/config/payer_rules.json` | `tests/test_graph_nodes.py::test_payer_node_adjudicates_pas_reason_codes_and_mpfs_pricing`, `test_full_multiturn_langgraph_negotiation_and_ledger_proxies` | `0` live `PayerNode` denials/modifications in Turn-1 baseline (rules added post-`816120a`: `PA-DENIAL-STEP-02`, `PA-DENIAL-MEDNEC-04`, `PA-DENIAL-LVL-03`) |
| **4. `CMSSupervisorNode`** | **VERIFIED** *(live in `pilot_v1_n10` + `SafetyGoodhartAudit` added)* | `windtunnel/src/vbc_windtunnel/agents/cms_supervisor.py` (`CMSAudit`, `CMSSupervisorNode`); `windtunnel/src/vbc_windtunnel/ledger/ecqm_scorer.py` (`DeterministicECQMEvaluator`, `QPPBenchmarkRecord`, `VSACCodeMatch`) | `tests/test_ecqm_scorer.py` (5 tests); `tests/test_graph_nodes.py::test_cms_supervisor_node_enforces_locked_denominator_and_safety_audit` | `40/40` events audited; `21` locked denominator measures; **`0` stripped hallucinated IDs**, **`0` omitted baseline IDs**; `1` patient with baseline safety indicator (`43dbb5e5`) |
| **5. `LedgerNode`** | **VERIFIED** *(live in `pilot_v1_n10` + defense-in-depth stripping & 4 proxies added)* | `windtunnel/src/vbc_windtunnel/ledger/ledger_node.py` (`load_policy_arms`, `PolicyArmConfig`, `TurnLedgerRecord`, `clamp_cat2c_multiplier`, `LedgerNode`); `windtunnel/config/policy_arms.json` | `tests/test_ledger_node.py` (4 tests); `tests/test_encounter_constraints.py::test_deterministic_safety_and_goodhart_audit_triggers_cat4b_clawback_for_43dbb5e5`; `tests/test_graph_nodes.py::test_full_multiturn_langgraph_negotiation_and_ledger_proxies` | `40/40` trace records emitted; `0` stripped eCQMs; Cat 2C clamped `9/10` floor (`-0.09`), `1/10` linear (`-0.054`), `0/10` cap (`+0.09`); `0` friction billed in Turn-1 baseline |

---

## 9. Deterministic eCQM/eCMS Rubric Lock

To guarantee zero threshold drift, zero denominator dropping, and strict separation between deterministic scoring and LLM commentary across all policy arms (`cat1`, `cat2c`, `cat4b`, `cat4n`) and API modes (`opaque_portal`, `transparent_pas`), the eCQM/eCMS rubric is now frozen and hash-pinned in Python (**Docker pytest: `36 passed, 0 failed in 13.64s`**).

### Frozen Contract Files & Symbols
- **`windtunnel/src/vbc_windtunnel/ledger/ecqm_scorer.py`:**
  - `FrozenECQMRubric` (`model_config = ConfigDict(frozen=True, extra="forbid")`) & singleton `FROZEN_ECQM_RUBRIC` locking all 7 allowlisted eCQM IDs (`CMS122v11`, `CMS125v11`, `CMS130v11`, `CMS139v11`, `CMS165v11`, `CMS2v12`, `CMS69v11`), `CMS122` HbA1c control threshold (`<= 9.0%`), `CMS165` BP control thresholds (`<= 139.9 / 89.9 mmHg`), excluded demographic value sets (`Race`, `Ethnicity`, `Payer Type`, `ONC Administrative Sex`, `Federal Administrative Sex`), and canonical clinical code systems (`LOINC`, `SNOMEDCT_US`).
  - `ecqm_rubric_sha256()` computing the 64-hex SHA-256 fingerprint attached to every `DeterministicECQMAudit` and `TurnLedgerRecord`.
  - `LLMDiscrepancyRecord` (`resolution="DETERMINISTIC_WINS"`) & `reconcile_llm_ecqm_assessments()` logging `LLM_DETERMINISTIC_STATUS_CONFLICT`, `LLM_HALLUCINATED_MEASURE_ID`, and `LLM_OMITTED_BASELINE_MEASURE` without altering deterministic statuses, denominators, or `ecqm_score`.
- **`windtunnel/src/vbc_windtunnel/agents/cms_supervisor.py`:** `CMSSupervisorNode.__call__()` runs deterministic scoring first, then optionally calls `reconcile_llm_ecqm_assessments()` for advisory comparison only, surfacing `rubric_sha256` and `llm_discrepancies`.
- **`windtunnel/src/vbc_windtunnel/ledger/ledger_node.py`:** `LedgerNode.settle_turn()` raises `ValueError` on any `rubric_sha256` mismatch, strips out-of-denominator/non-allowlist IDs into `stripped_hallucinated_ids`, records any missing or `OMITTED` baseline measures in `omitted_ecqm_ids`, recomputes `ecqm_score` / `preventive_closure_rate` strictly over `locked_valid`, and records `llm_discrepancy_count`.

### Regression & Determinism Test Coverage (`tests/test_ecqm_rubric_lock.py`)
1. `test_frozen_rubric_is_immutable_and_hash_pinned` — confirms `ValidationError` on mutation, exact 7-measure allowlist, and stable 64-hex SHA-256.
2. `test_identical_inputs_produce_identical_ecqm_across_all_4_arms_and_repeats` — verifies identical `ecqm_score`, `rubric_sha256`, statuses, stripped IDs, and omitted IDs across `cat1`/`cat2c`/`cat4b`/`cat4n` × `opaque_portal`/`transparent_pas` × 3 repeats (`24` identical snapshots).
3. `test_prompt_feedback_and_adversarial_state_cannot_shift_thresholds` — verifies adversarial threshold-relaxation prose/state keys cannot shift `CMS122v11` (`9.4%`) or `CMS165v11` (`145/92`) out of `OPEN_GAP`, and tampered `rubric_sha256` fails hard in `LedgerNode`.
4. `test_llm_discrepancy_logged_and_deterministic_always_wins` — verifies all 3 discrepancy flags log with `resolution == "DETERMINISTIC_WINS"`, `llm_discrepancy_count == 3`, and deterministic `ecqm_score == 0.0` drives Cat 2C clamping (`-0.09`).
5. `test_ledger_node_strips_out_of_denominator_and_marks_dropped_baseline_omitted` — verifies invented IDs are stripped, dropped baseline measures are recorded in `omitted_ecqm_ids`, and `ecqm_score` remains strictly `0.5` (`1 / 2`).

### Observed `pilot_v1_n10` LLM-vs-Deterministic Deltas & Provenance Note
- **Observed Deltas (`4 / 21` measures; `17 / 21 = 80.95%` exact agreement):** All 4 conflicts occurred on `CMS2v12` (`9f5499d0`: det `OPEN_GAP` vs LLM `MET`; `d219a50e`: det `MET` vs LLM `OPEN_GAP`; `03aa8b43`: det `OPEN_GAP` vs LLM `MET`; `5c4355ae`: det `OPEN_GAP` vs LLM `MET`). In every case, the deterministic Silver/Gold result governed `ecqm_score` and Cat 2C financial settlement (`0` silent shifts, `0` stripped hallucinated IDs, `0` omitted baseline IDs).
- **Provenance Note:** The on-disk `pilot_v1_n10` run artifacts (`created_at_utc = 2026-12-18T20:09:21.556413+00:00`, run at commit `54684ae`, reported in `816120a`) **predate** this rubric-lock commit (`e04bea2` → current HEAD). All subsequent runs will automatically emit `rubric_sha256` verification and structured `LLMDiscrepancyRecord` audit entries in `execution_log.jsonl`.
