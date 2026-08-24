from datetime import date
from sqlmodel import select

from meal_planner.models import DietPlan
from meal_planner.services.planner import aggregate_groceries, assign_meal, meals_in_week, week_start
from meal_planner.services.rules import groups_for, validate_meal


def test_grocery_aggregation_sums_exact_quantities(session):
    plan = session.exec(select(DietPlan)).first()
    groups = groups_for(session, plan.id, "breakfast")
    selections = {}
    for group in groups:
        if group.name == "Protein":
            selections[group.id] = next(o.id for o in group.options if o.name == "Panela cheese")
        elif group.name == "Optional extra":
            selections[group.id] = next(o.id for o in group.options if o.name == "Avocado")
        else:
            selections[group.id] = group.options[0].id
    items = validate_meal(groups, selections)
    start = week_start(date(2026, 8, 19))
    assign_meal(session, plan.id, start, "breakfast", items)
    assign_meal(session, plan.id, start.replace(day=start.day + 1), "breakfast", items)
    groceries = aggregate_groceries(meals_in_week(session, plan.id, start))
    totals = {(r["ingredient"], r["unit"]): r["quantity"] for r in groceries}
    assert totals[("Panela Cheese", "g")] == 180
    assert totals[("Avocado", "g")] == 60


def test_mixed_meal_groceries_keep_each_scaled_ingredient(session):
    plan = session.exec(select(DietPlan)).first()
    groups = groups_for(session, plan.id, "lunch")
    selections = {}
    for group in groups:
        first, second = group.options[:2]
        selections[group.id] = {first.id: 0.5, second.id: 0.5}

    start = week_start(date(2026, 8, 19))
    meal = assign_meal(session, plan.id, start, "lunch", validate_meal(groups, selections))
    groceries = aggregate_groceries([meal])
    totals = {(row["ingredient"], row["unit"]): row["quantity"] for row in groceries}

    assert totals[("Cooked Chicken Breast", "g")] == 75
    assert totals[("Cooked Lean Beef", "g")] == 75
    assert totals[("Cooked Steamed Rice", "cup")] == 0.5
    assert totals[("Cooked Pasta Without Oil", "cup")] == 0.5
    assert totals[("Mushrooms", "cup")] == 0.5
    assert totals[("Zucchini", "cup")] == 0.5
    assert all(item.portion == 0.5 for item in meal.items)


def test_four_quarter_vegetables_are_aggregated_exactly(session):
    plan = session.exec(select(DietPlan)).first()
    groups = groups_for(session, plan.id, "lunch")
    selections = {group.id: group.options[0].id for group in groups}
    vegetables = next(group for group in groups if group.name == "Vegetables")
    selections[vegetables.id] = {option.id: 1 / 4 for option in vegetables.options[:4]}

    meal = assign_meal(
        session, plan.id, date(2026, 8, 17), "lunch", validate_meal(groups, selections)
    )
    totals = {
        (row["ingredient"], row["unit"]): row["quantity"]
        for row in aggregate_groceries([meal])
    }

    assert totals[("Mushrooms", "cup")] == 0.25
    assert totals[("Zucchini", "cup")] == 0.25
    assert totals[("Carrots", "cup")] == 0.25
    assert totals[("Broccoli", "cup")] == 0.25
