"""Read-only SQLite connection manager and schema inspection utilities."""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator


DB_FILES = {
    "ab_tests": "ab_tests.sqlite",
    "ad_limits": "ad_limits.sqlite",
    "ads": "ads.sqlite",
    "case_scopes": "case_scopes.sqlite",
    "delivery_report": "delivery_report.sqlite",
    "outcome_reports": "outcome_reports.sqlite",
    "secondary_reports": "secondary_reports.sqlite",
    "video_segment_metrics": "video_segment_metrics.sqlite",
}


class SQLiteManager:
    """Manages read-only connections and schema inspection for all 8 SQLite DBs."""

    def __init__(self, dataset_dir: str | Path) -> None:
        self.dataset_dir = Path(dataset_dir)
        self.db_paths: dict[str, Path] = {
            name: self.dataset_dir / filename for name, filename in DB_FILES.items()
        }

    @contextmanager
    def connect(self, db_name: str) -> Iterator[sqlite3.Connection]:
        """Open a read-only SQLite connection using URI mode=ro."""
        if db_name not in self.db_paths:
            raise KeyError(f"Unknown database: {db_name}")
        db_path = self.db_paths[db_name]
        if not db_path.exists():
            raise FileNotFoundError(f"Database not found: {db_path}")
        uri = f"{db_path.resolve().as_uri()}?mode=ro"
        conn = sqlite3.connect(uri, uri=True)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
        finally:
            conn.close()

    def inspect_schema(self, db_name: str) -> dict[str, list[dict[str, Any]]]:
        """Return table -> list of column metadata dicts for a database."""
        schema: dict[str, list[dict[str, Any]]] = {}
        with self.connect(db_name) as conn:
            tables = [
                r[0]
                for r in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
                ).fetchall()
            ]
            for table in tables:
                cols = conn.execute(f"PRAGMA table_info({table})").fetchall()
                schema[table] = [
                    {
                        "name": c["name"],
                        "type": c["type"],
                        "notnull": bool(c["notnull"]),
                        "pk": bool(c["pk"]),
                    }
                    for c in cols
                ]
        return schema

    def inspect_all_schemas(self) -> dict[str, dict[str, list[dict[str, Any]]]]:
        """Inspect schemas across all 8 SQLite databases."""
        return {name: self.inspect_schema(name) for name in self.db_paths}
