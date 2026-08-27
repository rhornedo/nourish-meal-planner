from datetime import date

from sqlmodel import select

from meal_planner.master_catalog import MASTER_FOODS
from meal_planner.models import DietPlan, MealOption, PlannedMealItem
from meal_planner.nutrition_catalog import calorie_reference_for
from meal_planner.services.nutrition import (
    ensure_calorie_data,
    option_calories,
    planned_meals_calories,
    summarize_calories,
)
from meal_planner.services.planner import assign_meal, meals_on_day
from meal_planner.services.rules import groups_for, validate_meal


def _patient_plan(session) -> DietPlan:
    return session.exec(select(DietPlan).where(
        DietPlan.patient_id.is_not(None),
        DietPlan.is_template == False,  # noqa: E712
    )).first()


def test_usda_references_scale_from_option_to_meal_and_day(session):
    ensure_calorie_data(session)
    plan = _patient_plan(session)
    groups = groups_for(session, plan.id, "breakfast")
    selections = {}
    for group in groups:
        if not group.required:
            selections[group.id] = None
            continue
        choice = next(
            (option for option in group.options if option.ingredient == "banana"),
            group.options[0],
        )
        selections[group.id] = {choice.id: 1.0}
    items = validate_meal(groups, selections)

    egg = next(item for item in items if item.ingredient == "egg")
    assert egg.quantity == 2
    assert egg.calories_kcal == 155
    assert egg.calorie_quality == "usda_direct"
    assert summarize_calories(items).complete is True

    meal = assign_meal(session, plan.id, date(2026, 8, 27), "breakfast", items)
    saved_total = summarize_calories(meal.items).known_kcal

    # Planned meals retain a snapshot even if the rule reference later changes.
    option = session.get(MealOption, egg.option_id)
    option.calories_per_unit = 999
    session.add(option)
    session.commit()
    session.refresh(meal)
    assert summarize_calories(meal.items).known_kcal == saved_total
    assert planned_meals_calories(meals_on_day(session, plan.id, date(2026, 8, 27))).known_kcal == saved_total


def test_unverified_food_is_never_hidden_inside_a_complete_total(session):
    ensure_calorie_data(session)
    plan = _patient_plan(session)
    groups = groups_for(session, plan.id, "breakfast")
    selections = {}
    for group in groups:
        if not group.required:
            selections[group.id] = None
            continue
        choice = next(
            (option for option in group.options if option.ingredient == "chopped fruit"),
            group.options[0],
        )
        selections[group.id] = {choice.id: 1.0}
    summary = summarize_calories(validate_meal(groups, selections))
    assert summary.complete is False
    assert summary.unverified_items == 1
    assert "to verify" in summary.label


def test_master_catalog_references_are_traceable_or_explicitly_unverified():
    references = [calorie_reference_for(food.ingredient, food.unit) for food in MASTER_FOODS]
    assert all(reference is None or reference.source_name == "USDA FoodData Central" for reference in references)
    assert all(
        reference is None or reference.calories_per_unit is not None and reference.calories_per_unit >= 0
        for reference in references
    )
    assert calorie_reference_for("cooked chicken breast", "g").calories_per_unit == 1.65
    assert calorie_reference_for("Charras jalapeño tostada", "piece").calories_per_unit > 0
    assert calorie_reference_for("chopped fruit", "cup") is None


def test_backfill_updates_existing_planned_snapshots(session):
    ensure_calorie_data(session)
    item = session.exec(select(PlannedMealItem)).first()
    if item:
        assert item.calories_kcal is not None or item.calorie_quality == "unverified"
