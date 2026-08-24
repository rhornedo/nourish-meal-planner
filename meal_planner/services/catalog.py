from sqlmodel import Session

from ..models import MealGroup, MealOption


class CatalogError(ValueError):
    pass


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
    session.delete(group)
    session.commit()


def create_option(
    session: Session,
    group_id: int,
    name: str,
    ingredient: str,
    quantity: float,
    unit: str,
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
) -> MealOption:
    _validate_option(name, ingredient, quantity, unit)
    option = session.get(MealOption, option_id)
    if not option:
        raise CatalogError("Food option no longer exists.")
    option.name = name.strip()
    option.ingredient = ingredient.strip()
    option.quantity = float(quantity)
    option.unit = unit.strip()
    session.add(option)
    session.commit()
    session.refresh(option)
    return option


def delete_option(session: Session, option_id: int) -> None:
    option = session.get(MealOption, option_id)
    if not option:
        raise CatalogError("Food option no longer exists.")
    session.delete(option)
    session.commit()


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
