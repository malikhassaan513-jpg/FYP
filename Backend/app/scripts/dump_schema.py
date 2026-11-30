"""Dump the current SQLite schema to Backend/database/schema.sql (report artefact).

The SQLAlchemy models remain the source of truth; this file is generated for
documentation/submission and for review in the final report.

Usage (from Backend/):
    python -m app.scripts.dump_schema
"""
import sqlite3
from pathlib import Path

from app.core.config import settings

OUT_PATH = Path(__file__).resolve().parents[2] / "database" / "schema.sql"


def dump() -> None:
    if not settings.database_url.startswith("sqlite"):
        raise SystemExit("This helper expects the SQLite development database.")

    db_file = settings.database_url.replace("sqlite:///", "").lstrip("./")
    path = Path(db_file)
    if not path.is_absolute():
        path = Path.cwd() / path
    if not path.exists():
        raise SystemExit(f"Database not found: {path}. Run the app once first.")

    connection = sqlite3.connect(path)
    try:
        rows = connection.execute(
            "SELECT type, name, sql FROM sqlite_master "
            "WHERE sql IS NOT NULL AND name NOT LIKE 'sqlite_%' "
            "ORDER BY CASE type WHEN 'table' THEN 0 ELSE 1 END, name"
        ).fetchall()
    finally:
        connection.close()

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "-- Generated from the SQLAlchemy models (SQLite development schema).",
        "-- Source of truth: app/models/*.py - regenerate with:",
        "--   python -m app.scripts.dump_schema",
        "",
    ]
    for _type, _name, sql in rows:
        lines.append(f"{sql.strip()};")
        lines.append("")

    OUT_PATH.write_text("\n".join(lines), encoding="utf-8")
    print(f"Wrote {OUT_PATH} ({len(rows)} objects)")


if __name__ == "__main__":
    dump()
