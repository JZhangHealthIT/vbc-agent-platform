# VBC Wind Tunnel

A reproducible, Dockerized multi-agent policy simulator for outpatient Value-Based Care (`CMS-0057-F` Prior Authorization & HCP-LAN Cat 1 / 2C / 4B / 4N payment contracts).

- **Engineering & Data Architecture:** [`TECHNICAL_SPEC.md`](TECHNICAL_SPEC.md)
- **Policy Methodology & Math (v2.2):** [`../architecture_design.md`](../architecture_design.md)

---

## Prerequisites

- Docker & Docker Compose v2 (no local Python environment required)
- An LLM API key configured in `windtunnel/.env` (for LiteLLM routing, e.g., `GEMINI_API_KEY`, `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`) **or** a local model server (e.g., Ollama reachable via `http://host.docker.internal:11434`)

---

## Quick Start

Run all commands from the repository root (`vbc-agent-platform/`). Everything executes inside the pinned `vbc-windtunnel:pilot` container so results are reproducible anywhere—no Antigravity or host Python setup required.

### 1. Build the Container Image

```bash
docker compose -f windtunnel/docker-compose.yml build
```

### 2. Configure Model Credentials (Optional for Offline Tests)

Create `windtunnel/.env` (gitignored) with the provider key(s) you plan to route through LiteLLM:

```bash
cat <<'EOF' > windtunnel/.env
# Example: set whichever provider(s) you use with LiteLLM
GEMINI_API_KEY=your-key-here
# OLLAMA_API_BASE=http://host.docker.internal:11434
EOF
```

### 3. Run the Test Suite

```bash
docker compose -f windtunnel/docker-compose.yml run --rm windtunnel pytest tests/
```

### 4. Run Pipeline & Simulation Commands

All CLI entrypoints and scripts execute through the same one-command Docker boundary:

```bash
# Generic execution pattern
docker compose -f windtunnel/docker-compose.yml run --rm windtunnel python -m vbc_windtunnel.cli --help

# Planned Medallion & Experiment workflow (see TECHNICAL_SPEC.md)
# 1) Bronze -> Silver (FHIR R4 / source adapters -> canonical Parquet)
docker compose -f windtunnel/docker-compose.yml run --rm windtunnel python -m vbc_windtunnel.cli ingest --source synthea_fhir_r4

# 2) Silver -> Gold (Deterministic MD5-seeded stratified DuckDB sampling)
docker compose -f windtunnel/docker-compose.yml run --rm windtunnel python -m vbc_windtunnel.cli sample --spec config/cohort_spec.yaml

# 3) Run scratch simulation (writes to gitignored windtunnel/runs/<run_id>/)
docker compose -f windtunnel/docker-compose.yml run --rm windtunnel python -m vbc_windtunnel.cli run --cohort <cohort_id> --arms cat1,cat2c,cat4b,cat4n --out runs/<run_id>

# 4) Run official tracked experiment (writes 4 separate artifacts to windtunnel/experiments/<run_id>/)
docker compose -f windtunnel/docker-compose.yml run --rm windtunnel python -m vbc_windtunnel.cli run --cohort <cohort_id> --arms cat1,cat2c,cat4b,cat4n --out experiments/<run_id>
```

---

## Directory Layout

| Path | Purpose |
| :--- | :--- |
| `src/vbc_windtunnel/` | Core package (LangGraph orchestration, Pydantic v2 schemas, LiteLLM router, source adapters, DuckDB sampler, deterministic P&L ledger) |
| `config/` | Fee schedules, Payer PA rules, HCP-LAN arm parameters, cohort specs, and YAML field/terminology crosswalks (`config/mappings/`) |
| `data/raw/<source>/` | **Bronze** — immutable raw inputs (Synthea FHIR R4 JSON today; CSV/Excel/SQL/X12 later) |
| `data/canonical/` | **Silver** — FHIR-aligned, Pydantic-validated canonical Parquet tables |
| `data/cohorts/<cohort_id>/` | **Gold** — frozen cohort Parquet + `cohort_manifest.json` |
| `runs/` | Local scratch runs (gitignored) |
| `experiments/<run_id>/` | Official GitHub-tracked runs (`run_manifest.json`, `execution_log.jsonl`, `results_by_patient.csv`, `results_summary.json`) |
| `tests/` | Automated pytest suite |

---

## Reproducibility Guarantee

Every official experiment under `windtunnel/experiments/<run_id>/` records four separate files—`run_manifest.json` (Git SHA, Docker tag, seed, input SHA-256 hashes), `execution_log.jsonl` (turn-by-turn agent trace), `results_by_patient.csv`, and `results_summary.json`—enabling independent verification with a single `docker compose` command.
