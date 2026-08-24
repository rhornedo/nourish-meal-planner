import os

from sqlmodel import Session, select

from .models import DietPlan, MealGroup, MealOption, PatientAssignment, User
from .services.auth import create_user


SEED_RULES = {
    "breakfast": [
        ("Protein", True, [
            ("Eggs", "egg", 2, "piece"),
            ("Panela cheese", "panela cheese", 90, "g"),
            ("Turkey breast", "turkey breast", 90, "g"),
        ]),
        ("Carbohydrate", True, [
            ("Corn tortillas", "corn tortilla", 2, "piece"),
            ("Whole-grain bread", "whole-grain bread", 2, "slice"),
            ("Oats", "oats", 40, "g"),
        ]),
        ("Fruit", True, [
            ("Banana", "banana", 1, "piece"),
            ("Apple", "apple", 1, "piece"),
            ("Strawberries", "strawberries", 150, "g"),
        ]),
        # Optional and separate means it is compatible with every protein choice.
        ("Optional extra", False, [("Avocado", "avocado", 30, "g")]),
    ],
    "lunch": [
        ("Protein", True, [("Chicken", "chicken breast", 150, "g"), ("Fish", "white fish", 150, "g")]),
        ("Carbohydrate", True, [("Rice", "rice", 80, "g"), ("Potato", "potato", 200, "g")]),
        ("Vegetables", True, [("Mixed vegetables", "mixed vegetables", 200, "g")]),
    ],
    "dinner": [
        ("Protein", True, [("Tuna", "tuna", 130, "g"), ("Chicken", "chicken breast", 130, "g")]),
        ("Carbohydrate", True, [("Tortillas", "corn tortilla", 2, "piece"), ("Toast", "whole-grain bread", 2, "slice")]),
        ("Vegetables", True, [("Salad", "salad vegetables", 200, "g")]),
    ],
}


def add_seed_rules(session: Session, plan: DietPlan) -> None:
    if session.exec(select(MealGroup).where(MealGroup.plan_id == plan.id)).first():
        return
    for meal_type, groups in SEED_RULES.items():
        for order, (name, required, options) in enumerate(groups):
            group = MealGroup(plan_id=plan.id, meal_type=meal_type, name=name, required=required, sort_order=order)
            session.add(group)
            session.flush()
            for option_name, ingredient, quantity, unit in options:
                session.add(MealOption(group_id=group.id, name=option_name, ingredient=ingredient, quantity=quantity, unit=unit))


def create_patient_plan(
    session: Session, patient: User, nutritionist: User | None, name: str = "Balanced starter plan"
) -> DietPlan:
    plan = DietPlan(
        name=name,
        patient_name=patient.full_name,
        patient_id=patient.id,
        nutritionist_id=nutritionist.id if nutritionist else None,
    )
    session.add(plan)
    session.flush()
    add_seed_rules(session, plan)
    session.commit()
    session.refresh(plan)
    return plan


def seed_database(session: Session) -> DietPlan | None:
    development = os.getenv("APP_ENV", "development") == "development"
    admin = session.exec(select(User).where(User.role == "admin")).first()
    if not admin and (development or os.getenv("ADMIN_EMAIL") and os.getenv("ADMIN_PASSWORD")):
        admin = create_user(
            session,
            os.getenv("ADMIN_EMAIL", "admin@nourish.local"),
            os.getenv("ADMIN_NAME", "Demo Admin"),
            os.getenv("ADMIN_PASSWORD", "admin1234"),
            "admin",
        )

    nutritionist = session.exec(select(User).where(User.role == "nutritionist")).first()
    patient = session.exec(select(User).where(User.role == "patient")).first()
    if development and not nutritionist:
        nutritionist = create_user(
            session, "nutritionist@nourish.local", "Dr. Demo", "nutrition1234", "nutritionist"
        )
    if development and not patient:
        patient = create_user(
            session, "patient@nourish.local", "Demo Patient", "patient1234", "patient"
        )
    if development and nutritionist and patient:
        if not session.get(PatientAssignment, (nutritionist.id, patient.id)):
            session.add(PatientAssignment(nutritionist_id=nutritionist.id, patient_id=patient.id))

    plan = session.exec(select(DietPlan)).first()
    if plan and patient and plan.patient_id is None:
        plan.patient_id = patient.id
        plan.nutritionist_id = nutritionist.id if nutritionist else None
        plan.patient_name = patient.full_name
        session.add(plan)
    elif not plan and patient:
        plan = create_patient_plan(session, patient, nutritionist)
    if plan:
        add_seed_rules(session, plan)
    session.commit()
    return plan
