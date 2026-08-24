"""Idempotent clinic data imported from Ian Caldera's supplied patient plans."""

import os

from sqlmodel import Session, select

from .models import (
    DietPlan,
    MealGroup,
    MealOption,
    PatientAssignment,
    PatientGuidance,
    PlannedMeal,
    User,
)
from .seed import create_patient_plan
from .services.auth import create_user, hash_password


CLINIC_PROFILE_VERSION = 20

LOCAL_ACCESS = {
    "ian": ("ian@nourish.local", "Ian Caldera", "ian12345", "nutritionist"),
    "ricardo": ("richiehornedo@gmail.com", "Ricardo Hornedo", "ricardo1234", "patient"),
    "sophia": ("sophiakim@nourish.local", "Sophia Kim", "sophia1234", "patient"),
    "brenda": ("brendamalacara@nourish.local", "Brenda Malacara", "brenda1234", "patient"),
}


SOPHIA_RULES = {
    "breakfast": [
        ("Beverage", True, [
            ("Black coffee", "black coffee", 1, "serving"),
        ]),
        ("Fruit", True, [
            ("Chopped fruit", "chopped fruit", 2, "cup"),
            ("Grapes", "grapes", 2, "cup"),
            ("Berries", "berries", 2, "cup"),
            ("Strawberries", "strawberries", 2, "cup"),
            ("Banana", "banana", 1, "piece"),
            ("Apple", "apple", 1, "piece"),
        ]),
        ("Dairy", True, [
            ("High-protein 1% milk", "high-protein 1% milk", 1, "cup"),
            ("SKYR Greek yogurt", "SKYR Greek yogurt", 250, "g"),
        ]),
    ],
    "lunch": [
        ("Protein", True, [
            ("Eggs (fat-free cooking)", "egg", 4, "piece"),
            ("Chicken breast", "cooked chicken breast", 120, "g"),
            ("Lean beef", "cooked lean beef", 120, "g"),
            ("Turkey breast", "cooked turkey breast", 200, "g"),
        ]),
        ("Carbohydrate", True, [
            ("Rice (cooked)", "cooked rice", 1, "cup"),
            ("Pasta (cooked)", "cooked pasta", 1, "cup"),
            ("Sandwich bread", "sandwich bread", 2, "slice"),
            ("Oats (raw)", "raw oats", 80, "g"),
        ]),
        ("Healthy fat", True, [
            ("Avocado", "avocado", 70, "g"),
            ("Peanut butter", "peanut butter", 45, "g"),
        ]),
        ("Vegetables", True, [
            ("Vegetables", "mixed vegetables", 1, "cup"),
        ]),
    ],
    "dinner": [
        ("Protein", True, [
            ("Chicken breast", "cooked chicken breast", 120, "g"),
            ("White fish", "cooked white fish", 120, "g"),
            ("Lean beef", "cooked lean beef", 120, "g"),
            ("Pork loin", "cooked pork loin", 120, "g"),
            ("Tuna", "tuna", 90, "g"),
        ]),
        ("Carbohydrate", True, [
            ("Steamed rice", "cooked steamed rice", 1, "cup"),
            ("Pasta (cooked)", "cooked pasta", 1, "cup"),
            ("Corn tortillas", "corn tortilla", 4, "piece"),
            ("Sandwich bread", "sandwich bread", 2, "slice"),
        ]),
        ("Vegetables", True, [
            ("Vegetables", "mixed vegetables", 1, "cup"),
        ]),
    ],
}


COMMON_RECOMMENDATIONS = [
    (
        "Measure foods accurately",
        "Use suitable equipment such as a measuring cup and an electronic kitchen scale.",
    ),
    (
        "Prepare meals ahead",
        "Prepare meals the day before and leave them ready for work or school so the prescribed intake is available.",
    ),
    (
        "Weigh meats after cooking",
        "Weigh chicken, meat, fish, and seafood after cooking and before adding any sauce or broth.",
    ),
    (
        "Drink at least 3 L of water",
        "Drink at least 3 L of plain water during the day and increase it somewhat after intense physical activity.",
    ),
    (
        "Manage cravings between meals",
        "Occasionally use sugar-free gelatin, tea, or coffee without sugar, milk, or cream instead of foods outside the plan.",
    ),
    (
        "Eat calmly without screens",
        "Eat slowly for at least 20 minutes in a calm environment without phones, television, or other screens.",
    ),
    (
        "Use only foods in the plan",
        "Avoid foods and products outside the plan, including oil for rice or pasta and milk or cream in coffee unless specifically indicated.",
    ),
]


RICARDO_EXERCISES = [
    (
        "Day 1: Push",
        "Day 1",
        "Push-ups with feet elevated: 2 x 8 with a pause at the bottom + 2 x 15; rest 1:30.\n"
        "Cable abdominal twist, keeping the hips anchored: 2 x 6 heavy + 2 x 18 lighter; rest 1 min.\n"
        "High-cable chest crossover with a 2-second pectoral stretch: 4 x 10; rest 2 min.\n"
        "Dumbbell lateral raise with head and shoulder supported against a wall: 3 x 15 per side; rest 2 min.\n"
        "Mid-cable katana press: 4 x 10 per side; rest 1:30.\n"
        "Low-cable overhead rope triceps extension: 4 x 10; rest 2 min.",
    ),
    (
        "Day 3: Pull",
        "Day 3",
        "High-cable abdominal crunch with a 1-second stretch without relaxing the abdomen: 4 x 15; rest 1:30.\n"
        "Plate-loaded machine row: 4 x 10; rest 2 min.\n"
        "Single-arm dumbbell row with a 1-second contraction: 3 x 10 per side; rest 2 min.\n"
        "Plate-loaded lat pulldown: 4 x 12; rest 2 min.\n"
        "Incline-bench dumbbell spider curl: 3 x 10 + dumbbell lateral raises: 3 x 20; rest 2 min.\n"
        "Barbell upright row + dumbbell hammer curl: 3 x 12; rest 2 min.",
    ),
    (
        "Day 4: Lower body",
        "Day 4",
        "Superset: high-cable abdominal crunch + side crunch + medicinal-ball abdominal crunch: 3 x 10; rest 2 min.\n"
        "Dumbbell Romanian deadlift: 3 x 12; rest 2 min + weighted calf extension on a step with a 3-second stretch: 4 x 15; rest 1:30.\n"
        "Low-cable hip abduction for glutes: 3 x 15; rest 1:30.\n"
        "Weighted bench step-ups: 3 x 12 per side.\n"
        "Counterbalanced dumbbell Bulgarian split squat: 4 x 10 per side; rest 2 min.\n"
        "Plate-loaded leg extension: 2 x 6 + 2 x 15; rest 2:30.\n"
        "Seated calf extension with a heavy dumbbell: 4 x 18; rest 1:30.",
    ),
]


SOPHIA_EXERCISES = [
    (
        "Day 1: Quads",
        "Day 1",
        "Goblet squat with a 3-second hold at the bottom + calf extension with a 3-second hold at the bottom: 4 x 8 heavy; rest 2 min.\n"
        "Bulgarian split squat: 2 x 8 heavy + 2 x 15 lighter; rest 2 min.\n"
        "Weighted step-ups: 4 x 10 per side; rest 2 min.\n"
        "Pistol squat: 4 x 8 per side; rest 2 min.\n"
        "Rope abdominal crunch: 4 x 15; rest 1 min.",
    ),
    (
        "Day 2: Pull",
        "Day 2",
        "Dumbbell T-row on an incline bench: 3 x 10; rest 1:30.\n"
        "High-pulley pulldown: 2 x 8 + 2 x 15; rest 2 min.\n"
        "Mid-pulley abdominal twist: 4 x 15; rest 1 min.\n"
        "Dumbbell lateral raise with head and shoulder supported against a wall: 4 x 15 per side; rest 2 min.\n"
        "Single-arm high-pulley row: 2 x 6 + 2 x 15 per side; rest 2 min.\n"
        "Incline-bench dumbbell spider curl: 3 x 10; rest 2 min.",
    ),
    (
        "Day 3: Hamstrings and glutes",
        "Day 3",
        "Side abdominal crunch: 3 x 15 per side; rest 1 min.\n"
        "Dumbbell sumo deadlift: 4 x 8 heavy; rest 2 min.\n"
        "Low-pulley hip extension: 4 x 10 per side; rest 2 min.\n"
        "Hip-height cable glute kickback: 4 x 10 per side; rest 2 min.\n"
        "Low-pulley hip abduction: 3 x 15 per side; rest 2 min.\n"
        "Dumbbell Romanian deadlift with a 3-second glute stretch: 3 x 10 + calf extension with a 3-second hold at the bottom; rest 2 min.",
    ),
    (
        "Day 4: Push",
        "Day 4",
        "Chest fly (pec deck or dumbbells): 4 x 12; rest 2 min.\n"
        "Single-arm incline dumbbell chest press: 3 x 10 heavy; rest 2 min.\n"
        "Low-pulley rope triceps extension: 4 x 12; rest 2 min.\n"
        "Dumbbell front raise: 4 x 15; rest 2 min.\n"
        "Weighted push-ups + dumbbell lateral raises: 4 x 15; rest 2 min.\n"
        "Mid-pulley abdominal twist: 4 x 18; rest 1 min.",
    ),
]


def _account(
    session: Session,
    key: str,
    reset_passwords_for: set[str],
) -> User | None:
    default_email, default_name, default_password, role = LOCAL_ACCESS[key]
    email = os.getenv(f"{key.upper()}_EMAIL", default_email).strip().lower()
    user = session.exec(select(User).where(User.email == email)).first()
    development = os.getenv("APP_ENV", "development") == "development"
    password = os.getenv(f"{key.upper()}_PASSWORD") or (default_password if development else "")
    if not user:
        if not password:
            return None
        user = create_user(session, email, default_name, password, role)
    else:
        user.full_name = default_name
        user.role = role
        user.active = True
        if key in reset_passwords_for and password:
            user.password_hash = hash_password(password)
        session.add(user)
        session.commit()
        session.refresh(user)
    return user


def _assign_only(session: Session, nutritionist: User | None, patient: User | None) -> None:
    if not nutritionist or not patient:
        return
    assignments = session.exec(
        select(PatientAssignment).where(PatientAssignment.patient_id == patient.id)
    ).all()
    for assignment in assignments:
        if assignment.nutritionist_id != nutritionist.id:
            session.delete(assignment)
    if not session.get(PatientAssignment, (nutritionist.id, patient.id)):
        session.add(PatientAssignment(nutritionist_id=nutritionist.id, patient_id=patient.id))
    session.commit()


def _active_plan(session: Session, patient_id: int) -> DietPlan | None:
    return session.exec(select(DietPlan).where(
        DietPlan.patient_id == patient_id,
        DietPlan.active == True,  # noqa: E712
        DietPlan.is_template == False,  # noqa: E712
    )).first()


def _move_meals(session: Session, source: DietPlan, target: DietPlan) -> None:
    target_meals = {
        (meal.planned_date, meal.meal_type): meal
        for meal in session.exec(select(PlannedMeal).where(PlannedMeal.plan_id == target.id)).all()
    }
    source_meals = session.exec(select(PlannedMeal).where(PlannedMeal.plan_id == source.id)).all()
    for meal in source_meals:
        conflict = target_meals.get((meal.planned_date, meal.meal_type))
        if conflict:
            session.delete(conflict)
            session.flush()
        meal.plan_id = target.id
        session.add(meal)


def _take_over_demo_plan(
    session: Session, ricardo: User | None, ian: User | None
) -> DietPlan | None:
    if not ricardo:
        return None
    demo = session.exec(select(User).where(User.email == "patient@nourish.local")).first()
    demo_plan = _active_plan(session, demo.id) if demo else None
    ricardo_plan = _active_plan(session, ricardo.id)
    if demo_plan and demo_plan.patient_id != ricardo.id:
        if ricardo_plan and ricardo_plan.id != demo_plan.id:
            _move_meals(session, ricardo_plan, demo_plan)
            ricardo_plan.active = False
            session.add(ricardo_plan)
        demo_plan.patient_id = ricardo.id
        demo_plan.patient_name = ricardo.full_name
        demo_plan.name = "Ricardo Hornedo's plan"
        demo_plan.nutritionist_id = ian.id if ian else None
        session.add(demo_plan)
        if demo:
            demo.active = False
            session.add(demo)
        session.commit()
        ricardo_plan = demo_plan
    elif not ricardo_plan:
        ricardo_plan = create_patient_plan(session, ricardo, ian, "Ricardo Hornedo's plan")
    ricardo_plan.patient_name = ricardo.full_name
    ricardo_plan.nutritionist_id = ian.id if ian else None
    ricardo_plan.energy_kcal = 1637
    ricardo_plan.protein_g_per_kg = 1.5
    ricardo_plan.plan_note = "During running training, drink 1 L of water with salt and lemon."
    session.add(ricardo_plan)
    session.commit()
    session.refresh(ricardo_plan)
    return ricardo_plan


def _clear_plan_content(session: Session, plan: DietPlan) -> None:
    for meal in session.exec(select(PlannedMeal).where(PlannedMeal.plan_id == plan.id)).all():
        session.delete(meal)
    for group in session.exec(select(MealGroup).where(MealGroup.plan_id == plan.id)).all():
        session.delete(group)
    session.flush()


def _add_rules(session: Session, plan: DietPlan, rules) -> None:
    for meal_type, groups in rules.items():
        for order, (name, required, options) in enumerate(groups):
            group = MealGroup(
                plan_id=plan.id, meal_type=meal_type, name=name,
                required=required, sort_order=order,
            )
            session.add(group)
            session.flush()
            for option_name, ingredient, quantity, unit in options:
                session.add(MealOption(
                    group_id=group.id, name=option_name, ingredient=ingredient,
                    quantity=quantity, unit=unit,
                ))


def _ensure_sophia_plan(
    session: Session, sophia: User | None, ian: User | None
) -> DietPlan | None:
    if not sophia:
        return None
    plan = _active_plan(session, sophia.id)
    if not plan:
        plan = DietPlan(
            name="Sophia Kim's plan", patient_name=sophia.full_name,
            patient_id=sophia.id, nutritionist_id=ian.id if ian else None,
        )
        session.add(plan)
        session.flush()
    if plan.seed_version < CLINIC_PROFILE_VERSION:
        _clear_plan_content(session, plan)
        _add_rules(session, plan, SOPHIA_RULES)
        plan.seed_version = CLINIC_PROFILE_VERSION
    plan.name = "Sophia Kim's plan"
    plan.patient_name = sophia.full_name
    plan.nutritionist_id = ian.id if ian else None
    plan.energy_kcal = 1318
    plan.protein_g_per_kg = 1.5
    plan.plan_note = "Weekly meals start empty. Choose only combinations from Ian Caldera's approved formula."
    session.add(plan)
    session.commit()
    session.refresh(plan)
    return plan


def _ensure_guidance(session: Session, plan: DietPlan | None, exercises) -> None:
    if not plan:
        return
    existing = {
        (item.category, item.title)
        for item in session.exec(select(PatientGuidance).where(
            PatientGuidance.plan_id == plan.id
        )).all()
    }
    order = 0
    for title, schedule, details in exercises:
        if ("exercise", title) not in existing:
            session.add(PatientGuidance(
                plan_id=plan.id, category="exercise", title=title,
                schedule=schedule, details=details, sort_order=order,
            ))
        order += 1
    for title, details in COMMON_RECOMMENDATIONS:
        if ("advice", title) not in existing:
            session.add(PatientGuidance(
                plan_id=plan.id, category="advice", title=title,
                schedule="Daily", details=details, sort_order=order,
            ))
        order += 1
    session.commit()


def ensure_clinic_profiles(
    session: Session,
    reset_passwords_for: set[str] | None = None,
) -> dict[str, User | DietPlan | None]:
    """Create/update the named clinic accounts and source-grounded patient plans."""
    resets = reset_passwords_for or set()
    ian = _account(session, "ian", resets)
    ricardo = _account(session, "ricardo", resets)
    sophia = _account(session, "sophia", resets)
    brenda = _account(session, "brenda", resets)
    for patient in (ricardo, sophia, brenda):
        _assign_only(session, ian, patient)
    ricardo_plan = _take_over_demo_plan(session, ricardo, ian)
    sophia_plan = _ensure_sophia_plan(session, sophia, ian)
    _ensure_guidance(session, ricardo_plan, RICARDO_EXERCISES)
    _ensure_guidance(session, sophia_plan, SOPHIA_EXERCISES)
    return {
        "ian": ian,
        "ricardo": ricardo,
        "sophia": sophia,
        "brenda": brenda,
        "ricardo_plan": ricardo_plan,
        "sophia_plan": sophia_plan,
    }
