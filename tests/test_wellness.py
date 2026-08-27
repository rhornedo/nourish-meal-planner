from sqlmodel import select

from meal_planner.models import (
    DietPlan,
    ExerciseCatalogItem,
    PatientGuidance,
    PatientReminder,
    PatientWorkout,
    PatientWorkoutExercise,
    StandardReminder,
    User,
)
from meal_planner.services.wellness import (
    add_workout_exercise,
    apply_exercise_block_template,
    apply_reminder_template,
    copy_patient_reminder,
    create_workout,
    create_workout_from_template,
    deactivate_standard_reminder,
    duplicate_workout,
    ensure_wellness_data,
    exercise_catalog,
    move_workout_exercise_position,
    save_exercise,
    save_exercise_block_as_template,
    save_patient_reminder,
    save_patient_reminder_as_template,
    save_standard_reminder,
    save_workout_as_template,
    standard_reminders,
    transfer_workout_exercise,
    update_workout_exercise,
    workout_items,
    workouts_for_plan,
)


def _patient_plan(session) -> DietPlan:
    return session.exec(select(DietPlan).where(
        DietPlan.patient_id.is_not(None),
        DietPlan.is_template == False,  # noqa: E712
    )).first()


def _nutritionist(session) -> User:
    return session.exec(select(User).where(User.role == "nutritionist")).first()


def test_patient_prescription_is_a_safe_snapshot_and_can_be_reordered(session):
    plan = _patient_plan(session)
    actor = _nutritionist(session)
    squat = save_exercise(
        session, "Test squat", "Quadriceps", "Dumbbell", "Keep the chest tall.",
        4, "8–10", 90, actor.id,
    )
    row = save_exercise(
        session, "Test row", "Back", "Cable", "Drive elbows back.",
        3, "12", 60, actor.id,
    )
    workout = create_workout(session, plan.id, "Strength A", "Monday")
    first = add_workout_exercise(session, workout.id, squat.id)
    second = add_workout_exercise(session, workout.id, row.id, 5, "6", 120, "Patient override")
    saved_explanation = second.explanation

    # Updating a catalog default never silently changes an existing prescription.
    save_exercise(
        session, "Test row", "Back", "Cable", "New library cue", 2, "20", 30,
        actor.id, row.id, explanation="A newly edited catalog explanation.",
    )
    session.refresh(second)
    assert (second.sets, second.reps, second.rest_seconds, second.notes) == (
        5, "6", 120, "Patient override"
    )
    assert second.explanation == saved_explanation

    move_workout_exercise_position(session, second.id, -1)
    assert [item.id for item in workout_items(session, workout.id)] == [second.id, first.id]

    updated = update_workout_exercise(session, second.id, 4, "8 per side", 75, "Controlled tempo")
    assert (updated.sets, updated.reps, updated.rest_seconds) == (4, "8 per side", 75)


def test_workouts_duplicate_transfer_and_templates_remain_independent(session):
    plan = _patient_plan(session)
    actor = _nutritionist(session)
    exercise = save_exercise(session, "Test press", "Chest", "Machine", "", 3, "10", 60, actor.id)
    source = create_workout(session, plan.id, "Push day", "Tuesday")
    item = add_workout_exercise(session, source.id, exercise.id)

    duplicate = duplicate_workout(session, source.id)
    assert duplicate.name == "Push day copy"
    assert len(workout_items(session, duplicate.id)) == 1

    moved_copy = transfer_workout_exercise(session, item.id, duplicate.id, "copy")
    assert moved_copy.workout_id == duplicate.id
    assert len(workout_items(session, source.id)) == 1
    assert len(workout_items(session, duplicate.id)) == 2

    template = save_workout_as_template(session, source.id, "Reusable push", actor.id)
    applied = create_workout_from_template(session, plan.id, template.id, "Friday")
    applied_item = workout_items(session, applied.id)[0]
    update_workout_exercise(session, applied_item.id, 5, "5", 180, "Heavy patient version")

    # The source and existing duplicate are not linked to the newly applied copy.
    assert workout_items(session, source.id)[0].sets == 3
    assert workout_items(session, duplicate.id)[0].sets == 3
    assert workout_items(session, applied.id)[0].sets == 5


def test_muscle_group_block_template_can_be_applied_to_another_patient_workout(session):
    plan = _patient_plan(session)
    actor = _nutritionist(session)
    press = save_exercise(
        session, "Block press", "Chest", "Dumbbells", "Lower with control.",
        3, "10", 75, actor.id, explanation="A horizontal dumbbell pressing exercise.",
    )
    fly = save_exercise(
        session, "Block fly", "Chest", "Cable", "Keep a soft elbow.",
        3, "12", 60, actor.id, explanation="A cable chest adduction exercise.",
    )
    source = create_workout(session, plan.id, "Source push")
    add_workout_exercise(session, source.id, press.id)
    add_workout_exercise(session, source.id, fly.id)
    template = save_exercise_block_as_template(
        session, source.id, "Chest", "Reusable chest block", actor.id
    )

    destination = create_workout(session, plan.id, "Destination workout")
    created = apply_exercise_block_template(session, destination.id, template.id)
    assert template.template_kind == "exercise_block"
    assert [item.exercise_name for item in created] == ["Block press", "Block fly"]
    assert created[0].explanation == "A horizontal dumbbell pressing exercise."
    assert len(workout_items(session, source.id)) == 2


def test_standard_reminders_are_clinic_wide_and_do_not_require_checkins(session):
    actor = _nutritionist(session)
    reminder = save_standard_reminder(
        session, "Test standard reminder", "Visible to every active patient.", actor.id
    )
    assert reminder.id in [item.id for item in standard_reminders(session)]

    deactivate_standard_reminder(session, reminder.id)
    assert reminder.id not in [item.id for item in standard_reminders(session)]
    assert session.exec(select(StandardReminder).where(StandardReminder.id == reminder.id)).one().active is False


def test_patient_reminders_can_be_templated_and_copied_independently(session):
    actor = _nutritionist(session)
    plans = list(session.exec(select(DietPlan).where(
        DietPlan.is_template == False,  # noqa: E712
    )).all())
    source_plan = plans[0]
    destination = DietPlan(name="Second plan", patient_name="Second patient")
    session.add(destination)
    session.commit()
    session.refresh(destination)

    reminder = save_patient_reminder(
        session, source_plan.id, "Prepare shoes", "Place training shoes by the door."
    )
    template = save_patient_reminder_as_template(session, reminder.id, actor.id)
    applied = apply_reminder_template(session, destination.id, template.id)
    copied = copy_patient_reminder(session, reminder.id, destination.id)

    reminder.details = "Edited only on the source patient."
    session.add(reminder)
    session.commit()
    assert applied.details == "Place training shoes by the door."
    assert copied.details == "Place training shoes by the door."
    assert len(session.exec(select(PatientReminder).where(
        PatientReminder.plan_id == destination.id
    )).all()) == 2


def test_legacy_wellness_conversion_is_idempotent(session):
    plan = _patient_plan(session)
    session.add(PatientGuidance(
        plan_id=plan.id, category="exercise", title="Legacy strength day",
        schedule="Monday", details="Cable row: 4 x 10, rest 90 sec\nGoblet squat: 3 x 12, rest 2 min",
    ))
    session.commit()
    legacy_count = len(session.exec(select(PatientGuidance).where(
        PatientGuidance.plan_id == plan.id,
        PatientGuidance.category == "exercise",
    )).all())
    assert legacy_count > 0

    ensure_wellness_data(session)
    first_workouts = workouts_for_plan(session, plan.id)
    first_item_count = len(session.exec(select(PatientWorkoutExercise).join(
        PatientWorkout, PatientWorkoutExercise.workout_id == PatientWorkout.id
    ).where(PatientWorkout.plan_id == plan.id)).all())
    assert len(first_workouts) == legacy_count
    assert first_item_count > 0
    assert len(exercise_catalog(session)) >= 12

    ensure_wellness_data(session)
    assert len(workouts_for_plan(session, plan.id)) == len(first_workouts)
    assert len(session.exec(select(PatientWorkoutExercise).join(
        PatientWorkout, PatientWorkoutExercise.workout_id == PatientWorkout.id
    ).where(PatientWorkout.plan_id == plan.id)).all()) == first_item_count
