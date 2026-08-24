from datetime import date

from sqlmodel import select

from meal_planner.clinic_seed import ensure_clinic_profiles
from meal_planner.models import (
    DietPlan, MealGroup, MealOption, PatientAssignment, PatientGuidance,
    PlannedMeal, User,
)
from meal_planner.seed import create_patient_plan
from meal_planner.services.auth import create_user
from meal_planner.services.planner import assign_meal
from meal_planner.services.rules import generate_meal, groups_for


def test_clinic_profiles_transfer_demo_and_import_source_plans(session, monkeypatch):
    monkeypatch.setenv("APP_ENV", "development")
    demo = session.exec(select(User).where(User.email == "patient@nourish.local")).one()
    demo_plan = session.exec(select(DietPlan).where(DietPlan.patient_id == demo.id)).one()
    assign_meal(
        session, demo_plan.id, date(2026, 8, 24), "breakfast",
        generate_meal(groups_for(session, demo_plan.id, "breakfast")),
    )

    ricardo = create_user(
        session, "richiehornedo@gmail.com", "Old Ricardo Name", "keepthispassword", "patient"
    )
    old_ricardo_plan = create_patient_plan(session, ricardo, None, "Ricardo draft")
    assign_meal(
        session, old_ricardo_plan.id, date(2026, 8, 25), "lunch",
        generate_meal(groups_for(session, old_ricardo_plan.id, "lunch")),
    )

    result = ensure_clinic_profiles(session)
    ricardo_plan = result["ricardo_plan"]
    sophia_plan = result["sophia_plan"]
    ian = result["ian"]

    assert result["ricardo"].full_name == "Ricardo Hornedo"
    assert ricardo_plan.id == demo_plan.id
    assert ricardo_plan.patient_id == ricardo.id
    assert ricardo_plan.nutritionist_id == ian.id
    assert ricardo_plan.energy_kcal == 1637
    assert ricardo_plan.protein_g_per_kg == 1.5
    assert session.get(User, demo.id).active is False
    assert session.get(DietPlan, old_ricardo_plan.id).active is False
    assert {
        (meal.planned_date, meal.meal_type)
        for meal in session.exec(select(PlannedMeal).where(PlannedMeal.plan_id == ricardo_plan.id)).all()
    } == {(date(2026, 8, 24), "breakfast"), (date(2026, 8, 25), "lunch")}

    assert sophia_plan.energy_kcal == 1318
    assert sophia_plan.protein_g_per_kg == 1.5
    assert len(session.exec(select(MealGroup).where(MealGroup.plan_id == sophia_plan.id)).all()) == 10
    sophia_group_ids = {
        group.id for group in session.exec(
            select(MealGroup).where(MealGroup.plan_id == sophia_plan.id)
        ).all()
    }
    assert len(session.exec(select(MealOption).where(MealOption.group_id.in_(sophia_group_ids))).all()) == 30
    assert session.exec(select(PlannedMeal).where(PlannedMeal.plan_id == sophia_plan.id)).all() == []

    assert session.exec(select(DietPlan).where(
        DietPlan.patient_id == result["brenda"].id,
        DietPlan.active == True,  # noqa: E712
    )).first() is None
    for patient in (result["ricardo"], result["sophia"], result["brenda"]):
        assignments = session.exec(select(PatientAssignment).where(
            PatientAssignment.patient_id == patient.id
        )).all()
        assert [(item.nutritionist_id, item.patient_id) for item in assignments] == [
            (ian.id, patient.id)
        ]

    ricardo_guidance = session.exec(select(PatientGuidance).where(
        PatientGuidance.plan_id == ricardo_plan.id
    )).all()
    sophia_guidance = session.exec(select(PatientGuidance).where(
        PatientGuidance.plan_id == sophia_plan.id
    )).all()
    assert len(ricardo_guidance) == 10
    assert len(sophia_guidance) == 11
    assert any("without phones, television, or other screens" in item.details for item in sophia_guidance)

    ensure_clinic_profiles(session)
    assert len(session.exec(select(PatientGuidance).where(
        PatientGuidance.plan_id == ricardo_plan.id
    )).all()) == 10
    assert len(session.exec(select(PatientGuidance).where(
        PatientGuidance.plan_id == sophia_plan.id
    )).all()) == 11

