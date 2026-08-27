from dataclasses import dataclass

from sqlmodel import Session, select

from ..models import MealGroup, MealOption, PlannedMealItem
from .nutrition import set_custom_calories, use_catalog_reference


class CatalogError(ValueError):
    pass


@dataclass(frozen=True)
class GroupTransferResult:
    group_id: int
    action: str
    options_added: int
    options_kept: int


def create_group(
    session: Session, plan_id: int, meal_type: str, name: str, required: bool
) -> MealGroup:
    meal_type = meal_type.strip().lower()
    name = name.strip()
    if not meal_type or not name:
        raise CatalogError("Meal type and group name are required.")
    group = MealGroup(
        plan_id=plan_id,
        meal_type=meal_type,
        name=name,
        required=required,
        sort_order=100,
    )
    session.add(group)
    session.commit()
    session.refresh(group)
    return group


def update_group(session: Session, group_id: int, name: str, required: bool) -> MealGroup:
    group = session.get(MealGroup, group_id)
    if not group:
        raise CatalogError("Rule group no longer exists.")
    if not name.strip():
        raise CatalogError("Group name is required.")
    group.name = name.strip()
    group.required = required
    session.add(group)
    session.commit()
    session.refresh(group)
    return group


def delete_group(session: Session, group_id: int) -> None:
    group = session.get(MealGroup, group_id)
    if not group:
        raise CatalogError("Rule group no longer exists.")
    _detach_planned_snapshots(session, group)
    session.delete(group)
    session.commit()


def create_option(
    session: Session,
    group_id: int,
    name: str,
    ingredient: str,
    quantity: float,
    unit: str,
    calories_per_unit: float | None = None,
    calorie_note: str = "",
    calorie_mode: str = "catalog",
) -> MealOption:
    _validate_option(name, ingredient, quantity, unit)
    if not session.get(MealGroup, group_id):
        raise CatalogError("Choose a valid rule group.")
    option = MealOption(
        group_id=group_id,
        name=name.strip(),
        ingredient=ingredient.strip(),
        quantity=float(quantity),
        unit=unit.strip(),
    )
    if calorie_mode == "custom":
        set_custom_calories(option, calories_per_unit, calorie_note)
    else:
        use_catalog_reference(option)
    session.add(option)
    session.commit()
    session.refresh(option)
    return option


def update_option(
    session: Session,
    option_id: int,
    name: str,
    ingredient: str,
    quantity: float,
    unit: str,
    calories_per_unit: float | None = None,
    calorie_note: str = "",
    calorie_mode: str = "catalog",
) -> MealOption:
    _validate_option(name, ingredient, quantity, unit)
    option = session.get(MealOption, option_id)
    if not option:
        raise CatalogError("Food option no longer exists.")
    option.name = name.strip()
    option.ingredient = ingredient.strip()
    option.quantity = float(quantity)
    option.unit = unit.strip()
    if calorie_mode == "custom":
        set_custom_calories(option, calories_per_unit, calorie_note)
    else:
        use_catalog_reference(option)
    session.add(option)
    session.commit()
    session.refresh(option)
    return option


def delete_option(session: Session, option_id: int) -> None:
    option = session.get(MealOption, option_id)
    if not option:
        raise CatalogError("Food option no longer exists.")
    for item in session.exec(select(PlannedMealItem).where(
        PlannedMealItem.option_id == option.id
    )).all():
        item.option_id = None
        session.add(item)
    session.flush()
    session.delete(option)
    session.commit()


def transfer_group(
    session: Session,
    group_id: int,
    target_meal_type: str,
    mode: str = "copy",
) -> GroupTransferResult:
    """Copy or move a full rule group while preserving patient-specific amounts.

    If the target meal already has a group with the same name, missing foods are
    merged into it and existing target portions remain untouched.
    """
    source = session.get(MealGroup, group_id)
    target_meal_type = target_meal_type.strip().lower()
    mode = mode.strip().lower()
    if not source:
        raise CatalogError("Rule group no longer exists.")
    if target_meal_type not in {"breakfast", "lunch", "dinner"}:
        raise CatalogError("Choose Breakfast, Lunch, or Dinner.")
    if mode not in {"copy", "move"}:
        raise CatalogError("Choose Copy or Move.")
    if mode == "move" and source.meal_type == target_meal_type:
        raise CatalogError("Choose a different meal when moving a group.")

    destination_groups = list(session.exec(select(MealGroup).where(
        MealGroup.plan_id == source.plan_id,
        MealGroup.meal_type == target_meal_type,
    )).all())
    existing = next(
        (group for group in destination_groups if group.name.casefold() == source.name.casefold()),
        None,
    )
    next_order = max((group.sort_order for group in destination_groups), default=-1) + 1

    if existing and existing.id != source.id:
        target = existing
        identities = {
            (option.name.casefold(), option.ingredient.casefold(), option.unit.casefold())
            for option in target.options
        }
        added = 0
        kept = 0
        for option in source.options:
            identity = (option.name.casefold(), option.ingredient.casefold(), option.unit.casefold())
            if identity in identities:
                kept += 1
                continue
            session.add(MealOption(
                group_id=target.id,
                name=option.name,
                ingredient=option.ingredient,
                quantity=option.quantity,
                unit=option.unit,
                calories_per_unit=option.calories_per_unit,
                calorie_source=option.calorie_source,
                calorie_source_url=option.calorie_source_url,
                calorie_reference_food=option.calorie_reference_food,
                calorie_quality=option.calorie_quality,
                calorie_note=option.calorie_note,
            ))
            identities.add(identity)
            added += 1
        if mode == "move":
            _detach_planned_snapshots(session, source)
            session.delete(source)
        action = "copied and merged" if mode == "copy" else "moved and merged"
    elif mode == "move":
        source.meal_type = target_meal_type
        source.sort_order = next_order
        session.add(source)
        target = source
        added = len(source.options)
        kept = 0
        action = "moved"
    else:
        target = MealGroup(
            plan_id=source.plan_id,
            meal_type=target_meal_type,
            name=source.name,
            required=source.required,
            sort_order=next_order,
        )
        session.add(target)
        session.flush()
        for option in source.options:
            session.add(MealOption(
                group_id=target.id,
                name=option.name,
                ingredient=option.ingredient,
                quantity=option.quantity,
                unit=option.unit,
                calories_per_unit=option.calories_per_unit,
                calorie_source=option.calorie_source,
                calorie_source_url=option.calorie_source_url,
                calorie_reference_food=option.calorie_reference_food,
                calorie_quality=option.calorie_quality,
                calorie_note=option.calorie_note,
            ))
        added = len(source.options)
        kept = 0
        action = "copied"
    session.commit()
    session.refresh(target)
    return GroupTransferResult(target.id, action, added, kept)


def move_group_position(session: Session, group_id: int, direction: int) -> MealGroup:
    """Move a rule card up or down inside its current meal section."""
    group = session.get(MealGroup, group_id)
    if not group:
        raise CatalogError("Rule group no longer exists.")
    if direction not in {-1, 1}:
        raise CatalogError("Direction must be up or down.")
    groups = list(session.exec(select(MealGroup).where(
        MealGroup.plan_id == group.plan_id,
        MealGroup.meal_type == group.meal_type,
    ).order_by(MealGroup.sort_order, MealGroup.id)).all())
    for index, saved in enumerate(groups):
        saved.sort_order = index
        session.add(saved)
    index = next(index for index, saved in enumerate(groups) if saved.id == group.id)
    target_index = index + direction
    if target_index < 0 or target_index >= len(groups):
        session.commit()
        session.refresh(group)
        return group
    other = groups[target_index]
    group.sort_order, other.sort_order = other.sort_order, group.sort_order
    session.add(group)
    session.add(other)
    session.commit()
    session.refresh(group)
    return group


def bulk_update_options(
    session: Session,
    plan_id: int,
    updates: list[tuple[int, float, str]],
) -> None:
    """Update a patient's complete portion worksheet in one transaction."""
    prepared: list[tuple[MealOption, float, str]] = []
    for option_id, quantity, unit in updates:
        option = session.get(MealOption, option_id)
        if not option or not option.group or option.group.plan_id != plan_id:
            raise CatalogError("A food option does not belong to this patient's plan.")
        _validate_option(option.name, option.ingredient, quantity, unit)
        prepared.append((option, float(quantity), unit.strip()))
    for option, quantity, unit in prepared:
        option.quantity = quantity
        option.unit = unit
        session.add(option)
    session.commit()


def _validate_option(name: str, ingredient: str, quantity: float, unit: str) -> None:
    if not name.strip() or not ingredient.strip() or not unit.strip():
        raise CatalogError("Name, grocery ingredient, and unit are required.")
    if quantity is None or float(quantity) <= 0:
        raise CatalogError("Quantity must be greater than zero.")


def _detach_planned_snapshots(session: Session, group: MealGroup) -> None:
    option_ids = {option.id for option in group.options}
    for item in session.exec(select(PlannedMealItem).where(
        (PlannedMealItem.group_id == group.id) | (PlannedMealItem.option_id.in_(option_ids))
    )).all():
        if item.group_id == group.id:
            item.group_id = None
        if item.option_id in option_ids:
            item.option_id = None
        session.add(item)
    session.flush()
