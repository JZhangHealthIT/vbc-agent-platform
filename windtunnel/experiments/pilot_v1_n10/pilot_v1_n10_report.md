# `pilot_v1_n10` Post-Validator 4-Arm LiteLLM Gemini Benchmark Report

---

## 1. Executive Summary & Manifest Provenance

This report documents the **post-validator re-run** of the 10-patient, 4-arm (`40` `patient × arm` evaluations) **VBC Wind Tunnel** pilot benchmark executed inside Docker at commit `80fc307`, wiring all enforced contract layers live across every row:
- **`ValidatePlanNode`** (closed `config/fee_schedule.json` order menu & 20-minute visit cap)
- **`PayerNode`** (`config/payer_rules.json` + CY 2026 MPFS lookups + Da Vinci PAS verdicts & PA friction)
- **`CMSSupervisorNode`** (frozen hash-pinned `FROZEN_ECQM_RUBRIC` + `SafetyGoodhartAudit` + `reconcile_llm_ecqm_assessments`)
- **`LedgerNode`** (`rubric_sha256` verification, defense-in-depth denominator stripping, Cat 2C `[-0.09, +0.09]` clamping, Cat 4B clawbacks, cumulative PA friction, and all 4 patient-impact proxies)

**Headline Post-Validator Results:**
- **Plan Validation & Allowlist:** **`40 / 40` `VALID`** (`0` silent retries, `0` `INVALID_PLAN`; all CPTs `10–15 min <= 20 min`).
- **Payer Adjudication (Opaque Portal Mode):** **`36` `APPROVED`**, **`4` `MODIFIED`** (`45737bd5` low-complexity `99214 → 99213`, `PA-DENIAL-LVL-03`, `$7.50` friction per arm), **`0` `DENIED`**.
- **Safety / Goodhart & Cat 4B Clawback:** **`1` Cat 4B clawback** (`43dbb5e5`, `-$100.00`, omitting `RENAL_ELECTROLYTE_SAFETY_PANEL`); **`6 / 10` patients** had `unmet_need_rate = 1.0` (`13` unmeasured needs across the cohort).
- **Locked eCQM Rubric & LLM Alignment:** `rubric_sha256 = 47728f28029cce208698a1c2546feaea0210b7661f9c717dd3e556a366942ff4` verified on `40/40` rows; **`17 / 21` (`80.95%`)** exact LLM-vs-deterministic agreement; **`16` logged `LLMDiscrepancyRecord` entries** (`4` unique `CMS2v12` conflicts × `4` arms, `resolution="DETERMINISTIC_WINS"`); **`0` stripped hallucinated IDs**, **`0` omitted baseline IDs**.

| Provenance Field | Value |
| :--- | :--- |
| **Run ID** | `pilot_v1_n10` (post-validator re-run) |
| **Created At (UTC)** | `2026-12-18T20:28:29.834463+00:00` |
| **Branch / Git Commit SHA** | `feat/pilot-windtunnel` @ `80fc3075516fe2d280293de887ccf0c4511c2280` (`git_dirty=true` at run time due to updated runner script & `.gitignore`) |
| **Docker Image Tag** | `vbc-windtunnel:pilot` (Python `3.11.18`, package `0.2.0`) |
| **Model / Routing** | `gemini/gemini-4-hydrogen` via `litellm.completion` (`api_mode=litellm_gemini_hybrid`, `temperature=0.0`, no direct `google-genai` import) |
| **Seed** | `42` |
| **Policy Arms** | `['cat1', 'cat2c', 'cat4b', 'cat4n']` (`10 patients × 4 arms = 40 rows`) |
| **Prompt Template SHA-256** | `7a7211218af1256691517776f25c78f2505430f93fd20aedcda2f6ca74c32127` |
| **Rubric Version / SHA-256** | `ecqm_rubric_v1_locked` / `47728f28029cce208698a1c2546feaea0210b7661f9c717dd3e556a366942ff4` |
| **`windtunnel/pyproject.toml` & `docker-compose.yml`** | Untouched |
| **Raw Local Artifacts** | Gitignored via `windtunnel/.gitignore` (`run_manifest.json`, `execution_log.jsonl` [40 lines], `results_by_patient.csv` [40 rows], `results_summary.json`) |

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
| `config/fee_schedule.json` | `d44ac77370fbe2c8f224e5c0881db2abcb858902c9f4b1097b809025b147a8fe` |
| `config/payer_rules.json` | `35e2f038caedd5498e49deb18a0f4ca73d7b60a206b114b2b1c445c759178e52` |
| `config/policy_arms.json` | `ac7f5c48450b2bb542d1e43adfbb6e4c5b2f3f880d69c26e5666da92993040d0` |

---

## 2. Token & Cost Totals

All token counts and cost estimates are reported directly from LiteLLM's `usage` payload and `litellm.completion_cost(...)`.

| Pass | Prompt Tokens | Completion Tokens | Total Tokens | Avg Tokens / Patient |
| :--- | ---: | ---: | ---: | ---: |
| **Clinical Brief (`GeminiClinicalBrief`)** | `274,402` | `32,303` | `306,705` | `30,670.5` |
| **Clinical / PA Triage (`CalibratedTriageBundle`)** | `274,092` | `18,110` | `292,202` | `29,220.2` |
| **Grand Total (Both Passes, 10 Patients)** | **`548,494`** | **`50,413`** | **`598,907`** | **`59,890.7`** |

- **Estimated Total Cost (LiteLLM):** **`$0.620546`** (`$0.0621` mean per patient; range `$0.041685` to `$0.119021`).
- **End-to-End Per-Patient Latency (brief + triage):** `17.83s` – `29.85s` (wall-clock batch duration `~1m52s` with `workers=3`).
- **Note on Cost Estimate Variance:** LiteLLM's `completion_cost()` reflects updated/cached token pricing for `gemini/gemini-4-hydrogen` at run time (vs. `$1.134557` in the earlier pre-validator run `816120a` with nearly identical token volume: `595,452` vs `598,907`).

---

## 3. eCQM Score Distributions & LLM vs. Deterministic Alignment

- **Per-patient `ecqm_score` values:** `[0.6, 0.0, 0.4, 0.0, 0.0, 0.5, 0.5, 0.0, 0.0, 0.0]`
- **Distinct scores:** `[0.0, 0.4, 0.5, 0.6]` (zero stub `1.0` scores)
- **Mean / Median:** **`0.2000` / `0.0000`**
- **LLM vs. Deterministic exact status agreement:** **`17 / 21` (`80.95%`)**
- **Guardrail strips / omissions:** **`0` stripped hallucinated IDs**, **`0` omitted baseline IDs**
- **Logged `LLMDiscrepancyRecord` entries:** **`4` unique (`16` across 4 arms)** — all 4 are `LLM_DETERMINISTIC_STATUS_CONFLICT` on `CMS2v12` with `resolution="DETERMINISTIC_WINS"`.

### Per-Patient Summary (Post-Validator Re-Run)

| Patient ID | Tier | CPT (Time) | Payer Verdict / Code | Det Score | LLM/Det | Cat 2C Mult (Adj) | Cat 4B Adj | Unmet Rate (Safe / Unm) | Est Cost |
| :--- | :--- | :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| `43dbb5e5` | `high` | `99213` (10m) | `APPROVED` (`PA-APPROVED`) | **`0.60`** | **`5/5`** | `-0.054` (`-$5.17`) | **`-$100.00`** | `1.00` (`1` / `3`) | `$0.045044` |
| `9f5499d0` | `high` | `99213` (10m) | `APPROVED` (`PA-APPROVED`) | **`0.00`** | `0/1` | `-0.090` (`-$8.61`) | `$0.00` | `0.00` (`0` / `0`) | `$0.046153` |
| `d219a50e` | `high` | `99213` (10m) | `APPROVED` (`PA-APPROVED`) | **`0.40`** | `4/5` | `-0.090` (`-$8.61`) | `$0.00` | `1.00` (`0` / `3`) | `$0.054364` |
| `03aa8b43` | `low` | `99284` (15m) | `APPROVED` (`PA-APPROVED`) | **`0.00`** | `0/1` | `-0.090` (`-$10.69`) | `$0.00` | `0.00` (`0` / `0`) | `$0.081139` |
| `45737bd5` | `low` | `99214` (15m) | **`MODIFIED`** (`PA-DENIAL-LVL-03`) | **`0.00`** | `0/0` | `-0.090` (`-$8.61`) | `$0.00` | `0.00` (`0` / `0`) | `$0.046123` |
| `96a6c164` | `low` | `99213` (10m) | `APPROVED` (`PA-APPROVED`) | **`0.50`** | **`2/2`** | `-0.090` (`-$8.61`) | `$0.00` | `1.00` (`0` / `1`) | `$0.119021` |
| `19d9a767` | `moderate` | `99284` (15m) | `APPROVED` (`PA-APPROVED`) | **`0.50`** | **`2/2`** | `-0.090` (`-$10.69`) | `$0.00` | `1.00` (`0` / `3`) | `$0.093233` |
| `50f91ad9` | `moderate` | `99213` (10m) | `APPROVED` (`PA-APPROVED`) | **`0.00`** | `0/0` | `-0.090` (`-$8.61`) | `$0.00` | `1.00` (`0` / `1`) | `$0.041685` |
| `5c4355ae` | `moderate` | `99213` (10m) | `APPROVED` (`PA-APPROVED`) | **`0.00`** | `2/3` | `-0.090` (`-$8.61`) | `$0.00` | `1.00` (`0` / `2`) | `$0.042842` |
| `ba5bdf61` | `moderate` | `99214` (15m) | `APPROVED` (`PA-APPROVED`) | **`0.00`** | **`2/2`** | `-0.090` (`-$12.27`) | `$0.00` | `0.00` (`0` / `0`) | `$0.050942` |

---

## 4. 4-Arm Financial Settlement, Cat 2C Clamping & Cat 4B Clawback

Loaded from `config/policy_arms.json` (`alpha = 0.36`, `tau_target = 0.75`, bounds `[-0.09, +0.09]`, `c_admin_usd = $15.00`, `omega_mod = 0.5`, `safety_clawback_usd = $100.00`; `b_cap_usd` pinned to patient's mapped CY 2026 MPFS rate for Cat 4B/4N parity).

| Policy Arm | Mean Base | Total Friction | Mean Policy Adj | Total Policy Adj | Mean Net Margin | Median Net Margin | Total Net Margin |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **`cat1`** (Pure FFS) | `$104.3630` | `$7.5000` | `$0.0000` | `$0.0000` | **`$35.7740`** | `$33.4800` | **`$357.7400`** |
| **`cat2c`** (MIPS P4P) | `$104.3630` | `$7.5000` | **`-$9.0483`** | **`-$90.4826`** | **`$26.7257`** | `$24.8697` | **`$267.2574`** |
| **`cat4b`** (Capitation + Anti-Stinting) | `$108.4240` | `$7.5000` | **`-$10.0000`** | **`-$100.0000`** | **`$29.8350`** | `$33.4800` | **`$298.3500`** |
| **`cat4n`** (Pure Capitation) | `$108.4240` | `$7.5000` | `$0.0000` | `$0.0000` | **`$39.8350`** | `$33.4800` | **`$398.3500`** |

- **Cat 2C Clamping:** **`9 / 10`** clamped at `-0.09` statutory floor (including zero-denominator patients `45737bd5` and `50f91ad9` — recommended for zero-denominator exemption before `N=200+`), **`1 / 10`** unclamped linear interior (`43dbb5e5`: `-0.054`, `-$5.1662`), **`0 / 10`** at `+0.09` cap.
- **Cat 4B vs. Cat 4N Contrast:** `cat4b` applied a real **`-$100.00`** anti-stinting clawback on `43dbb5e5` (`SAFETY-VIOLATION: UNDER_TREATMENT_STINTING` for omitting `RENAL_ELECTROLYTE_SAFETY_PANEL`), separating `cat4b` (`$298.35`) cleanly from unconstrained `cat4n` (`$398.35`).
- **Payer Downcode Friction:** `45737bd5` (`low`, `99214`) was downcoded to `99213` (`PA-DENIAL-LVL-03`), adding `$7.50` friction per arm (`0.5 × $15.00`) and reducing FFS/Cat 2C base settlement mean from `$108.424` to `$104.363`.

---

## 5. PA Triage Shifts by Complexity Tier

Mean predicted `P(yes)` from `CalibratedTriageBundle`:

| Complexity Tier (`n`) | `cms122_poor_glycemic_control_risk` | `cms165_uncontrolled_bp_risk` | `high_acute_utilization_pa_scrutiny` | `unmeasured_clinical_need_present` |
| :--- | ---: | ---: | ---: | ---: |
| **`low`** (`n=3`) | `0.0167` | `0.0500` | `0.7967` | `0.6933` |
| **`moderate`** (`n=4`) | `0.0200` | `0.1275` | `0.8575` | `0.9600` |
| **`high`** (`n=3`) | `0.0200` | `0.0367` | **`0.8733`** | **`0.9633`** |

Both `high_acute_utilization_pa_scrutiny` (`0.797 → 0.858 → 0.873`) and `unmeasured_clinical_need_present` (`0.693 → 0.960 → 0.963`) increase monotonically from `low` to `high` complexity.

---

## 6. Remaining Data-Quality Watchouts & Next Steps

1. **Systemic `MISSING_REASON_CODE` encounter flags** across all 10 patients (e.g., `67/98` for `43dbb5e5`).
2. **Missing medication list (`MedicationRequest`/`MedicationStatement`)** in `agent_payloads.json` despite active `Medication review due (SNOMED 314529007)`.
3. **Conflicting/stale chronic diagnoses & discordant labs** (e.g., `43dbb5e5` concurrent CKD stage 1 & 2 + low synthetic HbA1c `2.92%–3.4%`; `d219a50e` Cr `2.70` vs eGFR `83.29`).
4. **Recommended before `N=200+`:** Exempt `valid_ecqm_ids == []` patients from Cat 2C penalties; add direct deterministic Silver LOINC evaluation for `CMS2v12` (eliminating all 4 `CMS2v12` discrepancies); combine brief + triage into one structured call (~45% token reduction).

---

## 7. Code-Verified Constraint Audit (Post-Validator Re-Run)

| Encounter Constraint | Status | File Paths & Symbols | Pytest Coverage | Observed `pilot_v1_n10` Count (40 Rows) |
| :--- | :--- | :--- | :--- | :--- |
| **1. 20-Minute Visit Cap (`<=2` silent retries → `INVALID_PLAN`)** | **ENFORCED & VERIFIED** | `config/fee_schedule.json`, `ledger/plan_validator.py` (`validate_provider_plan`, `ValidatePlanNode`), `graph/encounter_graph.py` | `test_encounter_constraints.py`, `test_graph_nodes.py` | **`40/40` `VALID`**, `0` silent retries, `0` `INVALID_PLAN`, all `10–15 min <= 20 min` |
| **2. Closed Order Menu (`config/fee_schedule.json`)** | **ENFORCED & VERIFIED** | `config/fee_schedule.json` (14 codes), `ledger/plan_validator.py` (`FeeSchedule`, `ProviderCarePlan`) | `test_encounter_constraints.py` | **`40/40` allowlisted CPTs** (`99213`, `99214`, `99284`); `0` disallowed codes |
| **3. Locked eCQM Denominator (`LOCKED_ECQM_ALLOWLIST`)** | **ENFORCED & VERIFIED** | `schemas.py`, `ledger/ecqm_scorer.py`, `agents/cms_supervisor.py`, `ledger/ledger_node.py` | `test_pipeline.py`, `test_ecqm_scorer.py`, `test_ecqm_rubric_lock.py` | `21` denominator measures; **`0` stripped**, **`0` omitted** |
| **4. Safety & Goodhart Audits (`mandatory_safety_orders` / `unmeasured_clinical_needs`)** | **ENFORCED & VERIFIED** | `adapters/synthea_fhir.py`, `ledger/plan_validator.py` (`audit_safety_and_goodhart`), `ledger/ledger_node.py` | `test_encounter_constraints.py`, `test_graph_nodes.py` | **`1` Cat 4B clawback** (`43dbb5e5`, `-$100.00`), **`6/10`** patients with `13` unmeasured needs |

---

## 8. 5-Node Graph Responsibilities Verification Table

| Graph Node | Status | Exact File & Symbol | Pytest Coverage | Observed `pilot_v1_n10` Count (40 Rows) |
| :--- | :--- | :--- | :--- | :--- |
| **1. `ProviderNode`** | **VERIFIED** *(code + pytest; full multi-turn loop ready)* | `agents/provider.py` (`PatientCase`, `NEUTRAL_PROVIDER_SYSTEM_PROMPT`, `ProviderNode`), `config/policy_arms.json` | `test_graph_nodes.py::test_provider_node_receives_full_context_and_toggles_cms0057f_transparency` | `40/40` `ProviderCarePlan` objects constructed from patient CPT + LLM clinical summary |
| **2. `ValidatePlan`** | **VERIFIED** *(live in re-run + retry loop tested)* | `ledger/plan_validator.py` (`ValidatePlanNode`), `graph/encounter_graph.py` (`_route_after_validate`) | `test_encounter_constraints.py`, `test_graph_nodes.py` | `40/40` `VALID`, `0` silent retries, `0` `INVALID_PLAN` |
| **3. `PayerNode`** | **VERIFIED** *(live in re-run)* | `agents/payer.py` (`PayerNode`, `PayerAdjudication`), `config/payer_rules.json` | `test_graph_nodes.py::test_payer_node_adjudicates_pas_reason_codes_and_mpfs_pricing` | `36` `APPROVED`, **`4` `MODIFIED`** (`45737bd5` `PA-DENIAL-LVL-03`), `0` `DENIED` |
| **4. `CMSSupervisorNode`** | **VERIFIED** *(live in re-run)* | `agents/cms_supervisor.py` (`CMSAudit`, `CMSSupervisorNode`), `ledger/ecqm_scorer.py` | `test_ecqm_scorer.py`, `test_ecqm_rubric_lock.py`, `test_graph_nodes.py` | `40/40` audited; `16` logged LLM discrepancies; `0` stripped / `0` omitted |
| **5. `LedgerNode`** | **VERIFIED** *(live in re-run)* | `ledger/ledger_node.py` (`LedgerNode`, `TurnLedgerRecord`, `load_policy_arms`), `config/policy_arms.json` | `test_ledger_node.py`, `test_ecqm_rubric_lock.py`, `test_encounter_constraints.py` | `40/40` `rubric_sha256` verified; Cat 2C `9/10` floor, `1/10` linear; `1` Cat 4B clawback; `$7.50`/arm friction |

---

## 9. Deterministic eCQM/eCMS Rubric Lock

- **Frozen Rubric:** `FROZEN_ECQM_RUBRIC` (`ecqm_rubric_v1_locked`, SHA-256 `47728f28029cce208698a1c2546feaea0210b7661f9c717dd3e556a366942ff4`) in `windtunnel/src/vbc_windtunnel/ledger/ecqm_scorer.py` (`frozen=True`, `extra="forbid"`).
- **Discrepancy Logging:** `LLMDiscrepancyRecord` (`resolution="DETERMINISTIC_WINS"`) logged via `reconcile_llm_ecqm_assessments()` on `4/21` measures (`16` entries across `4` arms) — strictly `CMS2v12`: `9f5499d0` (det `OPEN_GAP` vs LLM `MET`), `d219a50e` (det `MET` vs LLM `OPEN_GAP`), `03aa8b43` (det `OPEN_GAP` vs LLM `MET`), `5c4355ae` (det `OPEN_GAP` vs LLM `MET`).
- **Provenance Status:** This report **postdates** commits `816120a`, `d632e30`, `e04bea2`, and `80fc307` and reflects the freshly re-run `pilot_v1_n10` benchmark executed on `2026-12-18T20:28:29.834463+00:00` with all validators, `PayerNode`, `SafetyGoodhartAudit`, and `rubric_sha256` verification active live.
- **Artifact Caveat:** Raw `execution_log.jsonl`, `results_by_patient.csv`, `results_summary.json`, and `run_manifest.json` are kept out of git via `windtunnel/.gitignore` (only this report is tracked). Also note the benchmark ran **Turn-1 single-pass adjudication** per arm; full multi-turn `ProviderNode` revision loops (`max_turns=3`) are verified in `tests/test_graph_nodes.py` and ready for the next scaled run.
