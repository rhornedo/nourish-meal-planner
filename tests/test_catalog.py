import pytest
from sqlmodel import select

from meal_planner.models import DietPlan, MealGroup, MealOption
from meal_planner.services.catalog import (
    CatalogError,
    create_group,
    create_option,
    delete_option,
    update_option,
)


def test_nutritionist_can_create_group_and_option(session):
    plan = session.exec(select(DietPlan)).first()
    group = create_group(session, plan.id, "breakfast", "Drink", False)
    option = create_option(session, group.id, "Milk", "low-fat milk", 250, "ml")
    assert session.get(MealGroup, group.id).required is False
    assert session.get(MealOption, option.id).quantity == 250


def test_option_updates_are_persisted(session):
    option = session.exec(select(MealOption)).first()
    update_option(session, option.id, "Updated", "updated ingredient", 42, "g")
    saved = session.get(MealOption, option.id)
    assert (saved.name, saved.ingredient, saved.quantity, saved.unit) == (
        "Updated", "updated ingredient", 42, "g"
    )


def test_non_positive_quantity_is_rejected(session):
    group = session.exec(select(MealGroup)).first()
    with pytest.raises(CatalogError, match="greater than zero"):
        create_option(session, group.id, "Invalid", "nothing", 0, "g")


def test_deleted_option_is_not_available(session):
    option = session.exec(select(MealOption)).first()
    option_id = option.id
    delete_option(session, option_id)
    assert session.get(MealOption, option_id) is None
