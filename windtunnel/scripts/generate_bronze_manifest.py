"""
Generate an authoritative provenance manifest (MANIFEST.json + README.md)
for all Bronze raw data artifacts under windtunnel/data/raw/.

Usage:
    python windtunnel/scripts/generate_bronze_manifest.py
"""

from __future__ import annotations

import csv
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

# Source metadata rules matched by relative path / filename pattern
SOURCE_CATALOG = [
    {
        "match": "synthea_fhir_r4",
        "dataset_name": "Synthea Synthetic EHR Cohort (FHIR R4 Bundles)",
        "authority": "MITRE / Synthea (Synthetic Patient Population Simulator)",
        "source_url": "https://synthea.mitre.org/",
        "release_version": "FHIR R4 (USCDI v3-aligned, Massachusetts default cohort)",
        "silver_target": "data/canonical/{patients,conditions,encounters,observations,patient_episodes}.parquet",
        "notes": "112 synthetic patient JSON bundles used for clinical trajectory and cohort sampling (pilot_v1_n10).",
    },
    {
        "match": "mips quality benchmarks",
        "dataset_name": "CMS 2026 MIPS Quality Benchmarks",
        "authority": "Centers for Medicare & Medicaid Services (CMS) — Quality Payment Program (QPP)",
        "source_url": "https://qpp.cms.gov/mips/explore-measures",
        "release_version": "PY 2026",
        "silver_target": "data/canonical/cms/cms_qpp_benchmarks.parquet",
        "notes": "Official decile scoring thresholds for eCQMs including CMS122 (Diabetes) and CMS165 (Hypertension).",
    },
    {
        "match": "pprrvu",
        "dataset_name": "CMS CY 2026 Medicare Physician Fee Schedule (MPFS) RVU File",
        "authority": "Centers for Medicare & Medicaid Services (CMS)",
        "source_url": "https://www.cms.gov/medicare/payment/fee-schedules/physician/pfs-relative-value-files",
        "release_version": "CY 2026 (RVU26D / Oct QPP release)",
        "silver_target": "data/canonical/cms/silver_cms_mpfs.parquet",
        "notes": "National unadjusted RVUs (Work, PE, MP) and CY 2026 Conversion Factor ($33.5675); GPCI = 1.000.",
    },
    {
        "match": "gpci",
        "dataset_name": "CMS CY 2026 Geographic Practice Cost Indices (GPCI)",
        "authority": "Centers for Medicare & Medicaid Services (CMS)",
        "source_url": "https://www.cms.gov/medicare/payment/fee-schedules/physician/pfs-relative-value-files",
        "release_version": "CY 2026",
        "silver_target": "Not materialized (National Unadjusted rates used in pilot_v1_n10)",
        "notes": "Retained in Bronze for future regional sensitivity runs; excluded from baseline simulation.",
    },
    {
        "match": "vsac",
        "dataset_name": "NLM VSAC 2026 Eligible Clinician eCQM Value Sets & Direct Reference Codes",
        "authority": "National Library of Medicine (NLM) — Value Set Authority Center (VSAC)",
        "source_url": "https://vsac.nlm.nih.gov/download/ecqm",
        "release_version": "May 08, 2025 Release (for 2026 Reporting/Performance Period)",
        "silver_target": "data/canonical/vsac/silver_vsac_value_sets.parquet",
        "notes": "Authoritative SNOMED CT, LOINC, CPT, and ICD-10-CM value set OIDs for CMS122 and CMS165.",
    },
]


def resolve_windtunnel_root() -> Path:
    here = Path(__file__).resolve()
    for parent in [here.parent, here.parent.parent, Path.cwd().resolve()]:
        if (parent / "data" / "raw").exists():
            return parent
        if (parent / "windtunnel" / "data" / "raw").exists():
            return parent / "windtunnel"
    raise FileNotFoundError("Could not locate windtunnel/data/raw directory.")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def count_csv_data_rows(path: Path) -> int:
    with path.open("r", encoding="latin-1", errors="replace", newline="") as f:
        reader = csv.reader(f)
        rows = [r for r in reader if any(cell.strip() for cell in r)]
    # Subtract stacked banner/header rows if PPRRVU file
    if "pprrvu" in path.name.lower():
        for idx, r in enumerate(rows[:20]):
            if r and r[0].strip().upper() == "HCPCS":
                return max(0, len(rows) - (idx + 1))
    return max(0, len(rows) - 1)


def classify_file(rel_path: str) -> dict:
    norm = rel_path.lower()
    for entry in SOURCE_CATALOG:
        if entry["match"] in norm:
            return entry
    return {
        "dataset_name": "Unclassified Raw Artifact",
        "authority": "Unknown — update SOURCE_CATALOG in generate_bronze_manifest.py",
        "source_url": "N/A",
        "release_version": "N/A",
        "silver_target": "N/A",
        "notes": "No catalog rule matched this path.",
    }


def main() -> None:
    root = resolve_windtunnel_root()
    raw_dir = root / "data" / "raw"
    generated_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    # Group Synthea JSON bundles as one logical dataset entry to keep the manifest concise
    synthea_dir = raw_dir / "synthea_fhir_r4"
    synthea_files = sorted(synthea_dir.glob("*.json")) if synthea_dir.exists() else []

    entries = []

    if synthea_files:
        total_bytes = sum(p.stat().st_size for p in synthea_files)
        # Deterministic collection hash over sorted (filename, sha256) pairs
        col_hasher = hashlib.sha256()
        for p in synthea_files:
            col_hasher.update(f"{p.name}:{sha256_file(p)}\n".encode("utf-8"))
        meta = classify_file("synthea_fhir_r4")
        entries.append(
            {
                "relative_path": "data/raw/synthea_fhir_r4/*.json",
                "file_count": len(synthea_files),
                "record_count": len(synthea_files),
                "record_unit": "FHIR R4 patient bundles",
                "size_bytes": total_bytes,
                "sha256": col_hasher.hexdigest(),
                "dataset_name": meta["dataset_name"],
                "authority": meta["authority"],
                "source_url": meta["source_url"],
                "release_version": meta["release_version"],
                "silver_target": meta["silver_target"],
                "notes": meta["notes"],
            }
        )

    # Catalog individual non-Synthea files (CMS CSVs, VSAC XLSX, etc.)
    for path in sorted(raw_dir.rglob("*")):
        if not path.is_file():
            continue
        if path.name in {"MANIFEST.json", "README.md"} or path.name.endswith(":Zone.Identifier"):
            continue
        if synthea_dir in path.parents:
            continue

        rel = path.relative_to(root).as_posix()
        meta = classify_file(rel)
        rec_count = count_csv_data_rows(path) if path.suffix.lower() == ".csv" else None

        entries.append(
            {
                "relative_path": rel,
                "file_count": 1,
                "record_count": rec_count,
                "record_unit": "data rows" if rec_count is not None else "file",
                "size_bytes": path.stat().st_size,
                "sha256": sha256_file(path),
                "dataset_name": meta["dataset_name"],
                "authority": meta["authority"],
                "source_url": meta["source_url"],
                "release_version": meta["release_version"],
                "silver_target": meta["silver_target"],
                "notes": meta["notes"],
            }
        )

    manifest = {
        "project": "vbc-agent-platform / windtunnel",
        "layer": "Bronze (data/raw)",
        "generated_at_utc": generated_at,
        "artifact_count": len(entries),
        "artifacts": entries,
    }

    manifest_path = raw_dir / "MANIFEST.json"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    # Build Markdown documentation ready for TECHNICAL_SPEC.md
    md_lines = [
        "# Bronze Layer Data Provenance (`windtunnel/data/raw/`)",
        "",
        f"Auto-generated by `scripts/generate_bronze_manifest.py` at `{generated_at}`.",
        "All Bronze files are immutable authoritative inputs; transformations occur exclusively in Silver (`data/canonical/`) and Gold (`data/reference/`).",
        "",
        "| Dataset | Authority & Source URL | Release | Raw Path | Records | SHA-256 (prefix) | Silver Target |",
        "| :--- | :--- | :--- | :--- | ---: | :--- | :--- |",
    ]
    for e in entries:
        rec_str = f"{e['record_count']:,} {e['record_unit']}" if e["record_count"] is not None else "1 file"
        src_cell = f"{e['authority']}<br>`{e['source_url']}`"
        md_lines.append(
            f"| **{e['dataset_name']}** | {src_cell} | {e['release_version']} | `{e['relative_path']}` | {rec_str} | `{e['sha256'][:12]}...` | `{e['silver_target']}` |"
        )

    md_lines.extend(
        [
            "",
            "## Reproducibility & Governance Notes",
            "- **No Synthetic Overrides:** Clinical quality thresholds, eCQM code sets, and Medicare fee-for-service rates trace strictly to the SHA-256-verified files listed above.",
            "- **Pricing Basis:** National Unadjusted Medicare Rates (`Total RVU × $33.5675`, assuming `GPCI = 1.000`).",
            "- **Gap Handling:** Any clinical code absent from official CMS/NLM artifacts is preserved as `UNMAPPED` rather than imputed.",
            "",
        ]
    )

    readme_path = raw_dir / "README.md"
    readme_path.write_text("\n".join(md_lines), encoding="utf-8")

    print(f"Wrote {manifest_path} ({len(entries)} entries)")
    print(f"Wrote {readme_path}")


if __name__ == "__main__":
    main()