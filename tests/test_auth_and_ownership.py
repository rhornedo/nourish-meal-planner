from sqlmodel import select

from meal_planner.models import DietPlan, MealGroup, MealOption, PatientAssignment, User
from meal_planner.seed import create_patient_plan
from meal_planner.services.auth import assign_patient, authenticate, create_user, update_profile
from meal_planner.services.catalog import update_option
from meal_planner.services.rules import groups_for, validate_meal


def test_patient_registration_and_login(session):
    patient = create_user(session, "new@example.com", "New Patient", "secret123", "patient")
    logged_in = authenticate(session, "NEW@example.com", "secret123")
    assert logged_in.id == patient.id
    assert logged_in.role == "patient"


def test_patient_can_change_profile_and_plan_name(session):
    patient = create_user(session, "profile@example.com", "Before Name", "secret123", "patient")
    plan = create_patient_plan(session, patient, None, "Personal plan")

    updated = update_profile(
        session, patient.id, "new-profile@example.com", "After Name", "secret123", "newsecret123"
    )

    assert updated.email == "new-profile@example.com"
    assert updated.full_name == "After Name"
    assert authenticate(session, "new-profile@example.com", "newsecret123").id == patient.id
    assert session.get(DietPlan, plan.id).patient_name == "After Name"


def test_advertised_demo_admin_login_always_exists_in_development(session):
    admin = authenticate(session, "admin@nourish.local", "admin1234")
    assert admin.role == "admin"
    assert admin.active is True


def test_admin_created_nutritionist_can_be_assigned_patient(session):
    nutritionist = create_user(session, "doctor@example.com", "Dr Example", "secret123", "nutritionist")
    patient = create_user(session, "assigned@example.com", "Assigned Patient", "secret123", "patient")
    assignment = assign_patient(session, nutritionist.id, patient.id)
    assert session.get(PatientAssignment, (nutritionist.id, patient.id)) == assignment


def test_exact_quantities_are_isolated_per_patient_plan(session):
    nutritionist = session.exec(select(User).where(User.role == "nutritionist")).first()
    original_plan = session.exec(select(DietPlan)).first()
    second_patient = create_user(session, "second@example.com", "Second Patient", "secret123", "patient")
    second_plan = create_patient_plan(session, second_patient, nutritionist, "Second plan")

    second_protein = session.exec(select(MealGroup).where(
        MealGroup.plan_id == second_plan.id,
        MealGroup.meal_type == "breakfast",
        MealGroup.name == "Protein",
    )).first()
    second_chicken = session.exec(select(MealOption).where(
        MealOption.group_id == second_protein.id,
        MealOption.name == "Chicken breast",
    )).first()
    update_option(session, second_chicken.id, "Chicken breast", "chicken breast", 120, "g")

    original_protein = session.exec(select(MealGroup).where(
        MealGroup.plan_id == original_plan.id,
        MealGroup.meal_type == "breakfast",
        MealGroup.name == "Protein",
    )).first()
    original_chicken = session.exec(select(MealOption).where(
        MealOption.group_id == original_protein.id,
        MealOption.name == "Chicken breast",
    )).first()
    assert second_chicken.quantity == 120
    assert original_chicken.quantity == 90

    second_groups = groups_for(session, second_plan.id, "breakfast")
    original_groups = groups_for(session, original_plan.id, "breakfast")

    def half_chicken_meal(groups):
        selections = {group.id: group.options[0].id for group in groups if group.required}
        protein = next(group for group in groups if group.name == "Protein")
        eggs = next(option for option in protein.options if option.name == "Eggs")
        chicken = next(option for option in protein.options if option.name == "Chicken breast")
        selections[protein.id] = {eggs.id: 0.5, chicken.id: 0.5}
        return validate_meal(groups, selections)

    second_meal = half_chicken_meal(second_groups)
    original_meal = half_chicken_meal(original_groups)
    assert next(item.quantity for item in second_meal if item.option_name == "Chicken breast") == 60
    assert next(item.quantity for item in original_meal if item.option_name == "Chicken breast") == 45
