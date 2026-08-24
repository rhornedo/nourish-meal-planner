from datetime import date, timedelta
from io import BytesIO

from pypdf import PdfReader
from sqlmodel import select

from meal_planner.models import DietPlan, MealGroup
from meal_planner.services.guidance import (
    completed_guidance_ids,
    delete_guidance,
    guidance_for,
    save_guidance,
    set_guidance_checkin,
)
from meal_planner.services.pdf_export import (
    build_formula_pdf, build_grocery_pdf, build_guidance_pdf,
    build_meals_pdf, build_weekly_plan_pdf,
)
from meal_planner.services.planner import aggregate_groceries, assign_meal, meals_in_week, week_start
from meal_planner.services.rules import generate_meal, groups_for


def test_guidance_and_daily_checkins_are_patient_plan_scoped(session):
    plan = session.exec(select(DietPlan).where(DietPlan.is_template == False)).first()  # noqa: E712
    exercise = save_guidance(
        session, plan.id, "exercise", "Walk after lunch", "Comfortable pace for 20 minutes.", "Daily",
    )
    advice = save_guidance(
        session, plan.id, "advice", "Prepare water", "Fill your bottle in the morning.", "After breakfast",
    )
    day = date(2026, 8, 24)

    assert [item.id for item in guidance_for(session, plan.id)] == [exercise.id, advice.id]
    set_guidance_checkin(session, exercise.id, day, True)
    assert completed_guidance_ids(session, plan.id, day) == {exercise.id}
    set_guidance_checkin(session, exercise.id, day, False)
    assert completed_guidance_ids(session, plan.id, day) == set()

    delete_guidance(session, plan.id, advice.id)
    assert [item.id for item in guidance_for(session, plan.id)] == [exercise.id]


def test_weekly_pdf_contains_meals_groceries_exercises_and_advice(session):
    plan = session.exec(select(DietPlan).where(DietPlan.is_template == False)).first()  # noqa: E712
    start = week_start(date(2026, 8, 24))
    for offset in range(7):
        for meal_type in ("breakfast", "lunch", "dinner"):
            groups = groups_for(session, plan.id, meal_type)
            assign_meal(
                session, plan.id, start + timedelta(days=offset), meal_type, generate_meal(groups)
            )
    save_guidance(
        session, plan.id, "exercise", "Walk after lunch", "Comfortable pace for 20 minutes.", "Daily",
    )
    save_guidance(
        session, plan.id, "advice", "Prepare water", "Fill your bottle in the morning.", "After breakfast",
    )
    meals = meals_in_week(session, plan.id, start)
    content = build_weekly_plan_pdf(
        plan, start, meals, aggregate_groceries(meals), guidance_for(session, plan.id)
    )

    reader = PdfReader(BytesIO(content))
    text = "\n".join(page.extract_text() or "" for page in reader.pages)
    assert content.startswith(b"%PDF")
    assert len(reader.pages) >= 2
    assert "Your weekly nourishment plan" in text
    assert "Grocery list" in text
    assert "Walk after lunch" in text
    assert "Prepare water" in text
    assert "EXACT AMOUNT" in text


def test_focused_patient_pdfs_have_clear_single_purposes(session):
    plan = session.exec(select(DietPlan).where(DietPlan.is_template == False)).first()  # noqa: E712
    plan.energy_kcal = 1637
    plan.protein_g_per_kg = 1.5
    plan.plan_note = "During running training, drink 1 L of water with salt and lemon."
    session.add(plan)
    session.commit()
    start = week_start(date(2026, 8, 24))
    assign_meal(
        session, plan.id, start, "breakfast",
        generate_meal(groups_for(session, plan.id, "breakfast")),
    )
    save_guidance(
        session, plan.id, "exercise", "Day 1: Push", "Push-ups: 4 x 10.", "Day 1",
    )
    save_guidance(
        session, plan.id, "advice", "Eat without screens", "No phones or television.", "Daily",
    )
    meals = meals_in_week(session, plan.id, start)
    groceries = aggregate_groceries(meals)
    guidance = guidance_for(session, plan.id)
    groups = list(session.exec(select(MealGroup).where(MealGroup.plan_id == plan.id)).all())
    for group in groups:
        _ = group.options

    documents = {
        "meals": build_meals_pdf(plan, start, meals),
        "formula": build_formula_pdf(plan, groups),
        "wellness": build_guidance_pdf(plan, guidance),
        "groceries": build_grocery_pdf(plan, start, groceries),
    }
    extracted = {
        name: "\n".join(page.extract_text() or "" for page in PdfReader(BytesIO(content)).pages)
        for name, content in documents.items()
    }

    assert all(content.startswith(b"%PDF") for content in documents.values())
    assert "Your planned meals" in extracted["meals"]
    assert "Diet formula and food options" in extracted["formula"]
    assert "Formula: Protein + Carbohydrate" in extracted["formula"]
    assert "Panela cheese" in extracted["formula"]
    assert "90 g" in extracted["formula"]
    assert "Exercise, advice, and reminders" in extracted["wellness"]
    assert "No phones or television" in extracted["wellness"]
    assert "Grocery list" in extracted["groceries"]
    assert "WEEKLY TOTAL" in extracted["groceries"]
