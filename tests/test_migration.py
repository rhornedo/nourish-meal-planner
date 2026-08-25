from pathlib import Path

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.dialects import postgresql
from sqlmodel import Session, SQLModel

from meal_planner.models import (
    DietPlan, ExerciseCatalogItem, MealGroup, MealOption,
    PatientWorkout, PatientWorkoutExercise, StandardReminder, User,
)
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
        exercise = ExerciseCatalogItem(
            name="Goblet squat", muscle_group="Quadriceps", default_sets=4,
            default_reps="10", default_rest_seconds=90,
        )
        session.add(exercise)
        session.flush()
        workout = PatientWorkout(plan_id=plan.id, name="Lower body", schedule="Friday")
        session.add(workout)
        session.flush()
        session.add(PatientWorkoutExercise(
            workout_id=workout.id, exercise_id=exercise.id,
            exercise_name=exercise.name, muscle_group=exercise.muscle_group,
            sets=4, reps="10", rest_seconds=90,
        ))
        session.add(StandardReminder(
            title="Train with control", details="Use a controlled range of motion."
        ))
        session.commit()
    source.dispose()

    copied = migrate(source_path, _sqlite_url(target_path))
    assert copied["user"] == 1
    assert copied["dietplan"] == 1
    assert copied["mealoption"] == 1
    assert copied["exercisecatalogitem"] == 1
    assert copied["patientworkout"] == 1
    assert copied["patientworkoutexercise"] == 1
    assert copied["standardreminder"] == 1

    target = create_engine(_sqlite_url(target_path))
    with target.connect() as connection:
        assert connection.scalar(select(func.count()).select_from(User.__table__)) == 1
        option = connection.execute(select(MealOption.__table__)).mappings().one()
        assert option["quantity"] == 90
        assert option["unit"] == "g"
        assert connection.scalar(select(func.count()).select_from(PatientWorkout.__table__)) == 1
    target.dispose()

    with pytest.raises(RuntimeError, match="Target database is not empty"):
        migrate(source_path, _sqlite_url(target_path))


def test_postgres_sequence_reset_quotes_reserved_user_table():
    sql = _sequence_reset_sql(postgresql.dialect(), User.__table__)
    assert "pg_get_serial_sequence('\"user\"', 'id')" in sql
    assert 'FROM "user"' in sql
