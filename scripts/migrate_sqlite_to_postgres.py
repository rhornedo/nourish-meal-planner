"""Copy an existing Nourish SQLite database into an empty Postgres database.

The target URL is intentionally read from an environment variable so database
credentials never need to appear in shell history or source control.
"""

from __future__ import annotations

import argparse
import getpass
import os
from pathlib import Path

from sqlalchemy import create_engine, func, inspect, select, text
from sqlmodel import SQLModel

# Importing the models registers every application table in SQLModel.metadata.
from meal_planner import models as _models  # noqa: F401


TABLE_ORDER = (
    "user",
    "dietplan",
    "patientassignment",
    "mealgroup",
    "mealoption",
    "plannedmeal",
    "plannedmealitem",
    "patientguidance",
    "guidancecheckin",
    "exercisecatalogitem",
    "patientworkout",
    "patientworkoutexercise",
    "workouttemplate",
    "workouttemplateexercise",
    "standardreminder",
    "remindertemplate",
    "patientreminder",
)


def normalize_postgres_url(url: str) -> str:
    if url.startswith("postgresql://"):
        return url.replace("postgresql://", "postgresql+psycopg://", 1)
    return url


def migrate(source_path: Path, target_url: str) -> dict[str, int]:
    source_path = source_path.expanduser().resolve()
    if not source_path.is_file():
        raise RuntimeError(f"SQLite database not found: {source_path}")
    if not target_url.strip():
        raise RuntimeError("Set TARGET_DATABASE_URL to the empty Neon database connection string.")

    source = create_engine(
        f"sqlite:///{source_path}", connect_args={"check_same_thread": False}
    )
    target = create_engine(normalize_postgres_url(target_url.strip()), pool_pre_ping=True)
    SQLModel.metadata.create_all(target)

    source_tables = set(inspect(source).get_table_names())
    missing = {"user", "dietplan", "mealgroup", "mealoption"} - source_tables
    if missing:
        raise RuntimeError(f"Source database is missing required tables: {', '.join(sorted(missing))}")

    copied: dict[str, int] = {}
    with source.connect() as source_connection, target.begin() as target_connection:
        occupied = []
        for table_name in TABLE_ORDER:
            table = SQLModel.metadata.tables[table_name]
            count = target_connection.scalar(select(func.count()).select_from(table))
            if count:
                occupied.append(table_name)
        if occupied:
            raise RuntimeError(
                "Target database is not empty. No data was copied. Occupied tables: "
                + ", ".join(occupied)
            )

        for table_name in TABLE_ORDER:
            table = SQLModel.metadata.tables[table_name]
            if table_name not in source_tables:
                copied[table_name] = 0
                continue
            rows = list(source_connection.execute(select(table)).mappings())
            if rows:
                target_connection.execute(table.insert(), [dict(row) for row in rows])
            copied[table_name] = len(rows)

        if target.dialect.name == "postgresql":
            for table_name in TABLE_ORDER:
                table = SQLModel.metadata.tables[table_name]
                if "id" not in table.c:
                    continue
                target_connection.execute(text(_sequence_reset_sql(target.dialect, table)))

    source.dispose()
    target.dispose()
    return copied


def _sequence_reset_sql(dialect, table) -> str:
    """Return safe sequence-reset SQL, including reserved table names such as user."""
    quoted_table = dialect.identifier_preparer.format_table(table)
    quoted_id = dialect.identifier_preparer.quote("id")
    relation_literal = quoted_table.replace("'", "''")
    return (
        f"SELECT setval(pg_get_serial_sequence('{relation_literal}', 'id'), "
        f"COALESCE(MAX({quoted_id}), 1), MAX({quoted_id}) IS NOT NULL) "
        f"FROM {quoted_table}"
    )


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Copy Nourish data from SQLite to an empty Neon/Postgres database."
    )
    parser.add_argument(
        "--source", type=Path, default=Path("meal_planner.db"),
        help="Path to the local SQLite database (default: meal_planner.db)",
    )
    args = parser.parse_args()
    target_url = os.getenv("TARGET_DATABASE_URL", "") or getpass.getpass(
        "Empty Neon database connection string: "
    )
    copied = migrate(args.source, target_url)
    total = sum(copied.values())
    print(f"Migration complete: {total} rows copied across {len(copied)} tables.")
    for table_name, count in copied.items():
        print(f"  {table_name}: {count}")


if __name__ == "__main__":
    main()
