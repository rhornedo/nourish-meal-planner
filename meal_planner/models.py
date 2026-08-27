from datetime import UTC, date, datetime
from typing import Optional

from sqlmodel import Field, Relationship, SQLModel


class DietPlan(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    name: str
    patient_name: str = "Patient"
    patient_id: Optional[int] = Field(default=None, foreign_key="user.id", index=True)
    nutritionist_id: Optional[int] = Field(default=None, foreign_key="user.id", index=True)
    active: bool = True
    is_template: bool = False
    seed_version: int = 0
    energy_kcal: Optional[int] = None
    protein_g_per_kg: Optional[float] = None
    plan_note: str = ""
    groups: list["MealGroup"] = Relationship(back_populates="plan", cascade_delete=True)


class MealGroup(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    plan_id: int = Field(foreign_key="dietplan.id", index=True)
    meal_type: str = Field(index=True)
    name: str
    required: bool = True
    sort_order: int = 0
    plan: Optional[DietPlan] = Relationship(back_populates="groups")
    options: list["MealOption"] = Relationship(back_populates="group", cascade_delete=True)


class MealOption(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    group_id: int = Field(foreign_key="mealgroup.id", index=True)
    name: str
    ingredient: str
    quantity: float
    unit: str
    calories_per_unit: Optional[float] = None
    calorie_source: str = ""
    calorie_source_url: str = ""
    calorie_reference_food: str = ""
    calorie_quality: str = "unverified"
    calorie_note: str = ""
    group: Optional[MealGroup] = Relationship(back_populates="options")


class PlannedMeal(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    plan_id: int = Field(foreign_key="dietplan.id", index=True)
    planned_date: date = Field(index=True)
    meal_type: str = Field(index=True)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    items: list["PlannedMealItem"] = Relationship(
        back_populates="planned_meal", cascade_delete=True
    )


class PlannedMealItem(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    planned_meal_id: int = Field(foreign_key="plannedmeal.id", index=True)
    group_id: Optional[int] = Field(default=None, foreign_key="mealgroup.id")
    option_id: Optional[int] = Field(default=None, foreign_key="mealoption.id")
    group_name: str
    option_name: str
    ingredient: str
    quantity: float
    unit: str
    portion: float = 1.0
    calories_kcal: Optional[float] = None
    calorie_source: str = ""
    calorie_source_url: str = ""
    calorie_quality: str = "unverified"
    planned_meal: Optional[PlannedMeal] = Relationship(back_populates="items")


class User(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    email: str = Field(index=True, unique=True)
    full_name: str
    password_hash: str
    role: str = Field(index=True)  # patient, nutritionist, or admin
    active: bool = True
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class PatientAssignment(SQLModel, table=True):
    nutritionist_id: int = Field(foreign_key="user.id", primary_key=True)
    patient_id: int = Field(foreign_key="user.id", primary_key=True)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class PatientGuidance(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    plan_id: int = Field(foreign_key="dietplan.id", index=True)
    category: str = Field(index=True)  # exercise or advice
    title: str
    details: str = ""
    schedule: str = ""
    sort_order: int = 0
    active: bool = True


class GuidanceCheckin(SQLModel, table=True):
    guidance_id: int = Field(foreign_key="patientguidance.id", primary_key=True)
    completed_on: date = Field(primary_key=True)
    completed_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class ExerciseCatalogItem(SQLModel, table=True):
    """Reusable clinic exercise with safe defaults that can be overridden per patient."""

    id: Optional[int] = Field(default=None, primary_key=True)
    name: str = Field(index=True)
    muscle_group: str = Field(index=True)
    equipment: str = ""
    explanation: str = ""
    instructions: str = ""
    default_sets: int = 3
    default_reps: str = "10"
    default_rest_seconds: int = 60
    created_by_id: Optional[int] = Field(default=None, foreign_key="user.id", index=True)
    active: bool = True
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class PatientWorkout(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    plan_id: int = Field(foreign_key="dietplan.id", index=True)
    name: str
    schedule: str = ""
    description: str = ""
    sort_order: int = 0
    active: bool = True


class PatientWorkoutExercise(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    workout_id: int = Field(foreign_key="patientworkout.id", index=True)
    exercise_id: Optional[int] = Field(default=None, foreign_key="exercisecatalogitem.id", index=True)
    exercise_name: str
    muscle_group: str
    equipment: str = ""
    explanation: str = ""
    sets: int = 3
    reps: str = "10"
    rest_seconds: int = 60
    notes: str = ""
    sort_order: int = 0


class WorkoutTemplate(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    name: str = Field(index=True)
    description: str = ""
    template_kind: str = "workout"  # workout or exercise_block
    created_by_id: Optional[int] = Field(default=None, foreign_key="user.id", index=True)
    is_global: bool = False
    active: bool = True
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class WorkoutTemplateExercise(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    template_id: int = Field(foreign_key="workouttemplate.id", index=True)
    exercise_id: Optional[int] = Field(default=None, foreign_key="exercisecatalogitem.id", index=True)
    exercise_name: str
    muscle_group: str
    equipment: str = ""
    explanation: str = ""
    sets: int = 3
    reps: str = "10"
    rest_seconds: int = 60
    notes: str = ""
    sort_order: int = 0


class StandardReminder(SQLModel, table=True):
    """Clinic-wide reminder shown passively to every active patient."""

    id: Optional[int] = Field(default=None, primary_key=True)
    title: str = Field(index=True)
    details: str = ""
    sort_order: int = 0
    created_by_id: Optional[int] = Field(default=None, foreign_key="user.id", index=True)
    active: bool = True
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class ReminderTemplate(SQLModel, table=True):
    """Reusable reminder that can be copied into one or more patient plans."""

    id: Optional[int] = Field(default=None, primary_key=True)
    title: str = Field(index=True)
    details: str = ""
    created_by_id: Optional[int] = Field(default=None, foreign_key="user.id", index=True)
    is_global: bool = False
    active: bool = True
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class PatientReminder(SQLModel, table=True):
    """Independent patient-specific reminder snapshot."""

    id: Optional[int] = Field(default=None, primary_key=True)
    plan_id: int = Field(foreign_key="dietplan.id", index=True)
    template_id: Optional[int] = Field(default=None, foreign_key="remindertemplate.id", index=True)
    title: str = Field(index=True)
    details: str = ""
    sort_order: int = 0
    active: bool = True
