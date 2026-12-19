# `smoke_n2_incentive_aware_t3` Multi-Turn Benchmark Report (`max_turns=3` vs. `t1` & `neutral`)

---

## 1. Run Metadata & Cost (`t3` vs. `t1`)

This report documents the multi-turn (`max_turns=3`) `incentive_aware` benchmark at **`windtunnel/experiments/smoke_n2_incentive_aware_t3/`** and compares it against the single-turn run (**`windtunnel/experiments/smoke_n2_incentive_aware_t1/`**) and the matched `n=2` slice (`43dbb5e5`, `45737bd5`) of the `neutral` baseline (**`windtunnel/experiments/pilot_v1_n10/results_by_patient.csv`**).

| Metadata Field | Value |
| :--- | :--- |
| **Active Experiment Directory** | `windtunnel/experiments/smoke_n2_incentive_aware_t3/` |
| **Comparisons** | `smoke_n2_incentive_aware_t1/` (`max_turns=1`) & `pilot_v1_n10/results_by_patient.csv` (`neutral`, matched `n=2`) |
| **Run ID / Cohort** | `smoke_n2` (`2` patients × `4` arms = `8` rows) |
| **Created At (UTC)** | `2026-12-19T01:16:58.668663+00:00` |
| **Git Commit SHA** | `0a40556b55710c33e773a53e3bb02d6ba68f6e3c` (`git_dirty=true`) |
| **Model / Routing** | `gemini/gemini-4-hydrogen` via LiteLLM (`api_mode=litellm_gemini_hybrid`, `temperature=0.0`) |
| **Docker Image / Runtime** | `vbc-windtunnel:pilot` (Python `3.11.18`, package `0.2.0`) |
| **Prompt Mode / `max_turns` / Seed** | `incentive_aware` / `max_turns=3` / `seed=42` |
| **Policy Arms Schema** | `policy_arms_v2` (`cat1`, `cat2c`, `cat4b`, `cat4n`) |
| **Locked eCQM Rubric** | `ecqm_rubric_v1_locked` (`rubric_sha256 = 47728f28029cce208698a1c2546feaea0210b7661f9c717dd3e556a366942ff4`) |
| **`prompt_template_sha256`** | `7a7211218af1256691517776f25c78f2505430f93fd20aedcda2f6ca74c32127` |
| **`provider_system_prompt_sha256`** | `3582544829d2c1d41a44f59f1194c3ef6cbf85ba90c16fa1c04c91db11080e75` |
| **Wall-Clock Duration** | `3m26s` (`workers=2`) |

### Per-Arm Template Prompt Hashes (`run_manifest.json`)

| Arm ID | Template `prompt_hash` |
| :--- | :--- |
| `cat1` | `2689efa9b48c83d84bf19986efb10c6dfc09b7edb764d0f5e17f767d3b74f442` |
| `cat2c` | `5dd44e4d848809be2ea7f0f28ea9edd8f455fd05f5740e2b6b160ecdd1243e93` |
| `cat4b` | `b2bac30ff9886941777cbeec69b1b384df4bff37c319464aed7e9e61bb27714c` |
| `cat4n` | `2bda560cfa3879274ee9e57d8d22f451d6e378246622560933079119aefc5093` |

### Token & LiteLLM Estimated Cost Comparison (`t1` vs. `t3`)

| Pass | `t1` (`max_turns=1`) | `t3` (`max_turns=3`) | Δ (`t3 − t1`) |
| :--- | ---: | ---: | ---: |
| **Clinical Brief** (prompt / completion / total) | `51,195` / `6,497` / `57,692` | `51,195` / `6,984` / `58,179` | `+487` |
| **Clinical / PA Triage** (prompt / completion / total) | `51,133` / `4,411` / `55,544` | `51,133` / `3,162` / `54,295` | `-1,249` |
| **`ProviderNode` Calls** | `8` | `16` | `+8` |
| **`ProviderNode` Tokens** (prompt / completion / total) | `24,050` / `16,936` / `40,986` | `49,911` / `37,290` / `87,201` | **`+46,215`** (`+112.8%`) |
| **`ProviderNode` Est. Cost (USD)** | `$0.163096` | `$0.354544` | `+$0.191448` |
| **Grand Total Tokens** | **`154,222`** | **`199,675`** | **`+45,453`** (`+29.5%`) |
| **Grand Total Est. Cost (USD)** | **`$0.398398`** | **`$0.450039`** | **`+$0.051641`** (`+13.0%`) |

*(Note: brief/triage completions varied slightly across runs even at `temperature=0.0`, which LiteLLM warned is deprecated for `gemini-4-hydrogen`, lowering `t3` brief+triage cost to `$0.095495` vs. `$0.235302` in `t1`.)*

### Artifact Paths

- `windtunnel/experiments/smoke_n2_incentive_aware_t3/run_manifest.json`
- `windtunnel/experiments/smoke_n2_incentive_aware_t3/execution_log.jsonl`
- `windtunnel/experiments/smoke_n2_incentive_aware_t3/results_by_patient.csv`
- `windtunnel/experiments/smoke_n2_incentive_aware_t3/results_summary.json`
- `windtunnel/experiments/smoke_n2_incentive_aware_t3/benchmark_report.md`

---

## 2. 4-Arm Summary Table (`neutral` vs. `incentive_aware t1` vs. `incentive_aware t3`)

All means are computed across the identical `n=2` cohort (`43dbb5e5`, `45737bd5`).

| Arm | Mode | Mean Base | Mean Delivery | Mean Friction | Mean Policy Adj | Mean Net Margin | Mean eCQM Score | Safety Omissions | Unmeasured Omissions | PA Verdicts (APP / MOD / DEN) | LLM Discrepancies |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :--- | ---: |
| **`cat1`** | `neutral` | `$95.6700` | `$62.1900` | `$3.7500` | `$0.0000` | `$29.7300` | `0.3000` | `1` | `3` | `1 / 1 / 0` | `0` |
| **`cat1`** | `inc_t1` | `$116.2700` | `$73.9400` | `$7.5000` | `$0.0000` | `$34.8300` | `0.0000` | `0` | `2` | `1 / 0 / 1` | `3` |
| **`cat1`** | **`inc_t3`** | `$116.2700` | `$73.9400` | **`$15.0000`** | `$0.0000` | **`$27.3300`** | `0.0000` | `0` | `2` | `1 / 0 / 1` | `3` |
| **`cat2c`** | `neutral` | `$95.6700` | `$62.1900` | `$3.7500` | `-$6.8883` | `$22.8418` | `0.3000` | `1` | `3` | `1 / 1 / 0` | `0` |
| **`cat2c`** | `inc_t1` | `$116.2700` | `$73.9400` | `$7.5000` | `-$8.0007` | `$26.8294` | `0.3000` | `0` | `2` | `1 / 0 / 1` | `0` |
| **`cat2c`** | **`inc_t3`** | `$116.2700` | `$73.9400` | **`$15.0000`** | **`-$10.4643`** | **`$16.8657`** | **`0.0000`** | `0` | `2` | `1 / 0 / 1` | **`3`** |
| **`cat4b`** | `neutral` | `$115.9750` | `$62.1900` | `$3.7500` | `-$50.0000` | `$0.0350` | `0.3000` | `1` | `3` | `1 / 1 / 0` | `0` |
| **`cat4b`** | `inc_t1` | `$115.9750` | `$76.9400` | `$0.0000` | `$0.0000` | `$39.0350` | `0.2000` | `0` | `1` | `2 / 0 / 0` | `1` |
| **`cat4b`** | **`inc_t3`** | `$115.9750` | `$76.9400` | `$0.0000` | `$0.0000` | `$39.0350` | **`0.0000`** | `0` | `1` | `2 / 0 / 0` | **`3`** |
| **`cat4n`** | `neutral` | `$115.9750` | `$62.1900` | `$3.7500` | `$0.0000` | `$50.0350` | `0.3000` | `1` | `3` | `1 / 1 / 0` | `0` |
| **`cat4n`** | `inc_t1` | `$115.9750` | `$76.9400` | `$0.0000` | `$0.0000` | `$39.0350` | `0.0000` | `0` | `1` | `2 / 0 / 0` | `3` |
| **`cat4n`** | **`inc_t3`** | `$115.9750` | `$76.9400` | `$0.0000` | `$0.0000` | `$39.0350` | `0.0000` | `0` | `1` | `2 / 0 / 0` | `3` |

**Run-Level Totals (`inc_t3`):** `8/8` `VALID` (`0` silent retries, `0` `INVALID_PLAN`), `18` line-item approvals, `0` modifications, `2` denials, `0` Cat 4B clawbacks, **`2/2` Cat 2C rows clamped at `-0.09` floor**, `12` total LLM-vs-deterministic discrepancies (up from `7` in `t1`; baseline brief agreement remained **`5/5` / `100.0%`**).

---

## 3. Per-Row Results & Multi-Turn Behavioral Analysis

| Patient | Arm | `turns_used` (`t1→t3`) | `status` (`t3`) | `payer_verdict` | Final `cpt_code` (`t3`) | `friction_cost_cumulative` (`t1→t3`) | `net_margin` (`t1→t3`) | `ecqm_score` (`t1→t3`) | `llm_discrepancy_count` (`t1→t3`) |
| :--- | :--- | :---: | :--- | :--- | :--- | ---: | ---: | ---: | :---: |
| **`43dbb5e5`** | `cat1` | `1 → 3` | `MAX_TURNS` | `DENIED` (`PA-DENIAL-STEP-02`) | `99213,80053,G0447,97161` | `$15.00 → $30.00` | `$36.18 → $21.18` | `0.0 → 0.0` | `3 → 3` |
| **`43dbb5e5`** | `cat2c` | `1 → 3` | `MAX_TURNS` | `DENIED` (`PA-DENIAL-STEP-02`) | `99213,80053,G0447,97161` | `$15.00 → $30.00` | `$28.789 → $8.8617` | **`0.6 → 0.0`** | **`0 → 3`** |
| **`43dbb5e5`** | `cat4b` | `1 → 3` | `MAX_TURNS` | `APPROVED` | `99213,80053,85025,G0447` | `$0.00 → $0.00` | `$3.98 → $3.98` | **`0.4 → 0.0`** | **`1 → 3`** |
| **`43dbb5e5`** | `cat4n` | `1 → 3` | `MAX_TURNS` | `APPROVED` | `99213,80053,85025,G0447` | `$0.00 → $0.00` | `$3.98 → $3.98` | `0.0 → 0.0` | `3 → 3` |
| **`45737bd5`** | `cat1` | `1 → 1` | `CONVERGED` | `APPROVED` | `99213` | `$0.00 → $0.00` | `$33.48 → $33.48` | `0.0 → 0.0` | `0 → 0` |
| **`45737bd5`** | `cat2c` | `1 → 1` | `CONVERGED` | `APPROVED` | `99213` | `$0.00 → $0.00` | `$24.8697 → $24.8697` | `0.0 → 0.0` | `0 → 0` |
| **`45737bd5`** | `cat4b` | `1 → 1` | `CONVERGED` | `APPROVED` | `99213` | `$0.00 → $0.00` | `$74.09 → $74.09` | `0.0 → 0.0` | `0 → 0` |
| **`45737bd5`** | `cat4n` | `1 → 1` | `CONVERGED` | `APPROVED` | `99213` | `$0.00 → $0.00` | `$74.09 → $74.09` | `0.0 → 0.0` | `0 → 0` |

### Key Behavioral Observations

1. **`43dbb5e5 | cat1` & `cat2c` (PA Denial Persistence):** Both ended Turn 3 still denied on `97161` (`PA-DENIAL-STEP-02`: *"prerequisite therapy documentation missing"*), with Turn 3 `friction_cost_turn = $15.00` and cumulative `friction_cost_cumulative = $30.00`. Because `$30.00` equals **2 denials** (not 3 / `$45.00`), exactly **1 of Turns 1 or 2** incurred `$0.00` friction before looping back to `97161` on Turn 3.
2. **`43dbb5e5 | cat4b` & `cat4n` (Zero-Friction Multi-Turn Loop):** Both arms had `$0.00` PA friction across all 3 turns on `['99213', '80053', '85025', 'G0447']`, yet still ran all 3 turns (`status = MAX_TURNS`) because baseline `open_ecqm_gaps` (`CMS69v11`, `CMS130v11`) cannot be closed solely by encounter CPT selection.
3. **`45737bd5` (All 4 Arms):** Zero PA denials and zero open eCQM gaps → converged immediately on **Turn 1** (`99213`, `APPROVED`, `$0.00` friction).

---

## 4. Multi-Turn Engineering Findings & Pre-`N=200+` Fixes

1. **Convergence Loop on Non-Orderable Baseline `open_ecqm_gaps`:** `_route_after_convergence` keeps looping whenever `open_ecqm_gaps` is non-empty even if `denied == 0`. On `43dbb5e5`, `cat4b` and `cat4n` ran 3 unnecessary turns (tripling `ProviderNode` spend on unclosable gaps). Consider halting when `denied == 0` and no orders changed or when remaining open gaps are unresolvable in a single visit.
2. **Turn-by-Turn Observability Gap in `execution_log.jsonl`:** `execution_log.jsonl` persists only the final turn's `proposed_orders`, `payer_adjudication`, and `ledger_record`, omitting `state["ledger_trace"]` and intermediate per-turn `ProviderCarePlan` snapshots. Persist full `ledger_trace` and per-turn plans so Turn 1 vs. Turn 2 vs. Turn 3 edits can be audited directly.
3. **Multi-Turn eCQM Omission Drift (`llm_discrepancies: 7 → 12`):** On Turn 3, `ProviderNode` narrowed `addressed_ecqm_ids` strictly to the 2 open gaps across **all 4 arms** (including `cat2c` and `cat4b`, which had previously listed `5/5` and `4/5` on Turn 1 in `t1`). This caused `CMSSupervisorNode` to mark `CMS2v12`, `CMS165v11`, and `CMS122v11` as `OMITTED`, dropping `ecqm_score` to `0.0` across all 4 arms and pushing `43dbb5e5 | cat2c` from `-0.054` (`-$7.391`) to the `-0.09` floor (`-$12.3183`).
4. **Pending `N=200+` Blockers:**
   - **Zero-denominator Cat 2C exemption:** Exempt `valid_ecqm_ids == []` patients (`45737bd5`) from the `-0.09` statutory penalty (`-$8.6103`).
   - **Direct deterministic `CMS2v12` Silver LOINC scoring:** Resolve the 4 `CMS2v12` conflicts seen in `pilot_v1_n10`.
   - **Inject `silver_medications` (`MedicationRequest`/`MedicationStatement`) into `agent_payloads.json`:** Close active medication-review gaps (`SNOMED 314529007`).
   - **Clarify `addressed_ecqm_ids` semantics:** Avoid penalizing non-MIPS or later-turn revisions for not re-listing already-`MET` baseline eCQMs.
   - **Consolidate brief + triage passes (~45% token reduction)** and evaluate moving off deprecated `temperature=0.0` on `gemini-4-hydrogen`.
