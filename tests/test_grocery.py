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

