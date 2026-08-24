from sqlmodel import select

from meal_planner.models import DietPlan, MealGroup, MealOption, User
from meal_planner.services.auth import create_user
from meal_planner.services.catalog import bulk_update_options
from meal_planner.services.templates import (
    create_patient_plan_from_template,
    create_template_from_plan,
    templates_for,
)


def _breakfast_chicken(session, plan_id: int) -> MealOption:
    group = session.exec(select(MealGroup).where(
        MealGroup.plan_id == plan_id,
        MealGroup.meal_type == "breakfast",
        MealGroup.name == "Protein",
    )).first()
    return session.exec(select(MealOption).where(
        MealOption.group_id == group.id,
        MealOption.name == "Chicken breast",
    )).first()


def test_reusable_template_copies_structure_but_keeps_patient_data_independent(session):
    nutritionist = session.exec(select(User).where(User.role == "nutritionist")).first()
    source = session.exec(select(DietPlan).where(DietPlan.is_template == False)).first()  # noqa: E712
    template = create_template_from_plan(session, source.id, nutritionist.id, "Athlete baseline")

    assert template.is_template is True
    assert [saved.name for saved in templates_for(session, nutritionist.id)] == ["Athlete baseline"]

    patient = create_user(session, "template-patient@example.com", "Template Patient", "secret123", "patient")
    copied = create_patient_plan_from_template(session, patient, nutritionist, template.id)
    source_chicken = _breakfast_chicken(session, source.id)
    template_chicken = _breakfast_chicken(session, template.id)
    copied_chicken = _breakfast_chicken(session, copied.id)

    assert len(session.exec(select(MealGroup).where(MealGroup.plan_id == copied.id)).all()) == 11
    assert (source_chicken.quantity, template_chicken.quantity, copied_chicken.quantity) == (90, 90, 90)
    assert len({source_chicken.id, template_chicken.id, copied_chicken.id}) == 3

    bulk_update_options(session, copied.id, [(copied_chicken.id, 120, "g")])
    session.refresh(source_chicken)
    session.refresh(template_chicken)
    session.refresh(copied_chicken)
    assert (source_chicken.quantity, template_chicken.quantity, copied_chicken.quantity) == (90, 90, 120)
