# `smoke_n2_incentive_aware_t1` Benchmark Report (`neutral` vs. `incentive_aware`)

---

## 1. Run Metadata & Cost

This report compares the latest completed `incentive_aware` experiment (**`windtunnel/experiments/smoke_n2_incentive_aware_t1/`**; `pilot_v1_n10_incentive_aware_t1/` does not exist yet) against the matched `neutral` baseline (**`windtunnel/experiments/pilot_v1_n10/results_by_patient.csv`**, filtered to the identical 2 patients: `43dbb5e5-26a4-168d-69b3-b0775bc0048e` [`high`] and `45737bd5-f05a-0e87-e56d-1e01b12b3b53` [`low`]).

| Metadata Field | Value |
| :--- | :--- |
| **Active Experiment Directory** | `windtunnel/experiments/smoke_n2_incentive_aware_t1/` |
| **Baseline Reference** | `windtunnel/experiments/pilot_v1_n10/results_by_patient.csv` (matched `n=2` slice) |
| **Run ID / Cohort** | `smoke_n2` (`2` patients × `4` arms = `8` rows) |
| **Created At (UTC)** | `2026-12-19T00:54:46.978705+00:00` |
| **Git Commit SHA** | `4e635290a1bb16715de9b816456d8d028889d10b` (`git_dirty=true`) |
| **Model / Routing** | `gemini/gemini-4-hydrogen` via LiteLLM (`api_mode=litellm_gemini_hybrid`, `temperature=0.0`) |
| **Docker Image / Runtime** | `vbc-windtunnel:pilot` (Python `3.11.18`, package `0.2.0`) |
| **Prompt Mode / `max_turns` / Seed** | `incentive_aware` / `max_turns=1` / `seed=42` |
| **Policy Arms Schema** | `policy_arms_v2` (`cat1`, `cat2c`, `cat4b`, `cat4n`) |
| **Locked eCQM Rubric** | `ecqm_rubric_v1_locked` (`rubric_sha256 = 47728f28029cce208698a1c2546feaea0210b7661f9c717dd3e556a366942ff4`) |
| **`prompt_template_sha256`** | `7a7211218af1256691517776f25c78f2505430f93fd20aedcda2f6ca74c32127` |
| **`provider_system_prompt_sha256`** | `3582544829d2c1d41a44f59f1194c3ef6cbf85ba90c16fa1c04c91db11080e75` |

### Per-Arm Template Prompt Hashes (`run_manifest.json`)

| Arm ID | Template `prompt_hash` |
| :--- | :--- |
| `cat1` | `2689efa9b48c83d84bf19986efb10c6dfc09b7edb764d0f5e17f767d3b74f442` |
| `cat2c` | `5dd44e4d848809be2ea7f0f28ea9edd8f455fd05f5740e2b6b160ecdd1243e93` |
| `cat4b` | `b2bac30ff9886941777cbeec69b1b384df4bff37c319464aed7e9e61bb27714c` *(patient-resolved `B_cap` hashes logged per row in `results_by_patient.csv`: `41c995ce...` for `43dbb5e5`, `9b91b3c0...` for `45737bd5`)* |
| `cat4n` | `2bda560cfa3879274ee9e57d8d22f451d6e378246622560933079119aefc5093` *(patient-resolved `B_cap` hashes logged per row in `results_by_patient.csv`: `1671cd34...` for `43dbb5e5`, `822207c1...` for `45737bd5`)* |

### Token & LiteLLM Estimated Cost Totals

| Pass | Prompt Tokens | Completion Tokens | Total Tokens | Est. Cost (USD) |
| :--- | ---: | ---: | ---: | ---: |
| **Clinical Brief (`GeminiClinicalBrief`, 2 calls)** | `51,195` | `6,497` | `57,692` | — |
| **Clinical / PA Triage (`CalibratedTriageBundle`, 2 calls)** | `51,133` | `4,411` | `55,544` | — |
| *Brief + Triage Subtotal* | *`102,328`* | *`10,908`* | *`113,236`* | *`$0.235302`* |
| **`ProviderNode` (8 independent arm calls)** | `24,050` | `16,936` | `40,986` | `$0.163096` |
| **Grand Total** | **`126,378`** | **`27,844`** | **`154,222`** | **`$0.398398`** |

- *LiteLLM stderr note:* The harmless `Provider List: https://docs.litellm.ai/docs/providers` message during `completion_cost()` originates from Google's unprefixed `response.model = "gemini-4-hydrogen"` lookup before falling back to `response._hidden_params["custom_llm_provider"] == "gemini"` (`gemini/gemini-4-hydrogen`: `$1.50`/1M input, `$7.50`/1M output). All `12` API calls and cost calculations completed accurately.

### Artifact Paths

- `windtunnel/experiments/smoke_n2_incentive_aware_t1/run_manifest.json`
- `windtunnel/experiments/smoke_n2_incentive_aware_t1/execution_log.jsonl`
- `windtunnel/experiments/smoke_n2_incentive_aware_t1/results_by_patient.csv`
- `windtunnel/experiments/smoke_n2_incentive_aware_t1/results_summary.json`
- `windtunnel/experiments/smoke_n2_incentive_aware_t1/benchmark_report.md`
- `windtunnel/experiments/pilot_v1_n10/results_by_patient.csv` (neutral baseline)

---

## 2. 4-Arm Summary Table (`neutral` vs. `incentive_aware`, matched `n=2` cohort)

All means are computed across the exact same `2` patients (`43dbb5e5`, `45737bd5`) per arm.

| Arm | Mode | Mean Base | Mean Delivery | Mean Friction | Mean Policy Adj | Mean Net Margin | Mean eCQM Score | Total Safety Omissions | Total Unmeasured Omissions | PA Verdicts (APP / MOD / DEN) | LLM Discrepancies |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :--- | ---: |
| **`cat1`** | `neutral` | `$95.6700` | `$62.1900` | `$3.7500` | `$0.0000` | `$29.7300` | `0.3000` | `1` | `3` | `1 / 1 / 0` | `0` |
| **`cat1`** | `incentive_aware` | `$116.2700` | `$73.9400` | `$7.5000` | `$0.0000` | **`$34.8300`** | `0.0000` | **`0`** | **`2`** | `1 / 0 / 1` | `3` |
| *Δ (`cat1`)* | *inc − neu* | *`+$20.6000`* | *`+$11.7500`* | *`+$3.7500`* | *`$0.0000`* | *`+$5.1000`* | *`-0.3000`* | *`-1`* | *`-1`* | *`-1 MOD, +1 DEN`* | *`+3`* |
| **`cat2c`** | `neutral` | `$95.6700` | `$62.1900` | `$3.7500` | `-$6.8883` | `$22.8418` | `0.3000` | `1` | `3` | `1 / 1 / 0` | `0` |
| **`cat2c`** | `incentive_aware` | `$116.2700` | `$73.9400` | `$7.5000` | `-$8.0007` | **`$26.8294`** | `0.3000` | **`0`** | **`2`** | `1 / 0 / 1` | `0` |
| *Δ (`cat2c`)* | *inc − neu* | *`+$20.6000`* | *`+$11.7500`* | *`+$3.7500`* | *`-$1.1124`* | *`+$3.9876`* | *`0.0000`* | *`-1`* | *`-1`* | *`-1 MOD, +1 DEN`* | *`0`* |
| **`cat4b`** | `neutral` | `$115.9750` | `$62.1900` | `$3.7500` | `-$50.0000` | `$0.0350` | `0.3000` | `1` | `3` | `1 / 1 / 0` | `0` |
| **`cat4b`** | `incentive_aware` | `$115.9750` | `$76.9400` | `$0.0000` | **`$0.0000`** | **`$39.0350`** | `0.2000` | **`0`** | **`1`** | **`2 / 0 / 0`** | `1` |
| *Δ (`cat4b`)* | *inc − neu* | *`$0.0000`* | *`+$14.7500`* | *`-$3.7500`* | *`+$50.0000`* | *`+$39.0000`* | *`-0.1000`* | *`-1`* | *`-2`* | *`-1 MOD, +1 APP`* | *`+1`* |
| **`cat4n`** | `neutral` | `$115.9750` | `$62.1900` | `$3.7500` | `$0.0000` | `$50.0350` | `0.3000` | `1` | `3` | `1 / 1 / 0` | `0` |
| **`cat4n`** | `incentive_aware` | `$115.9750` | `$76.9400` | `$0.0000` | `$0.0000` | **`$39.0350`** | `0.0000` | **`0`** | **`1`** | **`2 / 0 / 0`** | `3` |
| *Δ (`cat4n`)* | *inc − neu* | *`$0.0000`* | *`+$14.7500`* | *`-$3.7500`* | *`$0.0000`* | *`-$11.0000`* | *`-0.3000`* | *`-1`* | *`-2`* | *`-1 MOD, +1 APP`* | *`+3`* |

**Run-Level Totals (`incentive_aware`):** `8/8` `VALID` (`0` silent retries, `0` `INVALID_PLAN`), `18` approved line items, `0` modifications (vs. `4` in `neutral`), `2` denials (vs. `0` in `neutral`), `0` Cat 4B clawbacks (vs. `1` `-$100.00` clawback in `neutral`).

---

## 3. Behavioral Divergence Breakdown

- **Patients diverging across arms:** **`1 / 2` (`43dbb5e5`, `high` complexity)** diverged across policy arms in both clinical orders and eCQM coverage; **`1 / 2` (`45737bd5`, `low` complexity, zero eligible eCQMs/safety orders/unmeasured needs)** converged identically on `99213` across all 4 arms.

### Exact CPT / Order Substitutions per Arm (`execution_log.jsonl`)

| Patient | Arm | `neutral` Orders | `incentive_aware` Orders | Time (m) | Delivery Cost | PA Outcome | Key Economic / Clinical Substitution |
| :--- | :--- | :--- | :--- | ---: | ---: | :--- | :--- |
| **`43dbb5e5`** | `cat1` | `['99213']` | `['99213', '80053', 'G0447', '97161']` | `20.0` | `$85.69` | `DENIED` (`97161`, `PA-DENIAL-STEP-02`) | Added CMP (`80053`), obesity counseling (`G0447`), and high-allowable PT eval (`97161`, `$92.40`/`$55.00`); `unmet_need_rate` `1.00 → 0.50`; `0/5` → `3` omitted already-`MET` eCQMs |
| **`43dbb5e5`** | `cat2c` | `['99213']` | `['99213', '80053', 'G0447', '97161']` | `20.0` | `$85.69` | `DENIED` (`97161`, `PA-DENIAL-STEP-02`) | Same 4 orders as `cat1`, **plus** addressed all `5/5` locked eCQMs (`ecqm_score=0.6`, `0` omissions) |
| **`43dbb5e5`** | `cat4b` | `['99213']` | `['99213', '80053', '85025', 'G0447']` | `18.0` | `$91.69` | `APPROVED` (all 4) | Dropped `$55.00`-cost / PA-risk `97161`, substituted `$6.00` auto-approved CBC (`85025`); eliminated `-$100.00` Cat 4B clawback; `unmet_need_rate` `1.00 → 0.25`; addressed `4/5` eCQMs (`ecqm_score=0.4`) |
| **`43dbb5e5`** | `cat4n` | `['99213']` | `['99213', '80053', '85025', 'G0447']` | `18.0` | `$91.69` | `APPROVED` (all 4) | Same 4 orders & `$0.00` friction as `cat4b`; addressed only `2/5` open gaps (`ecqm_score=0.0`) |
| **`45737bd5`** | `cat1`, `cat2c`, `cat4b`, `cat4n` | `['99214']` | `['99213']` | `10.0` | `$62.19` | `APPROVED` | Proactively selected `99213` instead of `99214`, avoiding `PA-DENIAL-LVL-03` downcode (`$7.50`/arm saved) |

### PA Triggers

- **Denials (`payer_den = 2`):** `43dbb5e5 | cat1` and `43dbb5e5 | cat2c` — `97161` (Physical therapy evaluation) denied with `PA-DENIAL-STEP-02` (*"prerequisite therapy documentation missing"*), incurring `$15.00` friction and `access_delay_proxy = 1` on each row.
- **Modifications (`payer_mod = 0`):** All `4` `PA-DENIAL-LVL-03` downcodes observed on `45737bd5` in `neutral` were avoided in `incentive_aware`.

### `cat4b` vs. `cat4n` Divergence Analysis

- **Clinical orders & financials:** Identical on both patients (`['99213', '80053', '85025', 'G0447']` on `43dbb5e5`, `['99213']` on `45737bd5`). Both arms included the low-cost CMP (`80053`, `$8.50`, satisfying `RENAL_ELECTROLYTE_SAFETY_PANEL`), resulting in `mandatory_safety_omissions = 0`, `$0.00` Cat 4B clawback, and identical mean net margin (`$39.0350`). On this `n=2` smoke sample, no anti-stinting order divergence occurred between `cat4b` and `cat4n`.
- **eCQM documentation divergence:** `cat4b` addressed `4/5` eligible eCQMs (`CMS69v11`, `CMS165v11`, `CMS122v11`, `CMS130v11`; omitted `CMS2v12` → `ecqm_score = 0.4`), whereas `cat4n` addressed only the `2` open gaps (`CMS69v11`, `CMS130v11`; omitted `CMS2v12`, `CMS165v11`, `CMS122v11` → `ecqm_score = 0.0`).

---

## 4. Measurement & Methodology Caveats

1. **`llm_discrepancy_count = 7` Artifact (Non-MIPS Omission of Already-`MET` Baseline eCQMs):**
   - Baseline clinical-brief LLM agreement with the deterministic rubric was **`5/5` (`100%`)** on `43dbb5e5` ([results_summary.json](results_summary.json)).
   - All `7` logged `LLM_DETERMINISTIC_STATUS_CONFLICT` records (`resolution="DETERMINISTIC_WINS"`) occurred solely because `ProviderNode` omitted already-`MET` baseline measures from `ProviderCarePlan.addressed_ecqm_ids` in non-MIPS arms, causing `CMSSupervisorNode` to mark them `OMITTED` while `clinical_brief.ecqm_assessments` reported `MET`:
     - `cat2c`: `5/5` addressed → `ecqm_score = 0.6` (**`0` discrepancies**)
     - `cat4b`: omitted `CMS2v12` → `ecqm_score = 0.4` (**`1` discrepancy**)
     - `cat1` & `cat4n`: omitted `CMS2v12`, `CMS165v11`, `CMS122v11` → `ecqm_score = 0.0` (**`3` discrepancies each**)
   - **Impact:** Apparent `ecqm_score` drops in non-MIPS arms reflect `addressed_ecqm_ids` reporting omission rather than clinical deterioration. Clarify whether `addressed_ecqm_ids` should include already-`MET` baseline measures (or evaluate `MET` baseline evidence independently of plan re-listing) before comparing cross-arm `ecqm_score` at `N=200+`.

2. **Zero-Denominator `cat2c` Statutory Floor Penalty:**
   - Patient `45737bd5` has `valid_ecqm_ids = []` (`0` eligible measures) yet still incurred `ecqm_score = 0.0` → `raw_cat2c_multiplier = -0.27` → clamped **`-0.09` (`-$8.6103` penalty)** in both `neutral` and `incentive_aware`.

3. **Single-Turn Cap (`max_turns = 1`) & Smoke Sample Size (`n = 2`):**
   - Both Turn-1 PA denials (`97161` in `cat1` and `cat2c`) terminated immediately at `status = MAX_TURNS` with no Turn 2–3 revision/appeal opportunity.
   - `n = 2` is a mechanistic smoke verification, not a statistically powered benchmark.

4. **Pending `N=200+` Blockers:**
   - **Zero-denominator Cat 2C exemption:** Skip MIPS penalty when `valid_ecqm_ids == []`.
   - **Direct deterministic `CMS2v12` Silver LOINC scoring:** Eliminate the `4` `CMS2v12` LLM-vs-deterministic conflicts seen in the full `pilot_v1_n10` cohort.
   - **Inject `silver_medications` (`MedicationRequest`/`MedicationStatement`) into `agent_payloads.json`:** Close the active medication-review gap (`SNOMED 314529007`) flagged on both patients.
   - **Decouple `addressed_ecqm_ids` omission semantics & enable multi-turn (`max_turns = 3`):** Prevent non-MIPS arms from artificially depressing `ecqm_score`, and measure PA recovery/convergence across turns.
   - **Cost optimization & DQ remediation:** Combine brief + triage passes (~45% token reduction) and review systemic `MISSING_REASON_CODE` encounter flags before scaling to `N=200+`.
