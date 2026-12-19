"""Abstract Bronze-to-Silver data adapter interface and streaming Parquet writer.

Future data adapters (CSV, Excel, SQL, ASC X12 837/278 claims) implement
``BaseDataAdapter`` so all external sources validate through identical Pydantic v2
canonical schemas and materialize deterministic Silver Parquet tables.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections import Counter
import hashlib
from pathlib import Path
import tempfile
from typing import Iterator

import duckdb

from vbc_windtunnel.schemas import (
    CanonicalCondition,
    CanonicalEncounter,
    CanonicalMedication,
    CanonicalObservation,
    CanonicalPatient,
    CanonicalPatientBundle,
    CanonicalPatientEpisode,
    IngestionReport,
)

SILVER_TABLE_SCHEMAS: dict[str, tuple[list[tuple[str, str]], str]] = {
    "patients": (
        [
            ("patient_id", "VARCHAR"),
            ("mrn", "VARCHAR"),
            ("family_name", "VARCHAR"),
            ("given_name", "VARCHAR"),
            ("birth_date", "VARCHAR"),
            ("age_years", "INTEGER"),
            ("administrative_gender", "VARCHAR"),
            ("birth_sex", "VARCHAR"),
            ("race_code", "VARCHAR"),
            ("race_display", "VARCHAR"),
            ("ethnicity_code", "VARCHAR"),
            ("ethnicity_display", "VARCHAR"),
            ("marital_status_code", "VARCHAR"),
            ("preferred_language", "VARCHAR"),
            ("city", "VARCHAR"),
            ("state", "VARCHAR"),
            ("postal_code", "VARCHAR"),
            ("is_deceased", "BOOLEAN"),
            ("deceased_datetime", "VARCHAR"),
            ("qaly", "DOUBLE"),
            ("daly", "DOUBLE"),
            ("source_system", "VARCHAR"),
            ("source_file", "VARCHAR"),
            ("source_record_hash", "VARCHAR"),
            ("data_quality_flags", "VARCHAR[]"),
        ],
        "patient_id ASC",
    ),
    "conditions": (
        [
            ("condition_id", "VARCHAR"),
            ("patient_id", "VARCHAR"),
            ("encounter_id", "VARCHAR"),
            ("clinical_status", "VARCHAR"),
            ("verification_status", "VARCHAR"),
            ("category_code", "VARCHAR"),
            ("code_system", "VARCHAR"),
            ("code", "VARCHAR"),
            ("display", "VARCHAR"),
            ("is_active", "BOOLEAN"),
            ("is_chronic_clinical", "BOOLEAN"),
            ("chronic_domain", "VARCHAR"),
            ("onset_datetime", "VARCHAR"),
            ("abatement_datetime", "VARCHAR"),
            ("recorded_date", "VARCHAR"),
            ("source_system", "VARCHAR"),
            ("source_file", "VARCHAR"),
            ("source_record_hash", "VARCHAR"),
            ("data_quality_flags", "VARCHAR[]"),
        ],
        "patient_id ASC, condition_id ASC",
    ),
    "observations": (
        [
            ("observation_id", "VARCHAR"),
            ("patient_id", "VARCHAR"),
            ("encounter_id", "VARCHAR"),
            ("status", "VARCHAR"),
            ("category_code", "VARCHAR"),
            ("code_system", "VARCHAR"),
            ("code", "VARCHAR"),
            ("display", "VARCHAR"),
            ("effective_datetime", "VARCHAR"),
            ("issued_datetime", "VARCHAR"),
            ("value_type", "VARCHAR"),
            ("value_numeric", "DOUBLE"),
            ("value_unit", "VARCHAR"),
            ("value_code", "VARCHAR"),
            ("value_string", "VARCHAR"),
            ("systolic_bp_mmhg", "DOUBLE"),
            ("diastolic_bp_mmhg", "DOUBLE"),
            ("component_count", "INTEGER"),
            ("source_system", "VARCHAR"),
            ("source_file", "VARCHAR"),
            ("source_record_hash", "VARCHAR"),
            ("data_quality_flags", "VARCHAR[]"),
        ],
        "patient_id ASC, observation_id ASC",
    ),
    "encounters": (
        [
            ("encounter_id", "VARCHAR"),
            ("patient_id", "VARCHAR"),
            ("status", "VARCHAR"),
            ("class_code", "VARCHAR"),
            ("type_system", "VARCHAR"),
            ("type_code", "VARCHAR"),
            ("type_display", "VARCHAR"),
            ("reason_code", "VARCHAR"),
            ("reason_display", "VARCHAR"),
            ("start_datetime", "VARCHAR"),
            ("end_datetime", "VARCHAR"),
            ("duration_minutes", "DOUBLE"),
            ("performer_npi", "VARCHAR"),
            ("performer_display", "VARCHAR"),
            ("organization_display", "VARCHAR"),
            ("location_display", "VARCHAR"),
            ("is_ambulatory", "BOOLEAN"),
            ("source_system", "VARCHAR"),
            ("source_file", "VARCHAR"),
            ("source_record_hash", "VARCHAR"),
            ("data_quality_flags", "VARCHAR[]"),
        ],
        "patient_id ASC, encounter_id ASC",
    ),
    "patient_episodes": (
        [
            ("episode_id", "VARCHAR"),
            ("patient_id", "VARCHAR"),
            ("reference_date", "VARCHAR"),
            ("age_years", "INTEGER"),
            ("administrative_gender", "VARCHAR"),
            ("birth_sex", "VARCHAR"),
            ("state", "VARCHAR"),
            ("is_deceased", "BOOLEAN"),
            ("index_encounter_id", "VARCHAR"),
            ("index_encounter_datetime", "VARCHAR"),
            ("total_encounter_count", "INTEGER"),
            ("ambulatory_encounter_count", "INTEGER"),
            ("ed_or_inpatient_count", "INTEGER"),
            ("active_condition_count", "INTEGER"),
            ("chronic_condition_count", "INTEGER"),
            ("active_chronic_domains", "VARCHAR[]"),
            ("active_condition_codes", "VARCHAR[]"),
            ("active_condition_displays", "VARCHAR[]"),
            ("latest_systolic_bp_mmhg", "DOUBLE"),
            ("latest_diastolic_bp_mmhg", "DOUBLE"),
            ("latest_hba1c_pct", "DOUBLE"),
            ("latest_bmi", "DOUBLE"),
            ("latest_egfr", "DOUBLE"),
            ("latest_phq2_score", "DOUBLE"),
            ("complexity_tier", "VARCHAR"),
            ("valid_ecqm_ids", "VARCHAR[]"),
            ("open_care_gaps", "VARCHAR[]"),
            ("mandatory_safety_orders", "VARCHAR[]"),
            ("unmeasured_clinical_needs", "VARCHAR[]"),
            ("source_system", "VARCHAR"),
            ("source_file", "VARCHAR"),
            ("source_bundle_hash", "VARCHAR"),
            ("data_quality_flags", "VARCHAR[]"),
        ],
        "patient_id ASC",
    ),
    "medications": (
        [
            ("medication_id", "VARCHAR"),
            ("patient_id", "VARCHAR"),
            ("encounter_id", "VARCHAR"),
            ("resource_type", "VARCHAR"),
            ("status", "VARCHAR"),
            ("intent", "VARCHAR"),
            ("rxnorm_code", "VARCHAR"),
            ("code_system", "VARCHAR"),
            ("medication_name", "VARCHAR"),
            ("dosage_text", "VARCHAR"),
            ("authored_datetime", "VARCHAR"),
            ("is_active", "BOOLEAN"),
            ("source_system", "VARCHAR"),
            ("source_file", "VARCHAR"),
            ("source_record_hash", "VARCHAR"),
            ("data_quality_flags", "VARCHAR[]"),
        ],
        "patient_id ASC, medication_id ASC",
    ),
}


def compute_file_sha256(file_path: Path) -> str:
    """Compute hex SHA-256 digest of a file in 64 KiB chunks."""
    digest = hashlib.sha256()
    with file_path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _sql_quote(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


class BaseDataAdapter(ABC):
    """Abstract base contract for Bronze -> Silver canonical source adapters."""

    def __init__(self) -> None:
        self._last_raw_files_scanned: int = 0
        self._last_skipped_files: list[str] = []

    @property
    @abstractmethod
    def source_system(self) -> str:
        """Unique identifier for the upstream data source (e.g. 'synthea_fhir_r4')."""

    @abstractmethod
    def iter_canonical_bundles(self, source_path: Path) -> Iterator[CanonicalPatientBundle]:
        """Lazily yield validated canonical records and episode rollups per patient."""

    def iter_patients(self, source_path: Path) -> Iterator[CanonicalPatient]:
        """Yield validated CanonicalPatient records from raw source."""
        for bundle in self.iter_canonical_bundles(source_path):
            yield bundle.patient

    def iter_conditions(self, source_path: Path) -> Iterator[CanonicalCondition]:
        """Yield validated CanonicalCondition records from raw source."""
        for bundle in self.iter_canonical_bundles(source_path):
            yield from bundle.conditions

    def iter_observations(self, source_path: Path) -> Iterator[CanonicalObservation]:
        """Yield validated CanonicalObservation records from raw source."""
        for bundle in self.iter_canonical_bundles(source_path):
            yield from bundle.observations

    def iter_encounters(self, source_path: Path) -> Iterator[CanonicalEncounter]:
        """Yield validated CanonicalEncounter records from raw source."""
        for bundle in self.iter_canonical_bundles(source_path):
            yield from bundle.encounters

    def iter_medications(self, source_path: Path) -> Iterator[CanonicalMedication]:
        """Yield validated CanonicalMedication records from raw source."""
        for bundle in self.iter_canonical_bundles(source_path):
            yield from bundle.medications

    def iter_episodes(self, source_path: Path) -> Iterator[CanonicalPatientEpisode]:
        """Yield validated CanonicalPatientEpisode records from raw source."""
        for bundle in self.iter_canonical_bundles(source_path):
            yield bundle.episode

    def write_parquet(self, source_path: Path, output_dir: Path) -> IngestionReport:
        """Stream validated canonical models into deterministic Silver Parquet files."""
        source_path = Path(source_path)
        output_dir = Path(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)

        self._last_raw_files_scanned = 0
        self._last_skipped_files = []

        flag_counter: Counter[str] = Counter()
        streamed_counts: dict[str, int] = {table: 0 for table in SILVER_TABLE_SCHEMAS}

        with tempfile.TemporaryDirectory(prefix="vbc_silver_") as tmp_dir:
            tmp_root = Path(tmp_dir)
            ndjson_paths = {
                table: tmp_root / f"{table}.ndjson" for table in SILVER_TABLE_SCHEMAS
            }
            handles = {
                table: path.open("w", encoding="utf-8")
                for table, path in ndjson_paths.items()
            }
            try:
                for bundle in self.iter_canonical_bundles(source_path):
                    handles["patients"].write(bundle.patient.model_dump_json() + "\n")
                    streamed_counts["patients"] += 1
                    flag_counter.update(bundle.patient.data_quality_flags)

                    for condition in bundle.conditions:
                        handles["conditions"].write(condition.model_dump_json() + "\n")
                        streamed_counts["conditions"] += 1
                        flag_counter.update(condition.data_quality_flags)

                    for observation in bundle.observations:
                        handles["observations"].write(observation.model_dump_json() + "\n")
                        streamed_counts["observations"] += 1
                        flag_counter.update(observation.data_quality_flags)

                    for encounter in bundle.encounters:
                        handles["encounters"].write(encounter.model_dump_json() + "\n")
                        streamed_counts["encounters"] += 1
                        flag_counter.update(encounter.data_quality_flags)

                    for medication in bundle.medications:
                        handles["medications"].write(medication.model_dump_json() + "\n")
                        streamed_counts["medications"] += 1
                        flag_counter.update(medication.data_quality_flags)

                    handles["patient_episodes"].write(bundle.episode.model_dump_json() + "\n")
                    streamed_counts["patient_episodes"] += 1
                    flag_counter.update(bundle.episode.data_quality_flags)
            finally:
                for handle in handles.values():
                    handle.close()

            table_paths: dict[str, str] = {}
            verified_counts: dict[str, int] = {}
            sha256_hashes: dict[str, str] = {}

            conn = duckdb.connect(":memory:")
            try:
                for table, (columns, order_by) in SILVER_TABLE_SCHEMAS.items():
                    parquet_path = output_dir / f"{table}.parquet"
                    quoted_parquet = _sql_quote(str(parquet_path))

                    if streamed_counts[table] > 0:
                        col_map_sql = (
                            "{"
                            + ", ".join(
                                f"{_sql_quote(col_name)}: {_sql_quote(col_type)}"
                                for col_name, col_type in columns
                            )
                            + "}"
                        )
                        select_cols = ", ".join(col_name for col_name, _ in columns)
                        quoted_ndjson = _sql_quote(str(ndjson_paths[table]))
                        conn.execute(
                            f"""
                            COPY (
                                SELECT {select_cols}
                                FROM read_json(
                                    {quoted_ndjson},
                                    format = 'newline_delimited',
                                    columns = {col_map_sql}
                                )
                                ORDER BY {order_by}
                            )
                            TO {quoted_parquet} (FORMAT PARQUET, COMPRESSION ZSTD)
                            """
                        )
                    else:
                        ddl_cols = ", ".join(
                            f"{col_name} {col_type}" for col_name, col_type in columns
                        )
                        conn.execute(f"CREATE TEMP TABLE empty_{table} ({ddl_cols})")
                        conn.execute(
                            f"COPY empty_{table} TO {quoted_parquet} (FORMAT PARQUET, COMPRESSION ZSTD)"
                        )

                    row_count_row = conn.execute(
                        f"SELECT COUNT(*) FROM read_parquet({quoted_parquet})"
                    ).fetchone()
                    verified_counts[table] = int(row_count_row[0]) if row_count_row else 0
                    table_paths[table] = str(parquet_path)
                    sha256_hashes[table] = compute_file_sha256(parquet_path)
            finally:
                conn.close()

        return IngestionReport(
            source_system=self.source_system,
            source_path=str(source_path),
            output_dir=str(output_dir),
            raw_files_scanned=self._last_raw_files_scanned,
            skipped_non_patient_files=sorted(self._last_skipped_files),
            patient_count=verified_counts["patients"],
            table_paths=table_paths,
            row_counts=verified_counts,
            sha256_hashes=sha256_hashes,
            quality_flag_counts=dict(sorted(flag_counter.items())),
        )

    def write_medications_parquet(self, source_path: Path, output_dir: Path) -> tuple[Path, int, str]:
        """Materialize ONLY ``medications.parquet`` without rewriting core Silver tables."""
        source_path = Path(source_path)
        output_dir = Path(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)
        columns, order_by = SILVER_TABLE_SCHEMAS["medications"]
        parquet_path = output_dir / "medications.parquet"
        quoted_parquet = _sql_quote(str(parquet_path))

        streamed = 0
        with tempfile.TemporaryDirectory(prefix="vbc_silver_meds_") as tmp_dir:
            ndjson_path = Path(tmp_dir) / "medications.ndjson"
            with ndjson_path.open("w", encoding="utf-8") as handle:
                for medication in self.iter_medications(source_path):
                    handle.write(medication.model_dump_json() + "\n")
                    streamed += 1

            conn = duckdb.connect(":memory:")
            try:
                if streamed > 0:
                    col_map_sql = (
                        "{"
                        + ", ".join(
                            f"{_sql_quote(col_name)}: {_sql_quote(col_type)}"
                            for col_name, col_type in columns
                        )
                        + "}"
                    )
                    select_cols = ", ".join(col_name for col_name, _ in columns)
                    quoted_ndjson = _sql_quote(str(ndjson_path))
                    conn.execute(
                        f"""
                        COPY (
                            SELECT {select_cols}
                            FROM read_json(
                                {quoted_ndjson},
                                format = 'newline_delimited',
                                columns = {col_map_sql}
                            )
                            ORDER BY {order_by}
                        )
                        TO {quoted_parquet} (FORMAT PARQUET, COMPRESSION ZSTD)
                        """
                    )
                else:
                    ddl_cols = ", ".join(f"{col_name} {col_type}" for col_name, col_type in columns)
                    conn.execute(f"CREATE TEMP TABLE empty_medications ({ddl_cols})")
                    conn.execute(
                        f"COPY empty_medications TO {quoted_parquet} (FORMAT PARQUET, COMPRESSION ZSTD)"
                    )
                row_count_row = conn.execute(
                    f"SELECT COUNT(*) FROM read_parquet({quoted_parquet})"
                ).fetchone()
                verified_count = int(row_count_row[0]) if row_count_row else 0
            finally:
                conn.close()

        return parquet_path, verified_count, compute_file_sha256(parquet_path)

    def ingest(self, source_path: Path, output_dir: Path) -> IngestionReport:
        """Alias for ``write_parquet`` matching CLI ingestion semantics."""
        return self.write_parquet(source_path=source_path, output_dir=output_dir)


BaseSourceAdapter = BaseDataAdapter
