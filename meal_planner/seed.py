import os

from sqlmodel import Session, select

from .models import DietPlan, MealGroup, MealOption, PatientAssignment, PlannedMealItem, User
from .services.auth import create_user


SEED_VERSION = 2

SEED_RULES = {
    "breakfast": [
        ("Protein", True, [
            ("Eggs", "egg", 2, "piece"),
            ("Chicken breast", "cooked chicken breast", 90, "g"),
            ("Panela cheese", "panela cheese", 90, "g"),
            ("Turkey breast", "cooked turkey breast", 130, "g"),
        ]),
        ("Carbohydrate", True, [
            ("Corn tortillas", "corn tortilla", 4, "piece"),
            ("Charras jalapeño tostadas", "Charras jalapeño tostada", 3, "piece"),
            ("Medium bolillo", "medium bolillo", 1, "piece"),
            ("Oats (raw)", "raw oats", 80, "g"),
            ("Beans (cooked)", "cooked beans", 1, "cup"),
        ]),
        ("Vegetables", True, [("Vegetables", "vegetables", 1, "cup")]),
        ("Dairy", True, [
            ("High-protein 1% milk", "high-protein 1% milk", 1, "cup"),
            ("SKYR", "SKYR", 250, "g"),
        ]),
        ("Fruit", True, [
            ("Chopped fruit", "chopped fruit", 2, "cup"),
            ("Banana", "banana", 1, "piece"),
            ("Apple", "apple", 1, "piece"),
            ("Mango", "mango", 1, "piece"),
            ("Strawberries", "strawberries", 2, "cup"),
            ("Grapes", "grapes", 2, "cup"),
        ]),
        # Optional and separate means it is compatible with every protein choice.
        ("Optional extra", False, [("Avocado", "avocado", 30, "g")]),
    ],
    "lunch": [
        ("Protein", True, [
            ("Chicken breast", "cooked chicken breast", 150, "g"),
            ("Lean beef", "cooked lean beef", 150, "g"),
            ("White fish", "cooked white fish", 150, "g"),
            ("Pork loin", "cooked pork loin", 150, "g"),
            ("Tuna (drained)", "drained tuna", 110, "g"),
        ]),
        ("Carbohydrate", True, [
            ("Steamed rice (cooked)", "cooked steamed rice", 1, "cup"),
            ("Pasta without oil (cooked)", "cooked pasta without oil", 1, "cup"),
            ("Potato", "potato", 1, "cup"),
            ("Corn tortillas", "corn tortilla", 4, "piece"),
            ("Tostadas", "tostada", 4, "piece"),
            ("Medium bolillo", "medium bolillo", 1, "piece"),
            ("Beans (cooked)", "cooked beans", 1, "cup"),
        ]),
        ("Vegetables", True, [("Vegetables", "vegetables", 1, "cup")]),
    ],
    "dinner": [
        ("Protein / dairy", True, [
            ("Chicken breast", "cooked chicken breast", 90, "g"),
            ("White fish", "cooked white fish", 90, "g"),
            ("Lean beef", "cooked lean beef", 90, "g"),
            ("Panela cheese", "panela cheese", 90, "g"),
            ("Oaxaca cheese", "Oaxaca cheese", 45, "g"),
            ("Tuna", "tuna", 1, "can"),
            ("High-protein 1% milk", "high-protein 1% milk", 1, "cup"),
            ("SKYR", "SKYR", 250, "g"),
        ]),
        ("Carbohydrate", True, [
            ("Corn tortillas", "corn tortilla", 3, "piece"),
            ("Oats (raw)", "raw oats", 60, "g"),
            ("Pancakes (prepared)", "prepared pancakes", 120, "g"),
            ("Kellogg's cereal", "Kellogg's cereal", 40, "g"),
        ]),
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
    plan.seed_version = SEED_VERSION
    session.add(plan)


def upgrade_starter_rules(session: Session, plan: DietPlan) -> None:
    """Replace the incomplete V1 starter catalog once without losing planned snapshots."""
    if plan.seed_version >= SEED_VERSION:
        return
    groups = list(session.exec(select(MealGroup).where(MealGroup.plan_id == plan.id)).all())
    group_ids = {group.id for group in groups}
    option_ids = {option.id for group in groups for option in group.options}
    for item in session.exec(select(PlannedMealItem)).all():
        if item.group_id in group_ids or item.option_id in option_ids:
            item.group_id = None
            item.option_id = None
            session.add(item)
    session.flush()
    for group in groups:
        session.delete(group)
    session.flush()
    add_seed_rules(session, plan)


def create_patient_plan(
    session: Session, patient: User, nutritionist: User | None, name: str = "Balanced starter plan"
) -> DietPlan:
    plan = DietPlan(
        name=name,
        patient_name=patient.full_name,
        patient_id=patient.id,
        nutritionist_id=nutritionist.id if nutritionist else None,
        seed_version=SEED_VERSION,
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
        if development and patient and patient.email == "patient@nourish.local" and plan.patient_id == patient.id:
            upgrade_starter_rules(session, plan)
        else:
            add_seed_rules(session, plan)
    session.commit()
    return plan
