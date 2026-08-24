import pytest
from sqlmodel import select

from meal_planner.models import DietPlan, MealGroup, MealOption
from meal_planner.services.catalog import (
    CatalogError,
    create_group,
    create_option,
    delete_option,
    move_group_position,
    transfer_group,
    update_option,
)
from meal_planner.master_catalog import MASTER_FOODS, foods_for_categories, suggested_categories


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


def test_master_catalog_suggests_a_full_group_specific_list():
    assert suggested_categories("Protein / dairy") == ("Protein", "Dairy")
    foods = foods_for_categories(suggested_categories("Protein"))
    assert len(foods) >= 12
    assert {food.name for food in foods} >= {"Chicken breast", "Eggs", "White fish", "Tuna"}
    assert len({food.key for food in MASTER_FOODS}) == len(MASTER_FOODS)


def test_copy_group_merges_missing_options_without_overwriting_target_portions(session):
    plan = session.exec(select(DietPlan)).first()
    breakfast_protein = session.exec(select(MealGroup).where(
        MealGroup.plan_id == plan.id,
        MealGroup.meal_type == "breakfast",
        MealGroup.name == "Protein",
    )).one()
    lunch_protein = session.exec(select(MealGroup).where(
        MealGroup.plan_id == plan.id,
        MealGroup.meal_type == "lunch",
        MealGroup.name == "Protein",
    )).one()
    lunch_chicken = next(option for option in lunch_protein.options if option.name == "Chicken breast")

    result = transfer_group(session, breakfast_protein.id, "lunch", "copy")
    session.refresh(lunch_protein)

    assert result.group_id == lunch_protein.id
    assert result.action == "copied and merged"
    assert result.options_added == 3
    assert result.options_kept == 1
    assert next(option for option in lunch_protein.options if option.name == "Chicken breast").quantity == lunch_chicken.quantity == 150
    assert {option.name for option in lunch_protein.options} >= {"Eggs", "Panela cheese", "Turkey breast"}
    assert session.get(MealGroup, breakfast_protein.id) is not None


def test_move_group_and_reorder_cards(session):
    plan = session.exec(select(DietPlan)).first()
    dairy = session.exec(select(MealGroup).where(
        MealGroup.plan_id == plan.id,
        MealGroup.meal_type == "breakfast",
        MealGroup.name == "Dairy",
    )).one()
    result = transfer_group(session, dairy.id, "lunch", "move")
    moved = session.get(MealGroup, dairy.id)
    assert result.action == "moved"
    assert moved.meal_type == "lunch"

    before = list(session.exec(select(MealGroup).where(
        MealGroup.plan_id == plan.id,
        MealGroup.meal_type == "lunch",
    ).order_by(MealGroup.sort_order, MealGroup.id)).all())
    move_group_position(session, before[-1].id, -1)
    after = list(session.exec(select(MealGroup).where(
        MealGroup.plan_id == plan.id,
        MealGroup.meal_type == "lunch",
    ).order_by(MealGroup.sort_order, MealGroup.id)).all())
    assert after[-2].id == before[-1].id
