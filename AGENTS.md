# Workspace Rules for VBC Wind Tunnel

- Active codebase lives strictly inside `windtunnel/`. Ignore `archive/poc_v1/`.
- Architectural source of truth: `architecture_design.md` (v2.2 outpatient primary care, 20-minute visit cap).
- Execution boundary: Run all Python scripts and pytest suites via `docker compose -f windtunnel/docker-compose.yml run --rm windtunnel ...`.
- Reproducibility: Never hardcode patient data or fees in Python; load from `windtunnel/data/` and `windtunnel/config/`.
- Artifacts: Scratch runs go to `windtunnel/runs/` (gitignored). Official reproducible runs go to `windtunnel/experiments/<run_id>/` with separate `run_manifest.json`, `execution_log.jsonl`, `results_by_patient.csv`, and `results_summary.json`.
