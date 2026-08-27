from dataclasses import dataclass
from math import isclose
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
    portion: float = 1.0
    calories_kcal: float | None = None
    calorie_source: str = ""
    calorie_source_url: str = ""
    calorie_quality: str = "unverified"


Selection = int | None | dict[int, float]
MealSelections = dict[int, Selection]
ALLOWED_PORTIONS = (1 / 5, 1 / 4, 1 / 3, 1 / 2, 1.0)
MAX_MIX_OPTIONS = 5


def groups_for(session: Session, plan_id: int, meal_type: str) -> list[MealGroup]:
    groups = session.exec(
        select(MealGroup)
        .where(MealGroup.plan_id == plan_id, MealGroup.meal_type == meal_type)
        .order_by(MealGroup.sort_order)
    ).all()
    for group in groups:
        _ = group.options
    return list(groups)


def _normalize_selection(selection: Selection) -> dict[int, float]:
    """Convert legacy single-option selections into the portion-aware format."""
    if selection is None:
        return {}
    if isinstance(selection, int):
        return {selection: 1.0}
    return {int(option_id): float(portion) for option_id, portion in selection.items() if portion}


def validate_meal(groups: list[MealGroup], selections: MealSelections) -> list[ValidatedItem]:
    """Validate exact plan equivalents and scale every selected grocery quantity.

    A required group may contain up to five approved foods whose portions total
    exactly one full nutritionist-defined equivalent.
    Optional groups remain zero-or-one full option so extras cannot accidentally
    change the nutritionist's prescribed amount.
    """
    if not groups:
        raise MealValidationError("No diet rules exist for this meal type.")
    known_ids = {g.id for g in groups}
    if any(group_id not in known_ids for group_id in selections):
        raise MealValidationError("The meal contains a selection outside this diet plan.")

    result: list[ValidatedItem] = []
    for group in groups:
        portions = _normalize_selection(selections.get(group.id))
        valid_option_ids = {option.id for option in group.options}
        if any(option_id not in valid_option_ids for option_id in portions):
            raise MealValidationError(f"Invalid option for {group.name}.")
        if any(not any(isclose(portion, allowed) for allowed in ALLOWED_PORTIONS) for portion in portions.values()):
            raise MealValidationError(
                f"{group.name} options must use a full, half, third, quarter, or fifth portion."
            )

        total = sum(portions.values())
        if group.required:
            if not isclose(total, 1.0):
                raise MealValidationError(
                    f"{group.name} must total exactly 1 full equivalent; the selected portions total {total:g}."
                )
            if len(portions) > MAX_MIX_OPTIONS:
                raise MealValidationError(f"{group.name} can combine at most five different options.")
        elif portions and (len(portions) != 1 or not isclose(total, 1.0)):
            raise MealValidationError(f"{group.name} is optional and must use its full prescribed quantity.")

        for option in group.options:
            portion = portions.get(option.id)
            if portion is None:
                continue
            result.append(ValidatedItem(
                group_id=group.id, group_name=group.name, option_id=option.id,
                option_name=option.name, ingredient=option.ingredient,
                quantity=option.quantity * portion, unit=option.unit, portion=portion,
                calories_kcal=(
                    option.quantity * portion * option.calories_per_unit
                    if option.calories_per_unit is not None else None
                ),
                calorie_source=option.calorie_source,
                calorie_source_url=option.calorie_source_url,
                calorie_quality=option.calorie_quality,
            ))
    return result


def meal_signature(items: list[ValidatedItem]) -> tuple[tuple[int, int], ...]:
    return tuple(sorted((item.option_id, round(item.portion * 1_000_000)) for item in items))


def generate_meal(
    groups: list[MealGroup], previous_signature: tuple[tuple[int, int], ...] | None = None,
    rng: random.Random | None = None,
) -> list[ValidatedItem]:
    rng = rng or random.Random()
    combinations = 1
    for group in groups:
        if group.required:
            combinations *= len(group.options)
        else:
            combinations *= len(group.options) + 1
    if combinations == 0:
        raise MealValidationError("Every required group needs at least one option.")

    attempts = 20 if combinations > 1 and previous_signature else 1
    result: list[ValidatedItem] = []
    for _ in range(attempts):
        selections: MealSelections = {}
        for group in groups:
            options: list[MealOption] = list(group.options)
            if group.required:
                choice = rng.choice(options)
                selections[group.id] = {choice.id: 1.0}
            else:
                choice = rng.choice([*options, None])
                selections[group.id] = {choice.id: 1.0} if choice else None
        result = validate_meal(groups, selections)
        if meal_signature(result) != previous_signature:
            break
    return result
