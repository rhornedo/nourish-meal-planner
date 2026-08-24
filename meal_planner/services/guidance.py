from datetime import date

from sqlmodel import Session, select

from ..models import GuidanceCheckin, PatientGuidance


class GuidanceError(ValueError):
    pass


def guidance_for(
    session: Session, plan_id: int, category: str | None = None
) -> list[PatientGuidance]:
    statement = select(PatientGuidance).where(
        PatientGuidance.plan_id == plan_id,
        PatientGuidance.active == True,  # noqa: E712
    )
    if category:
        statement = statement.where(PatientGuidance.category == category)
    return list(session.exec(statement.order_by(PatientGuidance.sort_order, PatientGuidance.id)).all())


def save_guidance(
    session: Session,
    plan_id: int,
    category: str,
    title: str,
    details: str = "",
    schedule: str = "",
    guidance_id: int | None = None,
) -> PatientGuidance:
    category = category.strip().lower()
    title = title.strip()
    if category not in {"exercise", "advice"}:
        raise GuidanceError("Choose Exercise or Advice.")
    if not title:
        raise GuidanceError("A title is required.")
    if guidance_id:
        item = session.get(PatientGuidance, guidance_id)
        if not item or item.plan_id != plan_id:
            raise GuidanceError("This guidance item does not belong to the patient plan.")
    else:
        item = PatientGuidance(plan_id=plan_id, category=category, title=title)
    item.category = category
    item.title = title
    item.details = details.strip()
    item.schedule = schedule.strip()
    session.add(item)
    session.commit()
    session.refresh(item)
    return item


def delete_guidance(session: Session, plan_id: int, guidance_id: int) -> None:
    item = session.get(PatientGuidance, guidance_id)
    if not item or item.plan_id != plan_id:
        raise GuidanceError("This guidance item does not belong to the patient plan.")
    for checkin in session.exec(select(GuidanceCheckin).where(
        GuidanceCheckin.guidance_id == guidance_id
    )).all():
        session.delete(checkin)
    session.delete(item)
    session.commit()


def completed_guidance_ids(session: Session, plan_id: int, day: date) -> set[int]:
    valid_ids = {item.id for item in guidance_for(session, plan_id)}
    return {
        checkin.guidance_id
        for checkin in session.exec(select(GuidanceCheckin).where(
            GuidanceCheckin.completed_on == day
        )).all()
        if checkin.guidance_id in valid_ids
    }


def set_guidance_checkin(
    session: Session, guidance_id: int, day: date, completed: bool
) -> None:
    item = session.get(PatientGuidance, guidance_id)
    if not item or not item.active:
        raise GuidanceError("This guidance item is no longer available.")
    existing = session.get(GuidanceCheckin, (guidance_id, day))
    if completed and not existing:
        session.add(GuidanceCheckin(guidance_id=guidance_id, completed_on=day))
    elif not completed and existing:
        session.delete(existing)
    session.commit()
