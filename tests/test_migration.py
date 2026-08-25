from pathlib import Path

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.dialects import postgresql
from sqlmodel import Session, SQLModel

from meal_planner.models import DietPlan, MealGroup, MealOption, User
from scripts.migrate_sqlite_to_postgres import _sequence_reset_sql, migrate


def _sqlite_url(path: Path) -> str:
    return f"sqlite:///{path}"


def test_migrate_copies_patient_rules_and_rejects_nonempty_target(tmp_path):
    source_path = tmp_path / "source.db"
    target_path = tmp_path / "target.db"
    source = create_engine(_sqlite_url(source_path))
    SQLModel.metadata.create_all(source)
    with Session(source) as session:
        patient = User(
            email="patient@example.com", full_name="Patient",
            password_hash="hash", role="patient",
        )
        session.add(patient)
        session.flush()
        plan = DietPlan(
            name="Personal plan", patient_name=patient.full_name,
            patient_id=patient.id,
        )
        session.add(plan)
        session.flush()
        group = MealGroup(plan_id=plan.id, meal_type="breakfast", name="Protein")
        session.add(group)
        session.flush()
        session.add(MealOption(
            group_id=group.id, name="Chicken breast",
            ingredient="cooked chicken breast", quantity=90, unit="g",
        ))
        session.commit()
    source.dispose()

    copied = migrate(source_path, _sqlite_url(target_path))
    assert copied["user"] == 1
    assert copied["dietplan"] == 1
    assert copied["mealoption"] == 1

    target = create_engine(_sqlite_url(target_path))
    with target.connect() as connection:
        assert connection.scalar(select(func.count()).select_from(User.__table__)) == 1
        option = connection.execute(select(MealOption.__table__)).mappings().one()
        assert option["quantity"] == 90
        assert option["unit"] == "g"
    target.dispose()

    with pytest.raises(RuntimeError, match="Target database is not empty"):
        migrate(source_path, _sqlite_url(target_path))


def test_postgres_sequence_reset_quotes_reserved_user_table():
    sql = _sequence_reset_sql(postgresql.dialect(), User.__table__)
    assert "pg_get_serial_sequence('\"user\"', 'id')" in sql
    assert 'FROM "user"' in sql
