from collections import defaultdict
from datetime import date, timedelta

from sqlmodel import Session, select

from ..models import PlannedMeal, PlannedMealItem
from .rules import ValidatedItem


def week_start(day: date | None = None) -> date:
    day = day or date.today()
    return day - timedelta(days=day.weekday())


def assign_meal(
    session: Session, plan_id: int, planned_date: date, meal_type: str,
    items: list[ValidatedItem],
) -> PlannedMeal:
    existing = session.exec(select(PlannedMeal).where(
        PlannedMeal.plan_id == plan_id,
        PlannedMeal.planned_date == planned_date,
        PlannedMeal.meal_type == meal_type,
    )).first()
    if existing:
        session.delete(existing)
        session.flush()
    meal = PlannedMeal(plan_id=plan_id, planned_date=planned_date, meal_type=meal_type)
    session.add(meal)
    session.flush()
    for item in items:
        session.add(PlannedMealItem(
            planned_meal_id=meal.id, group_name=item.group_name,
            group_id=item.group_id, option_id=item.option_id,
            option_name=item.option_name, ingredient=item.ingredient,
            quantity=item.quantity, unit=item.unit, portion=item.portion,
            calories_kcal=item.calories_kcal, calorie_source=item.calorie_source,
            calorie_source_url=item.calorie_source_url,
            calorie_quality=item.calorie_quality,
        ))
    session.commit()
    session.refresh(meal)
    return meal


def meals_in_week(session: Session, plan_id: int, start: date) -> list[PlannedMeal]:
    meals = session.exec(select(PlannedMeal).where(
        PlannedMeal.plan_id == plan_id,
        PlannedMeal.planned_date >= start,
        PlannedMeal.planned_date < start + timedelta(days=7),
    ).order_by(PlannedMeal.planned_date, PlannedMeal.meal_type)).all()
    for meal in meals:
        _ = meal.items
    return list(meals)


def meals_on_day(session: Session, plan_id: int, day: date) -> list[PlannedMeal]:
    meals = session.exec(select(PlannedMeal).where(
        PlannedMeal.plan_id == plan_id,
        PlannedMeal.planned_date == day,
    ).order_by(PlannedMeal.meal_type)).all()
    for meal in meals:
        _ = meal.items
    return list(meals)


def remove_meal(session: Session, meal_id: int) -> None:
    meal = session.get(PlannedMeal, meal_id)
    if meal:
        session.delete(meal)
        session.commit()


def aggregate_groceries(meals: list[PlannedMeal]) -> list[dict[str, str | float]]:
    totals: dict[tuple[str, str], float] = defaultdict(float)
    for meal in meals:
        for item in meal.items:
            totals[(item.ingredient.strip().lower(), item.unit)] += item.quantity
    return [
        {"ingredient": ingredient.title(), "quantity": round(quantity, 2), "unit": unit}
        for (ingredient, unit), quantity in sorted(totals.items())
    ]
