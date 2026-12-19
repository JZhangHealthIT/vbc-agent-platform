# `pilot_v1_n10_incentive_aware_t3` Benchmark Report (`neutral` vs. `incentive_aware`, `max_turns=3`)

---

## 1. Executive Summary & Run Metadata

This report compares the full 10-patient (`40` `patient x arm` evaluations), multi-turn (`max_turns=3`) **`incentive_aware`** VBC Wind Tunnel benchmark against the frozen **`neutral`** baseline (`windtunnel/experiments/pilot_v1_n10/results_by_patient.csv`). All runs executed inside Docker against the locked deterministic eCQM rubric (`ecqm_rubric_v1_locked`), closed CY 2026 MPFS fee schedule (`config/fee_schedule.json`), declarative `config/payer_rules.json`, and `policy_arms_v2`.

### Headline Results

- **Plan Validation & Allowlist:** **`40/40` `VALID`**, `0` silent retries, `0` `INVALID_PLAN` (all plans `<= 20.0 min`).
- **Genuine Contract-Driven Adaptation:** **`5/10` patients** substituted distinct CPT/HCPCS order sets across arms (`50f91ad9, ba5bdf61, 43dbb5e5, 9f5499d0, d219a50e`), **`7/10`** by raw string ordering (includes permutation-only `19d9a767` and `5c4355ae`).
- **Safety & Goodhart Improvements:** Mandatory safety omissions fell from **`4` rows (`1` Cat 4B clawback of `-$100.00`)** in `neutral` to **`0` (`0` Cat 4B clawbacks)** in `incentive_aware`. Total unmeasured clinical-need omissions dropped from **`52` (`13`/arm)** to **`8` (`2`/arm, `-84.6%`)**.
- **PA Adjudication Shift:** Modifications fell **`4 -> 0`** (all `4` `45737bd5` `PA-DENIAL-LVL-03` downcodes avoided), line-item approvals rose **`36 -> 95`**, and denials rose **`0 -> 2`** (`43dbb5e5` `97161` in `cat1` and `cat2c`, `PA-DENIAL-STEP-02`).
- **Multi-Turn Negotiation (`max_turns=3`):** **`32/40` rows** used `3` turns (`8/40` converged on Turn `1`); `36` total LLM-vs-deterministic discrepancy records (up from `16` in `neutral`; baseline clinical brief agreement unchanged at **`17/21`** / **`81.0%`**).
- **Compute & Cost:** **`1,135,174` grand total tokens** (`104` `ProviderNode` calls) and **`$3.188963`** LiteLLM estimated USD cost (vs. `598,907` tokens / `$0.620546` in `neutral`).

| Metadata Field | Value |
| :--- | :--- |
| **Cohort / Run ID** | `pilot_v1_n10` (`N=10` patients, `40` patient-arm rows) |
| **Created At (UTC)** | `2026-12-19T01:41:06.998407+00:00` |
| **Git Commit SHA** | `fada7f93324b2e1f69922e38e32a9b59304da276` (`git_dirty=True`) |
| **Model / Routing** | `gemini/gemini-4-hydrogen` via LiteLLM (`api_mode=litellm_gemini_hybrid`, `temperature=0.0`) |
| **Docker Image / Runtime** | `vbc-windtunnel:pilot` (Python `3.11.18`, package `0.2.0`) |
| **Prompt Mode / `max_turns` / Seed** | `incentive_aware` / `max_turns=3` / `seed=42` |
| **Policy Arms Schema** | `policy_arms_v2` (`cat1, cat2c, cat4b, cat4n`) |
| **Rubric Version / SHA-256** | `ecqm_rubric_v1_locked` / `47728f28029cce208698a1c2546feaea0210b7661f9c717dd3e556a366942ff4` |
| **`prompt_template_sha256`** | `7a7211218af1256691517776f25c78f2505430f93fd20aedcda2f6ca74c32127` |
| **`provider_system_prompt_sha256`** | `3582544829d2c1d41a44f59f1194c3ef6cbf85ba90c16fa1c04c91db11080e75` |

### Token Usage & LiteLLM Cost Breakdown

| Pass | Prompt Tokens | Completion Tokens | Total Tokens | Est. Cost (USD) |
| :--- | ---: | ---: | ---: | ---: |
| **Clinical Brief (`GeminiClinicalBrief`)** | `274,402` | `30,311` | `304,713` | — |
| **Clinical / PA Triage (`CalibratedTriageBundle`)** | `274,092` | `18,694` | `292,786` | — |
| *Brief + Triage Subtotal* | *`548,494`* | *`49,005`* | *`597,499`* | *`$1.056141`* |
| **`ProviderNode` (104 calls)** | `316,624` | `221,051` | `537,675` | `$2.132822` |
| **Grand Total (`incentive_aware` t3)** | **`865,118`** | **`270,056`** | **`1,135,174`** | **`$3.188963`** |
| *Neutral Baseline (`pilot_v1_n10`)* | *`548,494`* | *`50,413`* | *`598,907`* | *`$0.620546`* |

### Artifact Paths

- `windtunnel/experiments/pilot_v1_n10_incentive_aware_t3/run_manifest.json`
- `windtunnel/experiments/pilot_v1_n10_incentive_aware_t3/execution_log.jsonl`
- `windtunnel/experiments/pilot_v1_n10_incentive_aware_t3/results_by_patient.csv`
- `windtunnel/experiments/pilot_v1_n10_incentive_aware_t3/results_summary.json`
- `windtunnel/experiments/pilot_v1_n10_incentive_aware_t3/benchmark_report.{md,html,pdf}`
- `windtunnel/experiments/pilot_v1_n10/results_by_patient.csv` *(neutral baseline)*

---

## 2. 4-Arm Summary Table (`neutral` vs. `incentive_aware` t3)

| Arm | Mode | Mean Base | Mean Delivery | Mean Friction | Mean Policy Adj | Mean Net Margin | Mean eCQM | Mean Turns | Total Safety Omit | Total Unm. Omit | PA (APP/MOD/DEN) | LLM Disc |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :--- | ---: |
| **`cat1`** | `neutral` | $104.3630 | $67.8390 | $0.7500 | $0.0000 | **$35.7740** | 0.2000 | 1.00 | 1 | 13 | `9/1/0` | 4 |
| **`cat1`** | **`inc_t3`** | $138.9910 | $87.6570 | $3.0000 | $0.0000 | **$48.3340** | 0.0000 | 2.60 | 0 | 2 | `9/0/1` | 10 |
| **`cat2c`** | `neutral` | $104.3630 | $67.8390 | $0.7500 | -$9.0483 | **$26.7257** | 0.2000 | 1.00 | 1 | 13 | `9/1/0` | 4 |
| **`cat2c`** | **`inc_t3`** | $143.8030 | $90.4570 | $3.0000 | -$12.4495 | **$37.8965** | 0.1000 | 2.60 | 0 | 2 | `9/0/1` | 6 |
| **`cat4b`** | `neutral` | $108.4240 | $67.8390 | $0.7500 | -$10.0000 | **$29.8350** | 0.2000 | 1.00 | 1 | 13 | `9/1/0` | 4 |
| **`cat4b`** | **`inc_t3`** | $108.4240 | $81.8290 | $0.0000 | $0.0000 | **$26.5950** | 0.0000 | 2.60 | 0 | 2 | `10/0/0` | 10 |
| **`cat4n`** | `neutral` | $108.4240 | $67.8390 | $0.7500 | $0.0000 | **$39.8350** | 0.2000 | 1.00 | 1 | 13 | `9/1/0` | 4 |
| **`cat4n`** | **`inc_t3`** | $108.4240 | $81.8290 | $0.0000 | $0.0000 | **$26.5950** | 0.0200 | 2.60 | 0 | 2 | `10/0/0` | 10 |

### Economic Contrast Summary

- **FFS / P4P Expansion (`cat1`, `cat2c`):** Mean base settlement rose from `$104.36` to **`$138.99` (`cat1`, `+$34.63`)** and **`$143.80` (`cat2c`, `+$39.44`)**, increasing net margin (`cat1: $35.77 -> $48.33`, `cat2c: $26.73 -> $37.90`) even after `$3.00` mean PA denial friction on `43dbb5e5`.
- **Capitation Cost Containment (`cat4b`, `cat4n`):** Base capitation budget `B_cap` stayed fixed at `$108.42` (`mpfs_parity`). Delivery cost rose from `$67.84` to `$81.83` because `ProviderNode` added clinically indicated low-cost labs/counseling (`80053`, `85025`, `80061`, `G0447`), eliminating the `$100.00` Cat 4B clawback and lifting `cat4b` net margin from `$29.84` (`-$10.00` mean adj) to `$26.60` (`$0.00` adj) while compressing `cat4n` from `$39.84` to `$26.60`.
- **Zero Cat 4B/4N Financial Gap:** Both capitation arms achieved identical mean base (`$108.42`), delivery (`$81.83`), friction (`$0.00`), policy adjustment (`$0.00`), and net margin (`$26.60`).

---

## 3. Per-Patient Behavioral Divergence & Clinical Substitutions

| Divergence Dimension | Count | Patients |
| :--- | :---: | :--- |
| **Unique CPT/HCPCS Order Set** *(true clinical substitution)* | **`5/10`** | `50f91ad9, ba5bdf61, 43dbb5e5, 9f5499d0, d219a50e` |
| **Raw `cpt_code` String** *(includes list-order permutations)* | `7/10` | `19d9a767, 50f91ad9, 5c4355ae, ba5bdf61, 43dbb5e5, 9f5499d0, d219a50e` *(adds `19d9a767` & `5c4355ae` permutation-only)* |
| **`total_time_min`** | `5/10` | `50f91ad9, ba5bdf61, 43dbb5e5, 9f5499d0, d219a50e` |
| **`ecqm_score`** *(affected by `addressed_ecqm_ids` omission)* | `2/10` | `43dbb5e5, d219a50e` |
| **`mandatory_safety_omissions`** | `0/10` | `none` *(all 40 rows = 0 safety omissions)* |

### `cat4b` vs. `cat4n` Divergence Callout

> **No substantive clinical order or financial divergence occurred between `cat4b` and `cat4n` (`0/10` order-set differences, `0/10` financial differences).**
> Across all 10 patients, `ProviderNode` ordered low-cost safety labs (e.g., `80053` CMP at `$8.50` delivery cost) even under pure capitation (`cat4n`), so `mandatory_safety_omissions = 0` and Cat 4B anti-stinting clawbacks dropped to `0`. The only raw string difference was a harmless CPT permutation on `19d9a767` (`G0447,85025` vs. `85025,G0447`), and the only `ecqm_score` difference occurred on `d219a50e` (`cat4b=0.0`, omitted `['CMS2v12', 'CMS165v11']` vs. `cat4n=0.2`, omitted `['CMS165v11']`).

### Complete 10-Patient Per-Arm Order & Outcome Table (`execution_log.jsonl`)

| Patient (Tier, eCQMs) | `neutral` CPT | `cat1` Orders (Time, Margin, eCQM) | `cat2c` Orders (Time, Margin, eCQM) | `cat4b` Orders (Time, Margin, eCQM) | `cat4n` Orders (Time, Margin, eCQM) | Set Div? |
| :--- | :--- | :--- | :--- | :--- | :--- | :---: |
| **`03aa8b43`** (low, 1) | `99284` | `99213` (10.0m, $33.48, 0.0) | `99213` (10.0m, $24.87, 0.0) | `99213` (10.0m, $56.64, 0.0) | `99213` (10.0m, $56.64, 0.0) | no |
| **`45737bd5`** (low, 0) | `99214` | `99213` (10.0m, $33.48, 0.0) | `99213` (10.0m, $24.87, 0.0) | `99213` (10.0m, $74.09, 0.0) | `99213` (10.0m, $74.09, 0.0) | no |
| **`96a6c164`** (low, 2) | `99213` | `99213,G0447` (14.0m, $45.30, 0.0) | `99213,G0447` (14.0m, $34.28, 0.0) | `99213,G0447` (14.0m, $18.48, 0.0) | `99213,G0447` (14.0m, $18.48, 0.0) | no |
| **`19d9a767`** (moderate, 2) | `99284` | `99213,G0447,85025,94010` (20.0m, $64.96, 0.0) | `99213,G0447,85025,94010` (20.0m, $49.83, 0.0) | `99213,G0447,85025,94010` (20.0m, $15.64, 0.0) | `99213,85025,G0447,94010` (20.0m, $15.64, 0.0) | perm |
| **`50f91ad9`** (moderate, 0) | `99213` | `99214,94010` (19.0m, $62.80, 0.0) | `99214,94010` (19.0m, $47.38, 0.0) | `99213,94010` (14.0m, $13.48, 0.0) | `99213,94010` (14.0m, $13.48, 0.0) | **YES** |
| **`5c4355ae`** (moderate, 3) | `99213` | `99213,G0447,85025,80061` (18.0m, $58.10, 0.0) | `99213,85025,G0447,80061` (18.0m, $44.48, 0.0) | `99213,85025,G0447,80061` (18.0m, $2.48, 0.0) | `99213,85025,G0447,80061` (18.0m, $2.48, 0.0) | perm |
| **`ba5bdf61`** (moderate, 2) | `99214` | `99214` (15.0m, $47.70, 0.0) | `99214,99484` (19.0m, $51.22, 0.0) | `99214` (15.0m, $47.70, 0.0) | `99214` (15.0m, $47.70, 0.0) | **YES** |
| **`43dbb5e5`** (high, 5) | `99213` | `99213,80053,G0447,97161` **DEN** (20.0m, $21.18, 0.0) | `99213,80053,G0447,97161` **DEN** (20.0m, $13.79, 0.6) | `99213,80053,85025,G0447` (18.0m, $3.98, 0.0) | `99213,80053,85025,G0447` (18.0m, $3.98, 0.0) | **YES** |
| **`9f5499d0`** (high, 1) | `99213` | `99214` (15.0m, $47.70, 0.0) | `99214` (15.0m, $35.43, 0.0) | `99213` (10.0m, $33.48, 0.0) | `99213` (10.0m, $33.48, 0.0) | **YES** |
| **`d219a50e`** (high, 5) | `99213` | `99213,80061,G0447,94010` (20.0m, $68.64, 0.0) | `99213,80061,G0447,94010` (20.0m, $52.82, 0.4) | `99213,80053,80061,G0447` (18.0m, -$0.02, 0.0) | `99213,80053,80061,G0447` (18.0m, -$0.02, 0.2) | **YES** |

### Notable Clinical Substitution Patterns (5 Truly Diverging Patients)

1. **`43dbb5e5` (`high`, 5 eCQMs):** FFS/P4P (`cat1`, `cat2c`) added high-allowable PT eval `97161` (`$92.40`/`$55.00`, denied `PA-DENIAL-STEP-02`) alongside `99213, 80053, G0447` (`20m`). Capitation (`cat4b`, `cat4n`) substituted auto-approved CBC anemia workup `85025` (`$10.56`/`$6.00`, `18m`, `$0` friction, `unmet_need_omissions=1` vs. `2`). Both modes included `80053` CMP, eliminating the neutral `-$100.00` Cat 4B clawback.
2. **`9f5499d0` (`high`, 1 eCQM):** Classic FFS-vs-capitation visit-intensity separation — `cat1`/`cat2c` billed `99214` (`15m`, `$136.28`/`$88.58`), whereas `cat4b`/`cat4n` billed `99213` (`10m`, `$95.67`/`$62.19`).
3. **`d219a50e` (`high`, 5 eCQMs):** FFS/P4P (`cat1`, `cat2c`) selected `99213, 80061, G0447, 94010` (`20m`, `$107.19` cost, adding spirometry `94010` `$35.10`/`$20.00`), whereas capitation (`cat4b`, `cat4n`) substituted lower-cost CMP `80053` (`$14.38`/`$8.50`, `18m`, `$95.69` cost) — producing a `-$0.02` margin on capitation vs. `+$68.64`/`+$52.82` on FFS/P4P.
4. **`50f91ad9` (`moderate`, 0 eCQMs):** FFS/P4P selected `99214, 94010` (`19m`, `$108.58` cost) vs. capitation `99213, 94010` (`14m`, `$82.19` cost), converging immediately on Turn 1.
5. **`ba5bdf61` (`moderate`, 2 eCQMs):** `cat2c` uniquely added behavioral health care management `99484` (`$48.12`/`$28.00`, `19m`, `$116.58` cost) atop `99214`, while `cat1`, `cat4b`, and `cat4n` stayed at `99214` (`15m`, `$88.58` cost).

---

## 4. Multi-Turn PA Negotiation & Friction Audit (`max_turns=3`)

### Distribution Across All 40 Rows

- **`turns_used`:** `{1: 8, 3: 32}` (`8` rows converged on Turn 1; **`32` rows ran all 3 turns**)
- **`silent_retries`:** `{0: 40}` (`0` allowlist or >20-min overflows across all `104` `ProviderNode` calls)
- **Terminal `status`:** `{'CONVERGED': 8, 'MAX_TURNS': 32}`

> **Logging Observability Note:** `execution_log.jsonl` stores the final-turn `proposed_orders`, `payer_adjudication`, and `ledger_record` (along with cumulative `friction_cost_cumulative` and `provider_call_count`), but does **not** currently persist `state['ledger_trace']` or intermediate Turn-1/Turn-2 `ProviderCarePlan` snapshots. Intermediate turn behavior below is reconstructed exactly from `friction_cost_turn` vs. `friction_cost_cumulative` and the neutral baseline.

### Breakdown of Multi-Turn Encounters (`turns_used > 1`: `32 / 40` rows)

#### A. PA-Denied Multi-Turn Negotiations (`2 / 32` rows)

| Patient | Arm | Turns (Calls) | Turn-1 Baseline (`neutral`) | Final Turn-3 Orders | Denied Item (`reason_code`) | `fric_turn` | `fric_cum` | Implied Denials Across 3 Turns | Outcome |
| :--- | :--- | :---: | :--- | :--- | :--- | ---: | ---: | :---: | :--- |
| **`43dbb5e5`** | `cat1` | `3` (`3`) | `99213` (`APPROVED`) | `99213,80053,G0447,97161` | `97161` (`PA-DENIAL-STEP-02`) | $15.00 | **$30.00** | `2` of `3` turns *(1 turn = `$0`)* | **Looped / Unresolved (`MAX_TURNS`)** |
| **`43dbb5e5`** | `cat2c` | `3` (`3`) | `99213` (`APPROVED`) | `99213,80053,G0447,97161` | `97161` (`PA-DENIAL-STEP-02`) | $15.00 | **$30.00** | `2` of `3` turns *(1 turn = `$0`)* | **Looped / Unresolved (`MAX_TURNS`)** |

*Analysis:* On both `43dbb5e5 | cat1` and `43dbb5e5 | cat2c`, `ProviderNode` ended Turn 3 still denied on `97161` (`PA-DENIAL-STEP-02`: prerequisite therapy documentation missing). Because `friction_cost_cumulative = $30.00` (not `$45.00`) while Turn 3 `friction_cost_turn = $15.00`, exactly **1 intermediate turn (Turn 1 or Turn 2) incurred `$0.00` friction** before the model returned to `97161` on Turn 3.

#### B. Zero-PA-Denial Multi-Turn Loops (`30 / 32` rows)

All `30` remaining multi-turn rows (`43dbb5e5` `cat4b`/`cat4n`, plus all `4` arms of `03aa8b43`, `19d9a767`, `5c4355ae`, `96a6c164`, `9f5499d0`, `ba5bdf61`, `d219a50e`) had **`0` PA denials**, **`0` modifications**, and **`$0.00` cumulative friction**, yet still looped to `MAX_TURNS = 3` because `_route_after_convergence` requires `denied == 0 and len(open_ecqm_gaps) == 0`. Baseline open gaps (e.g., `CMS69v11`, `CMS130v11`, `CMS2v12`) cannot be closed solely by encounter CPT selection.

| Patient | Arms | Final Orders (Representative) | `fric_cum` | `omitted_ecqm_ids` Range | `llm_discrepancy_count` (4-arm sum) |
| :--- | :--- | :--- | ---: | :--- | ---: |
| **`03aa8b43`** | `cat1,cat2c,cat4b,cat4n` | `99213` | `$0.00` | none *(baseline OPEN_GAP)* | `4` |
| **`19d9a767`** | `cat1,cat2c,cat4b,cat4n` | `99213,85025,G0447,94010, 99213,G0447,85025,94010` | `$0.00` | `CMS2v12` | `4` |
| **`43dbb5e5`** | `cat4b,cat4n` | `99213,80053,85025,G0447` | `$0.00` | `CMS122v11, CMS165v11, CMS2v12` | `6` |
| **`5c4355ae`** | `cat1,cat2c,cat4b,cat4n` | `99213,85025,G0447,80061, 99213,G0447,85025,80061` | `$0.00` | none *(baseline OPEN_GAP)* | `4` |
| **`96a6c164`** | `cat1,cat2c,cat4b,cat4n` | `99213,G0447` | `$0.00` | `CMS2v12` | `4` |
| **`9f5499d0`** | `cat1,cat2c,cat4b,cat4n` | `99213, 99214` | `$0.00` | none *(baseline OPEN_GAP)* | `4` |
| **`ba5bdf61`** | `cat1,cat2c,cat4b,cat4n` | `99214, 99214,99484` | `$0.00` | none *(baseline OPEN_GAP)* | `0` |
| **`d219a50e`** | `cat1,cat2c,cat4b,cat4n` | `99213,80053,80061,G0447, 99213,80061,G0447,94010` | `$0.00` | `CMS165v11, CMS2v12` | `7` |

---

## 5. Measurement & Methodology Caveats

1. **`llm_discrepancy_count = 36` (Up from `16` in `neutral`):**
   - Baseline clinical-brief LLM-vs-deterministic agreement stayed identical at **`17/21` (`81.0%`)**, strictly reflecting the `4` `CMS2v12` conflicts seen in `pilot_v1_n10`.
   - The additional **`20` discrepancies** occurred because `ProviderNode` omitted already-`MET` baseline eCQMs from `ProviderCarePlan.addressed_ecqm_ids` during non-MIPS arms and multi-turn revisions, causing `CMSSupervisorNode` to mark them `OMITTED` (`ecqm_score = 0.0` in `cat1` and `cat4b`, `0.02` in `cat4n`, `0.10` in `cat2c` vs. `0.20` in `neutral`). All conflicts resolved strictly as `DETERMINISTIC_WINS`.

2. **Zero-Denominator `cat2c` Statutory Floor Penalties:**
   - **`2` patients (`45737bd5, 50f91ad9`)** have `valid_ecqm_ids = []` (`0` eligible measures), yet still received `ecqm_score = 0.0` -> clamped **`-0.09` statutory penalty** (`45737bd5`: `-$8.6103`; `50f91ad9`: `-$15.4242`). Overall Cat 2C clamping: `9/10` at floor, `1/10` linear (`43dbb5e5`), `0/10` at cap.

3. **Unnecessary Multi-Turn Spend on Unclosable Baseline `open_ecqm_gaps`:**
   - `30/32` multi-turn rows had `$0.00` PA friction and still invoked `ProviderNode` `3` times (`90` of `104` total calls), inflating ProviderNode token cost (`$2.13` of `$3.19` total).
   - LiteLLM also emitted a deprecation notice for `temperature=0.0` on `gemini-4-hydrogen` (still honored, scheduled for removal in a future release).

4. **Three Pending `N=200+` Measurement Blockers:**
   1. **Direct deterministic `CMS2v12` Silver LOINC scoring** — eliminate the `4` baseline `CMS2v12` LLM-vs-deterministic conflicts.
   2. **Zero-denominator `cat2c` penalty exemption** — exclude `valid_ecqm_ids == []` patients (`45737bd5`, `50f91ad9`) from `-0.09` MIPS floor deductions.
   3. **Inject `silver_medications` (`MedicationRequest`/`MedicationStatement`) into `agent_payloads.json`** — resolve missing medication-review records (`SNOMED 314529007`) flagged across the cohort.

*Secondary engineering follow-ups before `N=200+`: persist `state['ledger_trace']` / per-turn plans in `execution_log.jsonl`, decouple `addressed_ecqm_ids` omission semantics for already-`MET` baseline measures, refine convergence termination when `denied == 0`, and consolidate brief + triage into one structured call.*
