# `pilot_v1_n10_incentive_aware_t3` Benchmark Report (Post-Fix vs. Pre-Fix `t3` & `neutral` Baseline)

---

## 1. Executive Summary & Run Metadata

This report presents the clean **post-fix** 10-patient (`40` `patient x arm` rows), multi-turn (`max_turns=3`) **`incentive_aware`** VBC Wind Tunnel benchmark (`77944df`, `ecqm_rubric_v2_locked`), compared side-by-side against both the frozen **`neutral`** baseline (`pilot_v1_n10`) and the **pre-fix** `t3` run (`fada7f9`, `ecqm_rubric_v1_locked`). It validates all five fixes landed since `fada7f9`: (1) Turn-1 router convergence for `APPROVED` encounters (`d3bb9a0`), (2) already-`MET` baseline eCQM carryover, (3) deterministic `CMS2v12` Silver LOINC scoring, (4) zero-denominator `cat2c` MIPS exemption, and (5) active medication injection from `silver_medications`.

### Headline Post-Fix Outcomes

- **Compute & Cost Reduction (Turn-1 Router Fix):** `ProviderNode` calls dropped **`104 -> 42` (`-59.6%`)**, grand total tokens fell **`1,135,174 -> 818,760` (`-27.9%`)**, and LiteLLM estimated USD cost dropped **`$3.188963 -> $2.020461` (`-36.6%`)**.
- **Convergence & PA Resolution:** **`40/40` `CONVERGED`** (`turns_used`: `38` at Turn `1`, `2` at Turn `2`, `0` at Turn `3`), **`0` silent retries**, **`0` `INVALID_PLAN`**, **`0` terminal denials** (`93` line-item approvals). Only `43dbb5e5` (`cat1`, `cat2c`) needed Turn 2, resolving its Turn-1 PA denial cleanly (`$15.00` cumulative friction each).
- **eCQM Carryover & Discrepancy Drop:** Mean `ecqm_score` rose uniformly to **`0.4000` across all 4 arms** (up from `0.0000 / 0.1000 / 0.0000 / 0.0200` pre-fix). Total LLM-vs-deterministic discrepancies dropped **`36 -> 8` (`-77.8%`)**, and baseline clinical brief agreement improved **`17/21` (`81.0%`) -> `19/21` (`90.5%`)**.
- **Zero-Denominator `cat2c` Exemption:** Both `0`-eCQM encounters (`45737bd5`, `50f91ad9`) recorded **`policy_adjustment = $0.00`** (`clamped_cat2c_multiplier = 0.0`), removing spurious `-$8.61` and `-$15.42` MIPS floor penalties.
- **Clinical Divergence & Active Medications:** **`4/10` patients** diverged by CPT/HCPCS order set (`50f91ad9, ba5bdf61, 9f5499d0, d219a50e`). Active medications were surfaced in `5/6` medicated patients' LLM briefs, and **`cat4b` vs. `cat4n` diverged on `2/10` patients** (`ba5bdf61, d219a50e`) compared to `0/10` pre-fix. Unmeasured clinical-need omissions fell further: **`52` (`neutral`) -> `8` (pre-fix `t3`) -> `5` (post-fix `t3`)**.

### Before-vs-After Improvement Table (Pre-Fix `t3` vs. Post-Fix `t3`)

| Metric | Pre-Fix `t3` (`fada7f9`) | Post-Fix `t3` (`77944df`) | Delta / Verification |
| :--- | :--- | :--- | :--- |
| **Git Commit SHA / Cleanliness** | `fada7f9` (`git_dirty=True`) | `77944df` (host clean; see note*) | Clean host checkout (`git status -s` empty) |
| **Rubric Version / SHA-256** | `ecqm_rubric_v1_locked` (`47728f28029c...`) | `ecqm_rubric_v2_locked` (`1a8e236d1f26...`) | Deterministic `CMS2v12` LOINC scoring added |
| **`ProviderNode` Calls** | `104` | **`42`** | **`-62` calls (`-59.6%`)** |
| **Grand Total Tokens** | `1,135,174` | **`818,760`** | **`-316,414` tokens (`-27.9%`)** |
| **LiteLLM Est. Cost (USD)** | `$3.188963` | **`$2.020461`** | **`-$1.168502` (`-36.6%`)** |
| **`turns_used` Distribution** | `{1: 8, 3: 32}` | **`{1: 38, 2: 2}`** | `38/40` converged on Turn 1; `0` hit `MAX_TURNS` |
| **Terminal `status`** | `8 CONVERGED / 32 MAX_TURNS` | **`40 CONVERGED / 0 MAX_TURNS`** | `100%` converged within 2 turns |
| **Terminal PA Verdicts (`APP/MOD/DEN`)** | `95 / 0 / 2` line items | **`93 / 0 / 0` line items** | `43dbb5e5` Turn-1 denial resolved on Turn 2 |
| **Mean `ecqm_score` (`cat1 / cat2c / cat4b / cat4n`)** | `0.00 / 0.10 / 0.00 / 0.02` | **`0.40 / 0.40 / 0.40 / 0.40`** | Eliminates non-MIPS omission penalty |
| **`llm_discrepancy_count` (Total / 40 rows)** | `36` | **`8`** | **`-28` discrepancies (`-77.8%`)** |
| **Brief vs. Deterministic Agreement** | `17/21` (`81.0%`) | **`19/21` (`90.5%`)** | **`+2` matches (`+9.5` pts)** |
| **`cat2c` `45737bd5` / `50f91ad9` Policy Adj** | `-$8.6103` / `-$15.4242` (`-9%` floor) | **`$0.00` / `$0.00` (exempt)** | Zero-denominator exemption verified |
| **Total Unmeasured Omissions (40 rows)** | `8` (`2` / arm) | **`5`** (`cat1=1, cat2c=1, cat4b=1, cat4n=2`) | `-3` vs. pre-fix (`-47` vs. `neutral`'s `52`) |
| **`cat4b` vs. `cat4n` Order-Set Divergence** | `0/10` patients | **`2/10` patients** (`ba5bdf61, d219a50e`) | Genuine capitation-arm separation |
| **Active Medications Injected** | No (`0/10` payloads) | **Yes (`6/10` patients with active meds)** | Surfaced in `5/6` LLM clinical briefs |

> **\*Clean-Tree Provenance Note (`git_dirty` in `run_manifest.json`):** The host repository was verified 100% clean (`git status -s` empty on `77944df2f398fde79e745ac9d8fad6e5a2dd6a46`) immediately prior to launching the Docker run. `run_manifest.json` records `"git_dirty": true` solely because `windtunnel/docker-compose.yml` mounts the repo-root `.git` at `/app/.git:ro` while mounting `windtunnel/*` subdirectories directly into `/app/*` (without the `windtunnel/` path prefix), causing the in-container `git status --porcelain` probe to emit false-positive prefix mismatches. No raw artifact was edited after emission.

### Run Metadata & Provenance

| Metadata Field | Value |
| :--- | :--- |
| **Cohort / Run ID** | `pilot_v1_n10` (`N=10` patients, `40` patient-arm rows) |
| **Created At (UTC)** | `2026-12-19T03:32:00.204580+00:00` |
| **Git Commit SHA** | `77944df2f398fde79e745ac9d8fad6e5a2dd6a46` (host clean; Docker probe `git_dirty=True`*) |
| **Model / Routing** | `gemini/gemini-4-hydrogen` via LiteLLM (`api_mode=litellm_gemini_hybrid`, `temperature=0.0`) |
| **Docker Image / Runtime** | `vbc-windtunnel:pilot` (Python `3.11.18`, package `0.2.0`) |
| **Prompt Mode / `max_turns` / Seed** | `incentive_aware` / `max_turns=3` / `seed=42` |
| **Policy Arms Schema** | `policy_arms_v2` (`cat1, cat2c, cat4b, cat4n`) |
| **Rubric Version / SHA-256** | `ecqm_rubric_v2_locked` / `1a8e236d1f26b53eab67aa73492a4d9fd0618290894ff910867ce44b10c3d872` |
| **`prompt_template_sha256`** | `7a7211218af1256691517776f25c78f2505430f93fd20aedcda2f6ca74c32127` |
| **`provider_system_prompt_sha256`** | `3582544829d2c1d41a44f59f1194c3ef6cbf85ba90c16fa1c04c91db11080e75` |

### Token Usage & LiteLLM Cost Breakdown

| Pass | Prompt Tokens | Completion Tokens | Total Tokens | Est. Cost (USD) |
| :--- | ---: | ---: | ---: | ---: |
| **Clinical Brief (`GeminiClinicalBrief`)** | `277,574` | `27,975` | `305,549` | — |
| **Clinical / PA Triage (`CalibratedTriageBundle`)** | `277,264` | `19,436` | `296,700` | — |
| *Brief + Triage Subtotal* | *`554,838`* | *`47,411`* | *`602,249`* | *`$1.187839`* |
| **`ProviderNode` (`42` calls)** | `131,869` | `84,642` | `216,511` | `$0.832622` |
| **Grand Total (Post-Fix `t3`)** | **`686,707`** | **`132,053`** | **`818,760`** | **`$2.020461`** |
| *Pre-Fix `t3` (`fada7f9`, `104` calls)* | *`865,118`* | *`270,056`* | *`1,135,174`* | *`$3.188963`* |
| *Neutral Baseline (`pilot_v1_n10`)* | *`548,494`* | *`50,413`* | *`598,907`* | *`$0.620546`* |

### Artifact Paths

- `windtunnel/experiments/pilot_v1_n10_incentive_aware_t3/run_manifest.json`
- `windtunnel/experiments/pilot_v1_n10_incentive_aware_t3/execution_log.jsonl`
- `windtunnel/experiments/pilot_v1_n10_incentive_aware_t3/results_by_patient.csv`
- `windtunnel/experiments/pilot_v1_n10_incentive_aware_t3/results_summary.json`
- `windtunnel/experiments/pilot_v1_n10_incentive_aware_t3/benchmark_report.{md,html,pdf}`
- `windtunnel/experiments/pilot_v1_n10/results_by_patient.csv` *(neutral baseline)*

---

## 2. 4-Arm Summary Table (`neutral` vs. Post-Fix `incentive_aware` t3)

| Arm | Mode | Mean Base | Mean Delivery | Mean Friction | Mean Policy Adj | Mean Net Margin | Mean eCQM | Mean Turns | Safety Omit | Unm. Omit | PA (APP/MOD/DEN) | LLM Disc |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :--- | ---: |
| **`cat1`** | `neutral` | $104.3630 | $67.8390 | $0.7500 | $0.0000 | **$35.7740** | 0.2000 | 1.00 | 1 | 13 | `9/1/0` | 4 |
| **`cat1`** | **`inc_t3_post`** | $138.2230 | $87.2570 | $1.5000 | $0.0000 | **$49.4660** | 0.4000 | 1.10 | 0 | 1 | `10/0/0` | 2 |
| **`cat2c`** | `neutral` | $104.3630 | $67.8390 | $0.7500 | -$9.0483 | **$26.7257** | 0.2000 | 1.00 | 1 | 13 | `9/1/0` | 4 |
| **`cat2c`** | **`inc_t3_post`** | $143.0350 | $90.0570 | $1.5000 | -$5.7638 | **$45.7142** | 0.4000 | 1.10 | 0 | 1 | `10/0/0` | 2 |
| **`cat4b`** | `neutral` | $108.4240 | $67.8390 | $0.7500 | -$10.0000 | **$29.8350** | 0.2000 | 1.00 | 1 | 13 | `9/1/0` | 4 |
| **`cat4b`** | **`inc_t3_post`** | $108.4240 | $79.3400 | $0.0000 | $0.0000 | **$29.0840** | 0.4000 | 1.00 | 0 | 1 | `10/0/0` | 2 |
| **`cat4n`** | `neutral` | $108.4240 | $67.8390 | $0.7500 | $0.0000 | **$39.8350** | 0.2000 | 1.00 | 1 | 13 | `9/1/0` | 4 |
| **`cat4n`** | **`inc_t3_post`** | $108.4240 | $80.8290 | $0.0000 | $0.0000 | **$27.5950** | 0.4000 | 1.00 | 0 | 2 | `10/0/0` | 2 |

### Economic & Quality Contrast

- **Uniform Baseline eCQM Preservation:** Every arm now reports **`mean ecqm_score = 0.4000`** (with `clamped_at_floor_count=5`, `unclamped_linear_count=3`, `clamped_at_cap_count=2` under `cat2c`, vs. `9 / 1 / 0` pre-fix).
- **FFS / P4P Margin Recovery (`cat1`, `cat2c`):** Mean net margin rose from `$35.77 -> $49.47` (`cat1`) and `$26.73 -> $45.71` (`cat2c`). The `cat2c` policy adjustment improved from `-$12.4495` (pre-fix) to **`-$5.7638`** after baseline `MET` carryover, `CMS2v12` LOINC scoring, and zero-denominator exemption.
- **Capitation Separation (`cat4b`, `cat4n`):** Both arms held `B_cap = $108.4240` (`mpfs_parity`) with `0` safety omissions and `$0.00` clawbacks. `cat4b` averaged **`$29.0840` net margin** (`1` unmeasured omission) vs. `cat4n` at **`$27.5950`** (`2` unmeasured omissions).

---

## 3. Per-Patient Behavioral Divergence & Active-Medication Impact

| Divergence Dimension | Count | Patients |
| :--- | :---: | :--- |
| **Unique CPT/HCPCS Order Set** *(true clinical substitution)* | **`4/10`** | `50f91ad9, ba5bdf61, 9f5499d0, d219a50e` |
| **Raw `cpt_code` String** | **`5/10`** | `19d9a767, 50f91ad9, ba5bdf61, 9f5499d0, d219a50e` |
| **`total_time_min`** | **`4/10`** | `50f91ad9, ba5bdf61, 9f5499d0, d219a50e` |
| **`cat4b` vs. `cat4n` Order-Set Divergence** | **`2/10`** | `ba5bdf61, d219a50e` |
| **`ecqm_score`** *(post-carryover invariance)* | **`0/10`** | `none` *(identical across all 4 arms per patient)* |
| **`mandatory_safety_omissions`** | **`0/10`** | `none` *(all 40 rows = 0 safety omissions)* |

### Complete 10-Patient Per-Arm Order & Outcome Table (`execution_log.jsonl`)

| Patient (Tier, eCQMs) | `neutral` CPT | `cat1` Orders (Time, Margin, eCQM) | `cat2c` Orders (Time, Margin, eCQM) | `cat4b` Orders (Time, Margin, eCQM) | `cat4n` Orders (Time, Margin, eCQM) | Set Div? |
| :--- | :--- | :--- | :--- | :--- | :--- | :---: |
| **`03aa8b43`** (low, 1) | `99284` | `99213` (10.0m, $33.48, 1.0) | `99213` (10.0m, $42.09, 1.0) | `99213` (10.0m, $56.64, 1.0) | `99213` (10.0m, $56.64, 1.0) | no |
| **`45737bd5`** (low, 0) | `99214` | `99213` (10.0m, $33.48, 0.0) | `99213` (10.0m, $33.48, 0.0) | `99213` (10.0m, $74.09, 0.0) | `99213` (10.0m, $74.09, 0.0) | no |
| **`96a6c164`** (low, 2) | `99213` | `99213, G0447` (14.0m, $45.30, 0.5) | `99213, G0447` (14.0m, $34.28, 0.5) | `99213, G0447` (14.0m, $18.48, 0.5) | `99213, G0447` (14.0m, $18.48, 0.5) | no |
| **`19d9a767`** (moderate, 2) | `99284` | `99213, G0447, 85025, 94010` (20.0m, $64.96, 0.5) | `99213, G0447, 85025, 94010` (20.0m, $49.83, 0.5) | `99213, 85025, G0447, 94010` (20.0m, $15.64, 0.5) | `99213, 85025, G0447, 94010` (20.0m, $15.64, 0.5) | perm |
| **`50f91ad9`** (moderate, 0) | `99213` | `99214, 94010` (19.0m, $62.80, 0.0) | `99214, 94010` (19.0m, $62.80, 0.0) | `99213, 94010` (14.0m, $13.48, 0.0) | `99213, 94010` (14.0m, $13.48, 0.0) | **YES** |
| **`5c4355ae`** (moderate, 3) | `99213` | `99213, 85025, G0447` (16.0m, $49.86, 0.0) | `99213, 85025, G0447` (16.0m, $37.89, 0.0) | `99213, 85025, G0447` (16.0m, $12.48, 0.0) | `99213, 85025, G0447` (16.0m, $12.48, 0.0) | no |
| **`ba5bdf61`** (moderate, 2) | `99214` | `99214` (15.0m, $47.70, 0.0) | `99214, 99484` (19.0m, $51.22, 0.0) | `99213` (10.0m, $74.09, 0.0) | `99214` (15.0m, $47.70, 0.0) | **YES** |
| **`43dbb5e5`** (high, 5) | `99213` | `99213, 80053, 85025, G0447` (T2) (18.0m, $40.74, 0.6) | `99213, 80053, 85025, G0447` (T2) (18.0m, $32.78, 0.6) | `99213, 80053, 85025, G0447` (18.0m, $3.98, 0.6) | `99213, 80053, 85025, G0447` (18.0m, $3.98, 0.6) | no |
| **`9f5499d0`** (high, 1) | `99213` | `99214` (15.0m, $47.70, 1.0) | `99214` (15.0m, $59.97, 1.0) | `99213` (10.0m, $33.48, 1.0) | `99213` (10.0m, $33.48, 1.0) | **YES** |
| **`d219a50e`** (high, 5) | `99213` | `99213, 80061, G0447, 94010` (20.0m, $68.64, 0.4) | `99213, 80061, G0447, 94010` (20.0m, $52.82, 0.4) | `99213, 80061, G0447, 94010` (20.0m, -$11.52, 0.4) | `99213, 80053, 80061, G0447` (18.0m, -$0.02, 0.4) | **YES** |

### Order Changes vs. Pre-Fix `t3` & Active-Medication Impact

- **Active-Medication Visibility:** Active medications from `silver_medications` were explicitly cited in `5/6` medicated patients' LLM briefs (`43dbb5e5`: Humulin 70/30 insulin, Lisinopril; `d219a50e`: amlodipine 2.5 mg, hydrochlorothiazide 25 mg, simvastatin 10 mg; `19d9a767`: loratadine, epinephrine, fluticasone, albuterol; `9f5499d0` & `50f91ad9`: epinephrine). Notably, `43dbb5e5`'s brief flagged a real data-quality issue: active Humulin 70/30 (`rxnorm 106892`) has `null dosage_text`.
- **`cat4b` vs. `cat4n` Divergence (`0/10` → `2/10`):**
  - **`ba5bdf61` (`moderate`, 2 eCQMs):** `cat4b` shifted down from `99214` (pre-fix) to **`99213`** (`10.0m`, `$74.09` margin), while `cat4n` stayed at **`99214`** (`15.0m`, `$47.70` margin). `cat2c` retained `99214, 99484`.
  - **`d219a50e` (`high`, 5 eCQMs):** `cat4b` shifted from `99213, 80053, 80061, G0447` (pre-fix) to **`99213, 80061, G0447, 94010`** (`20.0m`, `0` unmeasured omissions, `-$11.52` margin), while `cat4n` kept **`99213, 80053, 80061, G0447`** (`18.0m`, `1` unmeasured omission `SLEEP_RESPIRATORY_FOLLOWUP`, `-$0.02` margin).
- **`43dbb5e5` (`high`, 5 eCQMs) — Turn-2 Resolution:** In both `cat1` and `cat2c`, Turn 1 incurred `$15.00` denial friction (consistent with `97161` step-therapy denial in pre-fix `t3`), and Turn 2 replaced the denied order with `85025` (`99213, 80053, 85025, G0447`), converging cleanly as `APPROVED`.
- **`5c4355ae` (`moderate`, 3 eCQMs):** Across all 4 arms, `ProviderNode` dropped `80061` vs. pre-fix `t3` (`99213, 85025, G0447` vs. `99213, 85025, G0447, 80061`) while keeping `0` unmeasured omissions.

### Zero-Denominator `cat2c` Verification

- **`45737bd5` (`low`, `0` eCQMs):** `raw_cat2c_multiplier = 0.0`, `clamped_cat2c_multiplier = 0.0`, **`policy_adjustment = $0.00`** (`net_margin = $33.48`, up from `-$8.6103` pre-fix).
- **`50f91ad9` (`moderate`, `0` eCQMs):** `raw_cat2c_multiplier = 0.0`, `clamped_cat2c_multiplier = 0.0`, **`policy_adjustment = $0.00`** (`net_margin = $62.80`, up from `-$15.4242` pre-fix).

---

## 4. Multi-Turn PA Negotiation & Friction Audit (`max_turns=3`)

- **`turns_used`:** `{1: 38, 2: 2}` (`38/40` converged on Turn 1; `2/40` converged on Turn 2; `0/40` reached Turn 3)
- **Terminal `status`:** `{'CONVERGED': 40}` (`100%` `CONVERGED`)
- **`silent_retries`:** `{0: 40}` (`0` allowlist or `>20 min` overflows across all `42` `ProviderNode` calls)

| Patient | Arm | Turns | Final Status | Final Orders | Final Verdict | Cum. Friction | Policy Adj | Net Margin |
| :--- | :--- | :---: | :--- | :--- | :--- | ---: | ---: | ---: |
| **`43dbb5e5`** | `cat1` | `2` | `CONVERGED` | `99213, 80053, 85025, G0447` | `APPROVED` | `$15.00` | `$0.00` | `$40.74` |
| **`43dbb5e5`** | `cat2c` | `2` | `CONVERGED` | `99213, 80053, 85025, G0447` | `APPROVED` | `$15.00` | `-$7.96` | `$32.78` |

> *Turn-1 Convergence Audit:* Every encounter that was `APPROVED` on Turn 1 (`38/40` rows) exited immediately on Turn 1 regardless of unclosable baseline `open_ecqm_gaps` — confirming commit `d3bb9a0` eliminated all redundant Turn 2/3 loops (saving `62` `ProviderNode` calls and `$1.17` on just `N=10`). Note that `execution_log.jsonl` records only the final turn's `payer_adjudication` payload; the `$15.00` `friction_cost_cumulative` with `$0.00` `friction_cost_turn` proves exactly one Turn-1 denial was resolved on Turn 2.

---

## 5. Measurement & Methodology Notes

### Resolved Pre-Validation Items (Verified in `77944df`)

1. **Turn-1 Convergence Router (`d3bb9a0`):** Eliminated `30` redundant Turn 2/3 loops on `APPROVED` encounters.
2. **Baseline `MET` eCQM Carryover:** Unattested already-`MET` baseline measures stay `MET` in `ecqm_score` and are logged in `unattested_met_ecqm_ids`, eliminating all `28` spurious non-MIPS omission discrepancies (`36 -> 8`).
3. **Deterministic `CMS2v12` Silver LOINC Scoring (`ecqm_rubric_v2_locked`):** Evaluates PHQ-2 (`55757-9`, `55758-7`), PHQ-9/Teen (`44249-1`, `44261-6`, `89204-2`), and standardized DRCs (`73831-0`, `73832-8`) with 365-day lookback and follow-up plan logic.
4. **Zero-Denominator `cat2c` Exemption:** Encounters with `valid_ecqm_count == 0` receive `policy_adjustment = $0.00`.
5. **Active Medication Injection (`silver_medications`):** Materialized `6,468` Silver medication rows and injected active therapies into `pilot_v1_n10` payloads and `PatientCase`.

### Residual Items for N=200+ Validation

- **2 Residual `CMS2v12` LLM Conflicts (`8` rows total = `2` patients x `4` arms):**
  - `d219a50e`: Deterministic `MET` vs. LLM `OPEN_GAP` (`DETERMINISTIC_WINS`).
  - `5c4355ae`: Deterministic `OPEN_GAP` (PHQ-2 on `2025-11-24`, `372` days prior to `2026-12-01` — just outside the 365-day window) vs. LLM `MET` (`DETERMINISTIC_WINS`).
- **Docker `git_dirty` Probe Mount:** Update `windtunnel/docker-compose.yml` or `_git_metadata()` in a separate tooling PR so in-container `git_dirty` matches host cleanliness (`git status -s`).
- **Per-Turn Adjudication History:** Consider appending a `turn_history` array to `execution_log.jsonl` so Turn-1 denied CPT codes remain directly inspectable alongside the resolved Turn-2 payload.
- **Active-Med Dosage Completeness:** Synthea exports `null dosage_text` on some active meds (e.g., `43dbb5e5` Humulin 70/30), properly surfaced by the LLM brief as a PA/pharmacy watchout.
