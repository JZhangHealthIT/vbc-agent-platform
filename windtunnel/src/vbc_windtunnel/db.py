"""In-process DuckDB catalog manager registering ``silver_*`` SQL views over Silver Parquet tables.

Maintains ``windtunnel/data/windtunnel.duckdb`` with live SQL views mapped to
``windtunnel/data/canonical/*.parquet`` (``silver_patients``, ``silver_conditions``,
``silver_encounters``, ``silver_observations``, ``silver_patient_episodes``) so cohort
sampling and analytics push predicates directly down to columnar Parquet storage.
"""

from __future__ import annotations

from pathlib import Path
import re
from types import TracebackType
from typing import Any

import duckdb

WINDTUNNEL_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CANONICAL_DIR = WINDTUNNEL_ROOT / "data" / "canonical"
DEFAULT_DB_PATH = WINDTUNNEL_ROOT / "data" / "windtunnel.duckdb"

SILVER_VIEW_PREFIX = "silver_"
CORE_SILVER_TABLES: tuple[str, ...] = (
    "patients",
    "conditions",
    "encounters",
    "observations",
    "patient_episodes",
)
CORE_SILVER_VIEWS: tuple[str, ...] = tuple(
    f"{SILVER_VIEW_PREFIX}{table}" for table in CORE_SILVER_TABLES
)

_VALID_IDENTIFIER_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def sql_quote(value: str) -> str:
    """Safely single-quote a string literal for DuckDB SQL."""
    return "'" + value.replace("'", "''") + "'"


def validate_identifier(identifier: str) -> str:
    """Ensure a SQL view or column identifier contains only safe characters."""
    if not _VALID_IDENTIFIER_RE.match(identifier):
        raise ValueError(f"Unsafe SQL identifier: {identifier!r}")
    return identifier


def resolve_windtunnel_path(path: Path | str) -> Path:
    """Resolve paths cleanly whether invoked from repo root or inside Docker ``/app``."""
    candidate = Path(path)
    if candidate.exists():
        return candidate.resolve()

    parts = candidate.parts
    if parts and parts[0] == "windtunnel":
        stripped = WINDTUNNEL_ROOT.joinpath(*parts[1:])
        if stripped.exists():
            return stripped.resolve()

    under_root = WINDTUNNEL_ROOT / candidate
    if under_root.exists():
        return under_root.resolve()

    return candidate


class WindTunnelDB:
    """Context manager for ``windtunnel/data/windtunnel.duckdb`` with ``silver_*`` views."""

    def __init__(
        self,
        db_path: Path | str = DEFAULT_DB_PATH,
        canonical_dir: Path | str = DEFAULT_CANONICAL_DIR,
        read_only: bool = False,
        auto_register: bool = True,
        require_core_views: bool = True,
    ) -> None:
        self.db_path = str(db_path)
        self.canonical_dir = resolve_windtunnel_path(canonical_dir)
        self.read_only = read_only
        self.auto_register = auto_register
        self.require_core_views = require_core_views
        self._conn: duckdb.DuckDBPyConnection | None = None

    @property
    def conn(self) -> duckdb.DuckDBPyConnection:
        """Return the active DuckDB connection, opening it if needed."""
        if self._conn is None:
            self.open()
        assert self._conn is not None
        return self._conn

    def open(self) -> WindTunnelDB:
        """Open the DuckDB database and optionally register all ``silver_*`` views."""
        if self._conn is not None:
            return self

        if self.db_path != ":memory:" and not self.read_only:
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)

        self._conn = duckdb.connect(self.db_path, read_only=self.read_only)
        if not self.read_only and self.auto_register:
            self.register_silver_views(require_core_views=self.require_core_views)
        return self

    def close(self) -> None:
        """Close the underlying DuckDB connection if open."""
        if self._conn is not None:
            self._conn.close()
            self._conn = None

    def __enter__(self) -> WindTunnelDB:
        return self.open()

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        self.close()

    def execute(
        self,
        query: str,
        parameters: Any = None,
    ) -> duckdb.DuckDBPyConnection:
        """Execute a SQL statement against the managed DuckDB connection."""
        if parameters is None:
            return self.conn.execute(query)
        return self.conn.execute(query, parameters)

    def register_silver_views(
        self,
        canonical_dir: Path | str | None = None,
        require_core_views: bool = True,
    ) -> list[str]:
        """Register ``CREATE OR REPLACE VIEW silver_<stem>`` for every ``*.parquet`` file."""
        target_dir = (
            resolve_windtunnel_path(canonical_dir)
            if canonical_dir is not None
            else self.canonical_dir
        )
        if not target_dir.is_dir():
            raise FileNotFoundError(
                f"Silver canonical Parquet directory not found: {target_dir}"
            )

        parquet_files = sorted(p for p in target_dir.glob("*.parquet") if p.is_file())
        if not parquet_files:
            raise FileNotFoundError(
                f"No Silver Parquet files (*.parquet) found in: {target_dir}"
            )

        registered_views: list[str] = []
        for parquet_file in parquet_files:
            view_name = validate_identifier(f"{SILVER_VIEW_PREFIX}{parquet_file.stem}")
            quoted_path = sql_quote(str(parquet_file.resolve()))
            self.conn.execute(
                f"CREATE OR REPLACE VIEW {view_name} AS "
                f"SELECT * FROM read_parquet({quoted_path})"
            )
            registered_views.append(view_name)

        if require_core_views:
            missing = sorted(set(CORE_SILVER_VIEWS) - set(registered_views))
            if missing:
                raise FileNotFoundError(
                    f"Missing required Silver Parquet views in {target_dir}: {missing}"
                )

        return sorted(registered_views)

    def list_views(self) -> list[str]:
        """List all user-defined SQL views registered in the ``main`` schema."""
        rows = self.conn.execute(
            """
            SELECT view_name
            FROM duckdb_views()
            WHERE schema_name = 'main' AND NOT internal
            ORDER BY view_name ASC
            """
        ).fetchall()
        return [str(row[0]) for row in rows]

    def inspect_views(self) -> dict[str, dict[str, Any]]:
        """Return row counts and ``(column_name, column_type)`` schemas for registered views."""
        summary: dict[str, dict[str, Any]] = {}
        for view_name in self.list_views():
            safe_view = validate_identifier(view_name)
            count_row = self.conn.execute(f"SELECT COUNT(*) FROM {safe_view}").fetchone()
            col_rows = self.conn.execute(f"DESCRIBE SELECT * FROM {safe_view}").fetchall()
            summary[safe_view] = {
                "row_count": int(count_row[0]) if count_row else 0,
                "columns": [(str(col[0]), str(col[1])) for col in col_rows],
            }
        return summary
