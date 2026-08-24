import pytest
from sqlmodel import select

from meal_planner.models import DietPlan
from meal_planner.services.rules import MealValidationError, generate_meal, groups_for, meal_signature, validate_meal


def test_breakfast_panela_and_optional_avocado_are_exact(session):
    plan = session.exec(select(DietPlan)).first()
    groups = groups_for(session, plan.id, "breakfast")
    protein = next(g for g in groups if g.name == "Protein")
    extra = next(g for g in groups if g.name == "Optional extra")
    panela = next(o for o in protein.options if o.name == "Panela cheese")
    avocado = next(o for o in extra.options if o.name == "Avocado")
    assert (panela.quantity, panela.unit) == (90, "g")
    assert (avocado.quantity, avocado.unit, extra.required) == (30, "g", False)


def test_required_group_cannot_be_omitted(session):
    plan = session.exec(select(DietPlan)).first()
    groups = groups_for(session, plan.id, "breakfast")
    with pytest.raises(MealValidationError, match="Protein"):
        validate_meal(groups, {})


def test_option_from_wrong_group_is_rejected(session):
    plan = session.exec(select(DietPlan)).first()
    groups = groups_for(session, plan.id, "breakfast")
    protein, carbs = groups[0], groups[1]
    selections = {g.id: g.options[0].id for g in groups if g.required}
    selections[protein.id] = carbs.options[0].id
    with pytest.raises(MealValidationError, match="Invalid option"):
        validate_meal(groups, selections)


def test_regenerate_avoids_immediate_repeat(session):
    plan = session.exec(select(DietPlan)).first()
    groups = groups_for(session, plan.id, "breakfast")
    first = generate_meal(groups)
    second = generate_meal(groups, meal_signature(first))
    assert meal_signature(first) != meal_signature(second)

