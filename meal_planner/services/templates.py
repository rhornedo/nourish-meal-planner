from sqlmodel import Session, select

from ..models import DietPlan, MealGroup, MealOption, User


class TemplateError(ValueError):
    pass


def _copy_rules(session: Session, source: DietPlan, target: DietPlan) -> None:
    groups = session.exec(
        select(MealGroup).where(MealGroup.plan_id == source.id).order_by(MealGroup.sort_order)
    ).all()
    for group in groups:
        copied_group = MealGroup(
            plan_id=target.id,
            meal_type=group.meal_type,
            name=group.name,
            required=group.required,
            sort_order=group.sort_order,
        )
        session.add(copied_group)
        session.flush()
        for option in group.options:
            session.add(MealOption(
                group_id=copied_group.id,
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


def templates_for(session: Session, nutritionist_id: int | None = None) -> list[DietPlan]:
    statement = select(DietPlan).where(DietPlan.is_template == True)  # noqa: E712
    if nutritionist_id is not None:
        statement = statement.where(DietPlan.nutritionist_id == nutritionist_id)
    return list(session.exec(statement.order_by(DietPlan.name)).all())


def create_template_from_plan(
    session: Session, source_plan_id: int, nutritionist_id: int, name: str
) -> DietPlan:
    source = session.get(DietPlan, source_plan_id)
    if not source or source.is_template:
        raise TemplateError("Choose a valid patient plan.")
    if not name.strip():
        raise TemplateError("Template name is required.")
    template = DietPlan(
        name=name.strip(),
        patient_name="Reusable template",
        nutritionist_id=nutritionist_id,
        active=False,
        is_template=True,
        seed_version=source.seed_version,
    )
    session.add(template)
    session.flush()
    _copy_rules(session, source, template)
    session.commit()
    session.refresh(template)
    return template


def create_patient_plan_from_template(
    session: Session,
    patient: User,
    nutritionist: User | None,
    template_id: int,
) -> DietPlan:
    template = session.get(DietPlan, template_id)
    if not template or not template.is_template:
        raise TemplateError("Choose a valid reusable template.")
    existing = session.exec(select(DietPlan).where(
        DietPlan.patient_id == patient.id,
        DietPlan.active == True,  # noqa: E712
        DietPlan.is_template == False,  # noqa: E712
    )).first()
    if existing:
        raise TemplateError("This patient already has an active plan.")
    plan = DietPlan(
        name=f"{patient.full_name}'s plan",
        patient_name=patient.full_name,
        patient_id=patient.id,
        nutritionist_id=nutritionist.id if nutritionist else template.nutritionist_id,
        active=True,
        is_template=False,
        seed_version=template.seed_version,
    )
    session.add(plan)
    session.flush()
    _copy_rules(session, template, plan)
    session.commit()
    session.refresh(plan)
    return plan
