from dataclasses import dataclass
from typing import Iterable

from sqlmodel import Session, select

from ..models import MealOption, PlannedMealItem
from ..nutrition_catalog import CalorieReference, calorie_reference_for


@dataclass(frozen=True)
class CalorieSummary:
    known_kcal: float
    unverified_items: int
    item_count: int

    @property
    def complete(self) -> bool:
        return self.item_count > 0 and self.unverified_items == 0

    @property
    def label(self) -> str:
        if not self.item_count:
            return "No calories planned"
        if self.unverified_items and self.known_kcal <= 0:
            suffix = "item" if self.unverified_items == 1 else "items"
            return f"Calories need verification · {self.unverified_items} {suffix}"
        if self.unverified_items:
            suffix = "item" if self.unverified_items == 1 else "items"
            return f"≥ {self.known_kcal:.0f} kcal · {self.unverified_items} {suffix} to verify"
        return f"≈ {self.known_kcal:.0f} kcal"


def set_option_calorie_reference(
    option: MealOption,
    reference: CalorieReference | None,
) -> MealOption:
    if reference is None:
        option.calories_per_unit = None
        option.calorie_source = ""
        option.calorie_source_url = ""
        option.calorie_reference_food = ""
        option.calorie_quality = "unverified"
        option.calorie_note = "Enter a package-label or qualified nutrition reference before using calories for decisions."
        return option
    option.calories_per_unit = reference.calories_per_unit
    option.calorie_source = reference.source_name
    option.calorie_source_url = reference.source_url
    option.calorie_reference_food = reference.reference_food
    option.calorie_quality = reference.quality
    option.calorie_note = reference.note
    return option


def use_catalog_reference(option: MealOption) -> MealOption:
    return set_option_calorie_reference(
        option, calorie_reference_for(option.ingredient, option.unit)
    )


def set_custom_calories(
    option: MealOption,
    calories_per_unit: float | None,
    source_note: str = "",
) -> MealOption:
    if calories_per_unit is None:
        return set_option_calorie_reference(option, None)
    value = float(calories_per_unit)
    if value < 0:
        raise ValueError("Calories cannot be negative.")
    option.calories_per_unit = value
    option.calorie_source = "Package label / nutritionist"
    option.calorie_source_url = ""
    option.calorie_reference_food = option.name
    option.calorie_quality = "custom"
    option.calorie_note = source_note.strip() or "Entered by the nutritionist; verify against the selected product or recipe."
    return option


def ensure_calorie_data(session: Session) -> None:
    """Backfill only unverified options, preserving every explicit custom value."""
    changed = False
    for option in session.exec(select(MealOption)).all():
        if option.calories_per_unit is not None and option.calorie_quality != "unverified":
            continue
        reference = calorie_reference_for(option.ingredient, option.unit)
        if reference:
            set_option_calorie_reference(option, reference)
            session.add(option)
            changed = True
    for item in session.exec(select(PlannedMealItem)).all():
        if item.calories_kcal is not None and item.calorie_quality != "unverified":
            continue
        option = session.get(MealOption, item.option_id) if item.option_id else None
        reference = calorie_reference_for(item.ingredient, item.unit)
        if option and option.calories_per_unit is not None:
            item.calories_kcal = item.quantity * option.calories_per_unit
            item.calorie_source = option.calorie_source
            item.calorie_source_url = option.calorie_source_url
            item.calorie_quality = option.calorie_quality
        elif reference and reference.calories_per_unit is not None:
            item.calories_kcal = item.quantity * reference.calories_per_unit
            item.calorie_source = reference.source_name
            item.calorie_source_url = reference.source_url
            item.calorie_quality = reference.quality
        else:
            continue
        session.add(item)
        changed = True
    if changed:
        session.commit()


def option_calories(option: MealOption, portion: float = 1.0) -> float | None:
    if option.calories_per_unit is None:
        return None
    return float(option.quantity) * float(option.calories_per_unit) * float(portion)


def summarize_calories(items: Iterable[object]) -> CalorieSummary:
    known = 0.0
    missing = 0
    count = 0
    for item in items:
        count += 1
        calories = getattr(item, "calories_kcal", None)
        if calories is None:
            missing += 1
        else:
            known += float(calories)
    return CalorieSummary(round(known, 6), missing, count)


def planned_meals_calories(meals: Iterable[object]) -> CalorieSummary:
    return summarize_calories(item for meal in meals for item in meal.items)
