from dataclasses import dataclass
import random

from sqlmodel import Session, select

from ..models import MealGroup, MealOption


class MealValidationError(ValueError):
    pass


@dataclass(frozen=True)
class ValidatedItem:
    group_id: int
    group_name: str
    option_id: int
    option_name: str
    ingredient: str
    quantity: float
    unit: str


def groups_for(session: Session, plan_id: int, meal_type: str) -> list[MealGroup]:
    groups = session.exec(
        select(MealGroup)
        .where(MealGroup.plan_id == plan_id, MealGroup.meal_type == meal_type)
        .order_by(MealGroup.sort_order)
    ).all()
    for group in groups:
        _ = group.options
    return list(groups)


def validate_meal(groups: list[MealGroup], selections: dict[int, int | None]) -> list[ValidatedItem]:
    """Validate selections against the exact options belonging to each rule group."""
    if not groups:
        raise MealValidationError("No diet rules exist for this meal type.")
    known_ids = {g.id for g in groups}
    if any(group_id not in known_ids for group_id in selections):
        raise MealValidationError("The meal contains a selection outside this diet plan.")

    result: list[ValidatedItem] = []
    for group in groups:
        option_id = selections.get(group.id)
        if option_id is None:
            if group.required:
                raise MealValidationError(f"Choose one option for {group.name}.")
            continue
        option = next((o for o in group.options if o.id == option_id), None)
        if option is None:
            raise MealValidationError(f"Invalid option for {group.name}.")
        result.append(ValidatedItem(
            group_id=group.id, group_name=group.name, option_id=option.id,
            option_name=option.name, ingredient=option.ingredient,
            quantity=option.quantity, unit=option.unit,
        ))
    return result


def meal_signature(items: list[ValidatedItem]) -> tuple[int, ...]:
    return tuple(sorted(item.option_id for item in items))


def generate_meal(
    groups: list[MealGroup], previous_signature: tuple[int, ...] | None = None,
    rng: random.Random | None = None,
) -> list[ValidatedItem]:
    rng = rng or random.Random()
    combinations = 1
    for group in groups:
        combinations *= len(group.options) + (0 if group.required else 1)
    if combinations == 0:
        raise MealValidationError("Every required group needs at least one option.")

    attempts = 20 if combinations > 1 and previous_signature else 1
    result: list[ValidatedItem] = []
    for _ in range(attempts):
        selections: dict[int, int | None] = {}
        for group in groups:
            choices: list[MealOption | None] = list(group.options)
            if not group.required:
                choices.append(None)
            choice = rng.choice(choices)
            selections[group.id] = choice.id if choice else None
        result = validate_meal(groups, selections)
        if meal_signature(result) != previous_signature:
            break
    return result

