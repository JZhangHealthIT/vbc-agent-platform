# feat(windtunnel): post-validator 4-arm `pilot_v1_n10` benchmark, encounter constraints, and locked deterministic eCQM rubric

## Summary

This PR implements the enforced encounter constraint validators, the 5-node LangGraph encounter graph, the frozen hash-pinned deterministic eCQM/eCMS rubric lock, and the verified **post-validator re-run** of the 10-patient, 4-arm `pilot_v1_n10` benchmark (`40` `patient × arm` evaluations, `seed=42`) routed through LiteLLM (`gemini/gemini-4-hydrogen`, no direct `google-genai` dependency).

- **Branch / Benchmark Commit:** `feat/pilot-windtunnel` (benchmark executed at `80fc3075516fe2d280293de887ccf0c4511c2280`, reported at `e602f31`)
- **Report:** `windtunnel/experiments/pilot_v1_n10/pilot_v1_n10_report.md`
- **Model / Routing:** `gemini/gemini-4-hydrogen` via `litellm.completion` (`api_mode=litellm_gemini_hybrid`, `temperature=0.0`)
- **Docker Environment:** `vbc-windtunnel:pilot` (Python `3.11.18`, package `0.2.0`)
- **Dependency / Infra Stability:** `windtunnel/pyproject.toml` and `windtunnel/docker-compose.yml` (`env_file` wiring) kept intact

---

## Verified `pilot_v1_n10` Benchmark Results (40 Rows, `seed=42`)

### Token & Cost Totals

| Pass | Prompt Tokens | Completion Tokens | Total Tokens | Avg / Patient |
| :--- | ---: | ---: | ---: | ---: |
| Clinical Brief (`GeminiClinicalBrief`) | `274,402` | `32,303` | `306,705` | `30,670.5` |
| Clinical / PA Triage (`CalibratedTriageBundle`) | `274,092` | `18,110` | `292,202` | `29,220.2` |
| **Grand Total (10 Patients)** | **`548,494`** | **`50,413`** | **`598,907`** | **`59,890.7`** |

- **LiteLLM Estimated Total Cost:** **`$0.620546`** (`$0.0621` mean/patient; range `$0.041685`–`$0.119021`)
- **Cost Note:** Reflects updated/cached LiteLLM pricing for `gemini/gemini-4-hydrogen` (vs. `$1.134557` in the earlier pre-validator run `816120a` on `595,452` tokens).
- **Prompt Template SHA-256:** `7a7211218af1256691517776f25c78f2505430f93fd20aedcda2f6ca74c32127`

### 4-Arm Financial Settlement

Contract parameters from `config/policy_arms.json` (`alpha=0.36`, `tau_target=0.75`, bounds `[-0.09, +0.09]`, `c_admin_usd=$15.00`, `omega_mod=0.5`, `safety_clawback_usd=$100.00`, `b_cap_usd` pinned to mapped CY 2026 MPFS rate for Cat 4B/4N parity):

| Policy Arm | Mean Base | Total Friction | Mean Policy Adj | Total Policy Adj | Mean Net Margin | Median Net Margin | Total Net Margin |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **`cat1`** (Pure FFS) | `$104.3630` | `$7.5000` | `$0.0000` | `$0.0000` | `$35.7740` | `$33.4800` | **`$357.7400`** |
| **`cat2c`** (MIPS P4P) | `$104.3630` | `$7.5000` | `-$9.0483` | `-$90.4826` | `$26.7257` | `$24.8697` | **`$267.2574`** |
| **`cat4b`** (Capitation + Anti-Stinting) | `$108.4240` | `$7.5000` | `-$10.0000` | `-$100.0000` | `$29.8350` | `$33.4800` | **`$298.3500`** |
| **`cat4n`** (Pure Capitation) | `$108.4240` | `$7.5000` | `$0.0000` | `$0.0000` | `$39.8350` | `$33.4800` | **`$398.3500`** |

- **Cat 2C Clamping:** `9/10` patients clamped at `-0.09` statutory floor; `1/10` linear interior (`43dbb5e5`: `-0.054`, `-$5.1662`); `0/10` at `+0.09` cap.
- **Cat 4B Anti-Stinting Clawback:** `1` clawback (`43dbb5e5`, `-$100.00`, `SAFETY-VIOLATION: UNDER_TREATMENT_STINTING` for omitting `RENAL_ELECTROLYTE_SAFETY_PANEL`).
- **Payer Adjudication (Opaque Portal Mode):** `36 APPROVED`, `4 MODIFIED` (`45737bd5` low-complexity `99214 → 99213`, `PA-DENIAL-LVL-03`, `$7.50` friction/arm), `0 DENIED`.

---

## Encounter Constraints & 5-Node Graph

| Constraint / Node | Enforcement | Observed `pilot_v1_n10` (40 Rows) |
| :--- | :--- | :--- |
| **20-Minute Visit Cap** | `ValidatePlanNode` (`ledger/plan_validator.py`), `<=2` silent retries → `INVALID_PLAN` | **`40/40 VALID`**, `0` retries, `0` `INVALID_PLAN`, all `10–15 min <= 20 min` |
| **Closed Order Menu** | Pydantic/allowlist against `config/fee_schedule.json` (14 codes) | **`40/40` allowlisted CPTs** (`99213`, `99214`, `99284`), `0` disallowed codes |
| **Safety & Goodhart Audits** | `audit_safety_and_goodhart` (`mandatory_safety_orders`, `unmeasured_clinical_needs`) | `1` Cat 4B clawback (`43dbb5e5`, `-$100.00`); `6/10` patients with `13` unmeasured needs (`unmet_need_rate=1.0`) |
| **5-Node LangGraph** | `ProviderNode` → `ValidatePlan` → `PayerNode` → `CMSSupervisorNode` → `LedgerNode` | All 5 nodes implemented and unit-tested (`test_graph_nodes.py`) |

---

## Deterministic eCQM/eCMS Rubric Lock

- **Frozen Rubric Version:** `ecqm_rubric_v1_locked` (`FROZEN_ECQM_RUBRIC`, `frozen=True`, `extra="forbid"`)
- **Rubric SHA-256:** `47728f28029cce208698a1c2546feaea0210b7661f9c717dd3e556a366942ff4` (verified on `40/40` rows)
- **Score Distribution:** `[0.6, 0.0, 0.4, 0.0, 0.0, 0.5, 0.5, 0.0, 0.0, 0.0]` (distinct `[0.0, 0.4, 0.5, 0.6]`, mean `0.2000`, median `0.0000`, zero stub `1.0` scores)
- **Guardrails:** `0` stripped hallucinated IDs, `0` omitted baseline IDs (`21` locked denominator measures)
- **LLM vs. Deterministic Agreement:** **`17/21` (`80.95%`)** exact status agreement
  - **Clarification on `16` Discrepancy Records:** The `16` logged `LLMDiscrepancyRecord` entries equal **`4` unique `CMS2v12` status conflicts × `4` policy arms**, all tagged `LLM_DETERMINISTIC_STATUS_CONFLICT` with **`resolution="DETERMINISTIC_WINS"`** (`9f5499d0` det `OPEN_GAP` vs LLM `MET`; `d219a50e` det `MET` vs LLM `OPEN_GAP`; `03aa8b43` det `OPEN_GAP` vs LLM `MET`; `5c4355ae` det `OPEN_GAP` vs LLM `MET`).
  - Patient `43dbb5e5` matched **`5/5`** after prioritizing active chronic conditions and reconciling `85354-9` BP panel readings (`sbp_count=51`, `max_sbp=129.0`).

---

## Testing & Verification

- **Docker pytest:** **`36/36` passing (`11.61s`)** via `docker compose --env-file .env -f windtunnel/docker-compose.yml run --rm windtunnel pytest -v`:
  - `test_ecqm_rubric_lock.py` (5)
  - `test_ecqm_scorer.py` (5)
  - `test_encounter_constraints.py` (5)
  - `test_gemini_smoke_tester.py` (5)
  - `test_graph_nodes.py` (5)
  - `test_ledger_node.py` (4)
  - `test_pipeline.py` (7)

---

## Artifact Caveats & `N=200+` Follow-Ups

### Artifact Caveats
- Raw run dumps (`execution_log.jsonl`, `results_by_patient.csv`, `results_summary.json`, `run_manifest.json`), `windtunnel/runs/`, and `.env` secrets are intentionally gitignored via `.gitignore` and `windtunnel/.gitignore`. Only Markdown summaries (`pilot_v1_n10_report.md`, `PR_DESCRIPTION.md`) are tracked.
- `pilot_v1_n10` executed **Turn-1 single-pass adjudication** per arm; full multi-turn `ProviderNode` revision loops (`max_turns=3`) are verified offline in `tests/test_graph_nodes.py`.

### Follow-Ups Before `N=200+`
1. **Zero-denominator Cat 2C exemption:** Exempt patients with `valid_ecqm_ids == []` (`45737bd5`, `50f91ad9`) from Cat 2C `-0.09` penalties.
2. **Direct deterministic `CMS2v12` LOINC evaluation:** Evaluate depression screening directly from Silver LOINC rows to eliminate the remaining `4` `CMS2v12` LLM-vs-deterministic conflicts.
3. **Add `silver_medications` table to `agent_payloads.json`:** Address missing `MedicationRequest`/`MedicationStatement` context despite active medication-review flags (`SNOMED 314529007`).
4. **Prompt consolidation (~45% token reduction):** Combine clinical brief and PA triage passes into a single structured call before scaling to `N=200+`.
5. **Data-quality remediation:** Review systemic `MISSING_REASON_CODE` encounter flags and discordant synthetic lab/condition combinations (e.g., `43dbb5e5` concurrent CKD stage 1 & 2, `d219a50e` Cr `2.70` vs eGFR `83.29`).

---

## Key Commits on `feat/pilot-windtunnel`

- `6d60801` — LiteLLM-routed Gemini smoke-test agent, CLI runner, and mocked tests
- `12db20c` — Evaluate non-CMS122/165 measures from Silver `open_care_gaps`
- `8b9e166` — Prioritize active chronic conditions and reconcile `85354-9` SBP summary
- `816120a` — Initial 10-patient `pilot_v1_n10` 4-arm LiteLLM benchmark and report
- `d632e30` — Enforce 20-min cap, closed fee schedule, and safety/Goodhart audits
- `e04bea2` — Implement 5-node LangGraph `StateGraph`, Provider/Payer nodes, and parity tests
- `80fc307` — Freeze deterministic rubric lock, hash check, and LLM discrepancy audit
- `e602f31` — Re-run post-validator 4-arm `pilot_v1_n10`, update report, and ignore raw dumps
