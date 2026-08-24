import os

from sqlmodel import Session, select

from .models import DietPlan, MealGroup, MealOption, PatientAssignment, PlannedMealItem, User
from .services.auth import create_user


SEED_VERSION = 3

VEGETABLE_OPTIONS = [
    ("Mushrooms", "mushrooms", 1, "cup"),
    ("Zucchini", "zucchini", 1, "cup"),
    ("Carrots", "carrots", 1, "cup"),
    ("Broccoli", "broccoli", 1, "cup"),
    ("Red bell pepper (pimiento rojo)", "red bell pepper", 1, "cup"),
    ("Onion", "onion", 1, "cup"),
]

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
        ("Vegetables", True, VEGETABLE_OPTIONS),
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
        ("Vegetables", True, VEGETABLE_OPTIONS),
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


def _replace_incomplete_starter_rules(session: Session, plan: DietPlan) -> None:
    """Replace the original incomplete catalog without losing planned snapshots."""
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


def _add_named_vegetables(session: Session, plan: DietPlan) -> None:
    """Upgrade V2 vegetable choices without resetting nutritionist customizations."""
    groups = session.exec(select(MealGroup).where(
        MealGroup.plan_id == plan.id,
        MealGroup.name == "Vegetables",
        MealGroup.meal_type.in_(["breakfast", "lunch"]),
    )).all()
    for group in groups:
        existing_by_name = {option.name: option for option in group.options}
        generic = existing_by_name.get("Vegetables")
        if (
            generic
            and generic.ingredient == "vegetables"
            and generic.quantity == 1
            and generic.unit == "cup"
        ):
            for item in session.exec(select(PlannedMealItem).where(PlannedMealItem.option_id == generic.id)).all():
                item.option_id = None
                session.add(item)
            session.delete(generic)
        for option_name, ingredient, quantity, unit in VEGETABLE_OPTIONS:
            if option_name not in existing_by_name:
                session.add(MealOption(
                    group_id=group.id, name=option_name, ingredient=ingredient,
                    quantity=quantity, unit=unit,
                ))
    plan.seed_version = SEED_VERSION
    session.add(plan)


def upgrade_starter_rules(session: Session, plan: DietPlan) -> None:
    """Upgrade demo starter data while preserving patient-specific adjustments."""
    if plan.seed_version >= SEED_VERSION:
        return
    if plan.seed_version < 2:
        _replace_incomplete_starter_rules(session, plan)
    else:
        _add_named_vegetables(session, plan)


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
    if development:
        admin = session.exec(select(User).where(User.email == "admin@nourish.local")).first()
        if not admin:
            admin = create_user(session, "admin@nourish.local", "Demo Admin", "admin1234", "admin")
        nutritionist = session.exec(select(User).where(User.email == "nutritionist@nourish.local")).first()
        if not nutritionist:
            nutritionist = create_user(
                session, "nutritionist@nourish.local", "Dr. Demo", "nutrition1234", "nutritionist"
            )
        patient = session.exec(select(User).where(User.email == "patient@nourish.local")).first()
        if not patient:
            patient = create_user(
                session, "patient@nourish.local", "Demo Patient", "patient1234", "patient"
            )
    else:
        admin = session.exec(select(User).where(User.role == "admin")).first()
        if not admin and os.getenv("ADMIN_EMAIL") and os.getenv("ADMIN_PASSWORD"):
            admin = create_user(
                session, os.environ["ADMIN_EMAIL"], os.getenv("ADMIN_NAME", "Administrator"),
                os.environ["ADMIN_PASSWORD"], "admin",
            )
        nutritionist = session.exec(select(User).where(User.role == "nutritionist")).first()
        patient = session.exec(select(User).where(User.role == "patient")).first()
    if development and nutritionist and patient:
        if not session.get(PatientAssignment, (nutritionist.id, patient.id)):
            session.add(PatientAssignment(nutritionist_id=nutritionist.id, patient_id=patient.id))

    plan = session.exec(select(DietPlan).where(DietPlan.is_template == False)).first()  # noqa: E712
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
