import pytest
from sqlmodel import select

from meal_planner.models import DietPlan
from meal_planner.seed import upgrade_starter_rules
from meal_planner.services.rules import MealValidationError, generate_meal, groups_for, meal_signature, validate_meal


VEGETABLES = {
    "Mushrooms", "Zucchini", "Carrots", "Broccoli",
    "Red bell pepper (pimiento rojo)", "Onion",
}


def test_breakfast_panela_and_optional_avocado_are_exact(session):
    plan = session.exec(select(DietPlan)).first()
    groups = groups_for(session, plan.id, "breakfast")
    protein = next(g for g in groups if g.name == "Protein")
    extra = next(g for g in groups if g.name == "Optional extra")
    panela = next(o for o in protein.options if o.name == "Panela cheese")
    avocado = next(o for o in extra.options if o.name == "Avocado")
    assert (panela.quantity, panela.unit) == (90, "g")
    assert (avocado.quantity, avocado.unit, extra.required) == (30, "g", False)


def test_starter_plan_contains_every_original_equivalence(session):
    plan = session.exec(select(DietPlan)).first()
    expected = {
        "breakfast": {
            "Protein": {"Eggs", "Chicken breast", "Panela cheese", "Turkey breast"},
            "Carbohydrate": {"Corn tortillas", "Charras jalapeño tostadas", "Medium bolillo", "Oats (raw)", "Beans (cooked)"},
            "Vegetables": VEGETABLES,
            "Dairy": {"High-protein 1% milk", "SKYR"},
            "Fruit": {"Chopped fruit", "Banana", "Apple", "Mango", "Strawberries", "Grapes"},
            "Optional extra": {"Avocado"},
        },
        "lunch": {
            "Protein": {"Chicken breast", "Lean beef", "White fish", "Pork loin", "Tuna (drained)"},
            "Carbohydrate": {"Steamed rice (cooked)", "Pasta without oil (cooked)", "Potato", "Corn tortillas", "Tostadas", "Medium bolillo", "Beans (cooked)"},
            "Vegetables": VEGETABLES,
        },
        "dinner": {
            "Protein / dairy": {"Chicken breast", "White fish", "Lean beef", "Panela cheese", "Oaxaca cheese", "Tuna", "High-protein 1% milk", "SKYR"},
            "Carbohydrate": {"Corn tortillas", "Oats (raw)", "Pancakes (prepared)", "Kellogg's cereal"},
        },
    }
    for meal_type, expected_groups in expected.items():
        groups = groups_for(session, plan.id, meal_type)
        assert {group.name: {option.name for option in group.options} for group in groups} == expected_groups


def test_v2_upgrade_preserves_nutritionist_custom_quantities(session):
    plan = session.exec(select(DietPlan)).first()
    breakfast = groups_for(session, plan.id, "breakfast")
    chicken = next(option for group in breakfast for option in group.options if option.name == "Chicken breast")
    zucchini = next(option for group in breakfast for option in group.options if option.name == "Zucchini")
    chicken.quantity = 105
    zucchini.quantity = 0.75
    plan.seed_version = 2
    session.add(chicken)
    session.add(zucchini)
    session.add(plan)
    session.commit()

    upgrade_starter_rules(session, plan)
    session.commit()
    session.refresh(chicken)
    session.refresh(zucchini)

    assert chicken.quantity == 105
    assert zucchini.quantity == 0.75
    assert plan.seed_version == 3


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


def test_required_groups_allow_two_exact_halves(session):
    plan = session.exec(select(DietPlan)).first()
    groups = groups_for(session, plan.id, "lunch")
    selections = {}
    for group in groups:
        first, second = group.options[:2]
        selections[group.id] = {first.id: 0.5, second.id: 0.5}

    items = validate_meal(groups, selections)
    protein_items = [item for item in items if item.group_name == "Protein"]
    carb_items = [item for item in items if item.group_name == "Carbohydrate"]
    vegetable_items = [item for item in items if item.group_name == "Vegetables"]

    assert [(item.option_name, item.quantity, item.unit, item.portion) for item in protein_items] == [
        ("Chicken breast", 75, "g", 0.5),
        ("Lean beef", 75, "g", 0.5),
    ]
    assert [item.quantity for item in carb_items] == [0.5, 0.5]
    assert [item.quantity for item in vegetable_items] == [0.5, 0.5]


def test_required_groups_allow_quarters_and_fifths_that_total_one(session):
    plan = session.exec(select(DietPlan)).first()
    groups = groups_for(session, plan.id, "lunch")
    selections = {group.id: group.options[0].id for group in groups}
    protein = next(group for group in groups if group.name == "Protein")
    vegetables = next(group for group in groups if group.name == "Vegetables")
    selections[protein.id] = {option.id: 1 / 5 for option in protein.options[:5]}
    selections[vegetables.id] = {option.id: 1 / 4 for option in vegetables.options[:4]}

    items = validate_meal(groups, selections)
    protein_items = [item for item in items if item.group_name == "Protein"]
    vegetable_items = [item for item in items if item.group_name == "Vegetables"]

    assert len(protein_items) == 5
    assert all(item.portion == 1 / 5 for item in protein_items)
    assert [item.quantity for item in protein_items[:4]] == [30, 30, 30, 30]
    assert protein_items[4].quantity == 22
    assert len(vegetable_items) == 4
    assert all(item.quantity == 0.25 for item in vegetable_items)


@pytest.mark.parametrize("portions", [(0.5,), (1.0, 0.5)])
def test_required_group_rejects_incomplete_or_excess_mix(session, portions):
    plan = session.exec(select(DietPlan)).first()
    groups = groups_for(session, plan.id, "lunch")
    selections = {group.id: group.options[0].id for group in groups}
    protein = next(group for group in groups if group.name == "Protein")
    selections[protein.id] = {
        option.id: portion for option, portion in zip(protein.options, portions)
    }
    with pytest.raises(MealValidationError, match="must total exactly 1 full equivalent"):
        validate_meal(groups, selections)


def test_optional_extra_cannot_be_halved(session):
    plan = session.exec(select(DietPlan)).first()
    groups = groups_for(session, plan.id, "breakfast")
    selections = {group.id: group.options[0].id for group in groups if group.required}
    extra = next(group for group in groups if group.name == "Optional extra")
    selections[extra.id] = {extra.options[0].id: 0.5}
    with pytest.raises(MealValidationError, match="optional"):
        validate_meal(groups, selections)


def test_regenerate_avoids_immediate_repeat(session):
    plan = session.exec(select(DietPlan)).first()
    groups = groups_for(session, plan.id, "breakfast")
    first = generate_meal(groups)
    second = generate_meal(groups, meal_signature(first))
    assert meal_signature(first) != meal_signature(second)
    assert all(item.portion == 1.0 for item in first)
    assert all(item.portion == 1.0 for item in second)
