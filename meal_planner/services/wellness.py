import re

from sqlalchemy import or_
from sqlmodel import Session, select

from ..models import (
    DietPlan,
    ExerciseCatalogItem,
    PatientGuidance,
    PatientReminder,
    PatientWorkout,
    PatientWorkoutExercise,
    ReminderTemplate,
    StandardReminder,
    WorkoutTemplate,
    WorkoutTemplateExercise,
)


class WellnessError(ValueError):
    pass


DEFAULT_REMINDERS = [
    ("Measure foods accurately", "Use a measuring cup and an electronic kitchen scale when the plan calls for exact amounts."),
    ("Prepare meals ahead", "Prepare meals ahead of work or school so the prescribed food is available when you need it."),
    ("Weigh meats after cooking", "Weigh chicken, meat, fish, and seafood after cooking and before adding sauce or broth."),
    ("Drink at least 3 L of water", "Drink at least 3 L of plain water during the day and increase it after intense physical activity."),
    ("Manage cravings between meals", "Use only the optional foods and drinks approved in the plan when cravings appear."),
    ("Eat calmly without screens", "Eat slowly for at least 20 minutes without phones, television, or other screens."),
    ("Use only foods in the plan", "Avoid foods and products outside the plan unless the nutritionist specifically approves them."),
]


STARTER_EXERCISES = [
    ("Push-up", "Chest", "Bodyweight", 3, "8–15", 90),
    ("Incline dumbbell press", "Chest", "Dumbbells + bench", 3, "8–12", 120),
    ("Lat pulldown", "Back", "Cable machine", 4, "10–12", 120),
    ("Seated row", "Back", "Cable or plate-loaded machine", 4, "8–12", 120),
    ("Dumbbell lateral raise", "Shoulders", "Dumbbells", 3, "12–15", 90),
    ("Overhead triceps extension", "Triceps", "Cable + rope", 3, "10–12", 90),
    ("Dumbbell hammer curl", "Biceps", "Dumbbells", 3, "10–12", 90),
    ("Goblet squat", "Quadriceps", "Dumbbell or kettlebell", 4, "8–12", 120),
    ("Bulgarian split squat", "Quadriceps + glutes", "Dumbbells + bench", 4, "8–12 per side", 120),
    ("Romanian deadlift", "Hamstrings + glutes", "Dumbbells or barbell", 3, "8–12", 120),
    ("Standing calf raise", "Calves", "Bodyweight or dumbbells", 4, "12–18", 90),
    ("Cable abdominal crunch", "Core", "Cable machine", 4, "12–15", 90),
]

STARTER_EXERCISE_DETAILS = {
    "Push-up": (
        "A bodyweight pressing exercise that trains the chest, shoulders, triceps, and trunk control.",
        "Keep your body in one line, lower with control, and press the floor away without letting the hips sag.",
    ),
    "Incline dumbbell press": (
        "A chest press performed on an inclined bench, with extra emphasis on the upper chest and front shoulders.",
        "Keep both feet planted, shoulder blades supported by the bench, and lower the dumbbells with control.",
    ),
    "Lat pulldown": (
        "A vertical pulling exercise for the latissimus dorsi and other upper-back muscles.",
        "Sit tall, pull the bar toward the upper chest, and avoid leaning back or pulling behind the neck.",
    ),
    "Seated row": (
        "A horizontal pulling exercise for the middle back, lats, and rear shoulders.",
        "Keep the torso steady and draw the elbows back without shrugging or rounding the lower back.",
    ),
    "Dumbbell lateral raise": (
        "A shoulder exercise that raises the arms to the sides to train the lateral deltoids.",
        "Use light control, keep a soft bend in the elbows, and stop near shoulder height without shrugging.",
    ),
    "Overhead triceps extension": (
        "An elbow-extension exercise that trains the triceps with the arms positioned overhead.",
        "Keep the ribs controlled and elbows pointed forward while extending without forcing the shoulder position.",
    ),
    "Dumbbell hammer curl": (
        "An arm curl using a neutral grip to train the biceps, brachialis, and forearms.",
        "Keep the elbows close to the body and avoid swinging the torso as the dumbbells rise and lower.",
    ),
    "Goblet squat": (
        "A squat holding one weight at the chest to train the thighs, glutes, and trunk.",
        "Keep the whole foot grounded, brace the trunk, and squat only as deep as you can control comfortably.",
    ),
    "Bulgarian split squat": (
        "A rear-foot-elevated single-leg squat that trains the quadriceps and glutes one side at a time.",
        "Use a stable bench, keep the front foot planted, and lower vertically with the knee tracking over the toes.",
    ),
    "Romanian deadlift": (
        "A hip-hinge exercise that trains the hamstrings, glutes, and back muscles that stabilize the torso.",
        "Push the hips back with a neutral spine and keep the weight close; stop before the back begins to round.",
    ),
    "Standing calf raise": (
        "An ankle-extension exercise that trains the calf muscles.",
        "Rise through the ball of the foot, pause at the top, and lower under control while using support for balance.",
    ),
    "Cable abdominal crunch": (
        "A resisted trunk-flexion exercise that trains the abdominal muscles.",
        "Move through the trunk rather than pulling with the arms, keep the hips steady, and use a comfortable range.",
    ),
}


def default_exercise_explanation(name: str, muscle_group: str, equipment: str = "") -> str:
    method = f" using {equipment}" if equipment else ""
    return (
        f"{name} is an exercise{method} that primarily trains {muscle_group or 'the full body'}. "
        "Ask your care team to demonstrate the setup if it is unfamiliar."
    )


def classify_muscle_group(name: str, workout_name: str = "") -> str:
    text = f"{name} {workout_name}".lower()
    matches = []
    rules = (
        ("Core", ("abdominal", "crunch", "twist", "core")),
        ("Chest", ("chest", "push-up", "push up", "pectoral", "fly", "crossover", "press")),
        ("Back", ("pulldown", "lat ", "row", "t-row")),
        ("Shoulders", ("lateral raise", "front raise", "upright row", "katana", "shoulder")),
        ("Triceps", ("triceps",)),
        ("Biceps", ("curl", "biceps")),
        ("Quadriceps", ("quad", "leg extension", "pistol squat", "step-up", "step up", "goblet squat")),
        ("Hamstrings", ("romanian deadlift", "hamstring")),
        ("Glutes", ("glute", "hip extension", "hip abduction", "kickback", "sumo deadlift", "bulgarian")),
        ("Calves", ("calf",)),
    )
    for label, keywords in rules:
        if any(keyword in text for keyword in keywords):
            matches.append(label)
    if not matches:
        if "lower" in text or "leg" in text:
            return "Lower body"
        if "pull" in text:
            return "Back + biceps"
        if "push" in text:
            return "Chest + shoulders"
        return "Full body"
    return " + ".join(matches[:2])


def infer_equipment(name: str) -> str:
    text = name.lower()
    if "cable" in text or "pulley" in text:
        return "Cable machine"
    if "dumbbell" in text:
        return "Dumbbells"
    if "barbell" in text:
        return "Barbell"
    if "plate-loaded" in text or "machine" in text or "leg extension" in text:
        return "Machine"
    if "rope" in text:
        return "Cable + rope"
    if "push-up" in text or "pistol squat" in text:
        return "Bodyweight"
    return ""


def parse_prescription(text: str) -> tuple[int, str, int]:
    schemes = re.findall(r"(\d+)\s*[x×]\s*(\d+)(?:\s*(per side|heavy|lighter))?", text, re.I)
    if schemes:
        sets = sum(int(scheme[0]) for scheme in schemes)
        reps = " / ".join(
            f"{scheme[1]}{f' {scheme[2]}' if scheme[2] else ''}" for scheme in schemes
        )
    else:
        sets, reps = 3, "As prescribed"
    rest_seconds = 60
    clock = re.search(r"rest\s+(\d+):(\d+)", text, re.I)
    minutes = re.search(r"rest\s+(\d+(?:\.\d+)?)\s*min", text, re.I)
    seconds = re.search(r"rest\s+(\d+)\s*sec", text, re.I)
    if clock:
        rest_seconds = int(clock.group(1)) * 60 + int(clock.group(2))
    elif minutes:
        rest_seconds = round(float(minutes.group(1)) * 60)
    elif seconds:
        rest_seconds = int(seconds.group(1))
    return max(1, sets), reps, max(0, rest_seconds)


def _exercise_name_and_prescription(line: str) -> tuple[str, str]:
    cleaned = line.strip().rstrip(".")
    match = re.match(r"^(.*?):\s*(?=\d+\s*[x×])(.+)$", cleaned, re.I)
    if match:
        return match.group(1).strip(), match.group(2).strip()
    if ":" in cleaned:
        name, prescription = cleaned.split(":", 1)
        return name.strip(), prescription.strip()
    return cleaned, ""


def exercise_catalog(
    session: Session, muscle_group: str | None = None, include_inactive: bool = False
) -> list[ExerciseCatalogItem]:
    statement = select(ExerciseCatalogItem)
    if not include_inactive:
        statement = statement.where(ExerciseCatalogItem.active == True)  # noqa: E712
    if muscle_group:
        statement = statement.where(ExerciseCatalogItem.muscle_group == muscle_group)
    return list(session.exec(statement.order_by(
        ExerciseCatalogItem.muscle_group, ExerciseCatalogItem.name
    )).all())


def save_exercise(
    session: Session,
    name: str,
    muscle_group: str,
    equipment: str = "",
    instructions: str = "",
    default_sets: int = 3,
    default_reps: str = "10",
    default_rest_seconds: int = 60,
    created_by_id: int | None = None,
    exercise_id: int | None = None,
    explanation: str = "",
) -> ExerciseCatalogItem:
    name = name.strip()
    muscle_group = muscle_group.strip()
    default_reps = default_reps.strip()
    if not name or not muscle_group:
        raise WellnessError("Exercise name and muscle group are required.")
    if int(default_sets or 0) < 1 or not default_reps or int(default_rest_seconds or 0) < 0:
        raise WellnessError("Enter positive sets, repetitions, and a non-negative rest time.")
    if exercise_id:
        exercise = session.get(ExerciseCatalogItem, exercise_id)
        if not exercise:
            raise WellnessError("Exercise not found.")
    else:
        duplicate = next(
            (item for item in exercise_catalog(session, include_inactive=True)
             if item.name.casefold() == name.casefold()),
            None,
        )
        exercise = duplicate or ExerciseCatalogItem(name=name, muscle_group=muscle_group)
    exercise.name = name
    exercise.muscle_group = muscle_group
    exercise.equipment = equipment.strip()
    exercise.explanation = explanation.strip() or default_exercise_explanation(
        name, muscle_group, equipment.strip()
    )
    exercise.instructions = instructions.strip() or "Use a controlled, pain-free range of motion and stop if you feel pain."
    exercise.default_sets = int(default_sets)
    exercise.default_reps = default_reps
    exercise.default_rest_seconds = int(default_rest_seconds)
    exercise.created_by_id = exercise.created_by_id or created_by_id
    exercise.active = True
    session.add(exercise)
    session.commit()
    session.refresh(exercise)
    return exercise


def deactivate_exercise(session: Session, exercise_id: int) -> None:
    exercise = session.get(ExerciseCatalogItem, exercise_id)
    if not exercise:
        raise WellnessError("Exercise not found.")
    exercise.active = False
    session.add(exercise)
    session.commit()


def workouts_for_plan(session: Session, plan_id: int) -> list[PatientWorkout]:
    return list(session.exec(select(PatientWorkout).where(
        PatientWorkout.plan_id == plan_id,
        PatientWorkout.active == True,  # noqa: E712
    ).order_by(PatientWorkout.sort_order, PatientWorkout.id)).all())


def workout_items(session: Session, workout_id: int) -> list[PatientWorkoutExercise]:
    return list(session.exec(select(PatientWorkoutExercise).where(
        PatientWorkoutExercise.workout_id == workout_id
    ).order_by(PatientWorkoutExercise.sort_order, PatientWorkoutExercise.id)).all())


def create_workout(
    session: Session, plan_id: int, name: str, schedule: str = "", description: str = ""
) -> PatientWorkout:
    if not session.get(DietPlan, plan_id):
        raise WellnessError("Patient plan not found.")
    name = name.strip()
    if not name:
        raise WellnessError("Workout name is required.")
    existing = workouts_for_plan(session, plan_id)
    workout = PatientWorkout(
        plan_id=plan_id, name=name, schedule=schedule.strip(),
        description=description.strip(), sort_order=len(existing),
    )
    session.add(workout)
    session.commit()
    session.refresh(workout)
    return workout


def update_workout(
    session: Session, workout_id: int, name: str, schedule: str = "", description: str = ""
) -> PatientWorkout:
    workout = session.get(PatientWorkout, workout_id)
    if not workout or not workout.active:
        raise WellnessError("Workout not found.")
    if not name.strip():
        raise WellnessError("Workout name is required.")
    workout.name = name.strip()
    workout.schedule = schedule.strip()
    workout.description = description.strip()
    session.add(workout)
    session.commit()
    session.refresh(workout)
    return workout


def delete_workout(session: Session, workout_id: int) -> None:
    workout = session.get(PatientWorkout, workout_id)
    if not workout:
        raise WellnessError("Workout not found.")
    for item in workout_items(session, workout_id):
        session.delete(item)
    session.delete(workout)
    session.commit()


def move_workout_position(session: Session, workout_id: int, direction: int) -> None:
    workout = session.get(PatientWorkout, workout_id)
    if not workout:
        raise WellnessError("Workout not found.")
    workouts = workouts_for_plan(session, workout.plan_id)
    index = next((i for i, item in enumerate(workouts) if item.id == workout_id), -1)
    target = index + (-1 if direction < 0 else 1)
    if index < 0 or target < 0 or target >= len(workouts):
        return
    workouts[index].sort_order, workouts[target].sort_order = (
        workouts[target].sort_order, workouts[index].sort_order
    )
    session.add(workouts[index])
    session.add(workouts[target])
    session.commit()


def _copy_patient_item(
    item: PatientWorkoutExercise, workout_id: int, sort_order: int
) -> PatientWorkoutExercise:
    return PatientWorkoutExercise(
        workout_id=workout_id, exercise_id=item.exercise_id,
        exercise_name=item.exercise_name, muscle_group=item.muscle_group,
        equipment=item.equipment, explanation=item.explanation,
        sets=item.sets, reps=item.reps,
        rest_seconds=item.rest_seconds, notes=item.notes, sort_order=sort_order,
    )


def duplicate_workout(session: Session, workout_id: int) -> PatientWorkout:
    source = session.get(PatientWorkout, workout_id)
    if not source:
        raise WellnessError("Workout not found.")
    duplicate = create_workout(
        session, source.plan_id, f"{source.name} copy", source.schedule, source.description
    )
    for order, item in enumerate(workout_items(session, source.id)):
        session.add(_copy_patient_item(item, duplicate.id, order))
    session.commit()
    return duplicate


def add_workout_exercise(
    session: Session,
    workout_id: int,
    exercise_id: int,
    sets: int | None = None,
    reps: str | None = None,
    rest_seconds: int | None = None,
    notes: str = "",
) -> PatientWorkoutExercise:
    workout = session.get(PatientWorkout, workout_id)
    exercise = session.get(ExerciseCatalogItem, exercise_id)
    if not workout or not exercise or not exercise.active:
        raise WellnessError("Choose an active workout and exercise.")
    items = workout_items(session, workout_id)
    item = PatientWorkoutExercise(
        workout_id=workout_id, exercise_id=exercise.id,
        exercise_name=exercise.name, muscle_group=exercise.muscle_group,
        equipment=exercise.equipment, explanation=exercise.explanation,
        sets=int(sets if sets is not None else exercise.default_sets),
        reps=(reps if reps is not None else exercise.default_reps).strip(),
        rest_seconds=int(rest_seconds if rest_seconds is not None else exercise.default_rest_seconds),
        notes=notes.strip() or exercise.instructions,
        sort_order=len(items),
    )
    if item.sets < 1 or not item.reps or item.rest_seconds < 0:
        raise WellnessError("Enter valid sets, repetitions, and rest time.")
    session.add(item)
    session.commit()
    session.refresh(item)
    return item


def update_workout_exercise(
    session: Session,
    item_id: int,
    sets: int,
    reps: str,
    rest_seconds: int,
    notes: str = "",
    muscle_group: str | None = None,
) -> PatientWorkoutExercise:
    item = session.get(PatientWorkoutExercise, item_id)
    if not item:
        raise WellnessError("Workout exercise not found.")
    if int(sets or 0) < 1 or not reps.strip() or int(rest_seconds or 0) < 0:
        raise WellnessError("Enter valid sets, repetitions, and rest time.")
    item.sets = int(sets)
    item.reps = reps.strip()
    item.rest_seconds = int(rest_seconds)
    item.notes = notes.strip()
    if muscle_group is not None and muscle_group.strip():
        item.muscle_group = muscle_group.strip()
    session.add(item)
    session.commit()
    session.refresh(item)
    return item


def delete_workout_exercise(session: Session, item_id: int) -> None:
    item = session.get(PatientWorkoutExercise, item_id)
    if not item:
        raise WellnessError("Workout exercise not found.")
    session.delete(item)
    session.commit()


def move_workout_exercise_position(session: Session, item_id: int, direction: int) -> None:
    item = session.get(PatientWorkoutExercise, item_id)
    if not item:
        raise WellnessError("Workout exercise not found.")
    items = workout_items(session, item.workout_id)
    index = next((i for i, candidate in enumerate(items) if candidate.id == item_id), -1)
    target = index + (-1 if direction < 0 else 1)
    if index < 0 or target < 0 or target >= len(items):
        return
    items[index].sort_order, items[target].sort_order = items[target].sort_order, items[index].sort_order
    session.add(items[index])
    session.add(items[target])
    session.commit()


def transfer_workout_exercise(
    session: Session, item_id: int, destination_workout_id: int, mode: str = "copy"
) -> PatientWorkoutExercise:
    item = session.get(PatientWorkoutExercise, item_id)
    source = session.get(PatientWorkout, item.workout_id) if item else None
    destination = session.get(PatientWorkout, destination_workout_id)
    if not item or not source or not destination or source.plan_id != destination.plan_id:
        raise WellnessError("Exercises can only move between workouts in the same patient plan.")
    if mode not in {"copy", "move"}:
        raise WellnessError("Choose Copy or Move.")
    copied = _copy_patient_item(item, destination.id, len(workout_items(session, destination.id)))
    session.add(copied)
    if mode == "move":
        session.delete(item)
    session.commit()
    session.refresh(copied)
    return copied


def workout_templates_for(
    session: Session, actor_id: int, is_admin: bool = False
) -> list[WorkoutTemplate]:
    statement = select(WorkoutTemplate).where(WorkoutTemplate.active == True)  # noqa: E712
    if not is_admin:
        statement = statement.where(or_(
            WorkoutTemplate.is_global == True,  # noqa: E712
            WorkoutTemplate.created_by_id == actor_id,
        ))
    return list(session.exec(statement.order_by(WorkoutTemplate.name)).all())


def template_items(session: Session, template_id: int) -> list[WorkoutTemplateExercise]:
    return list(session.exec(select(WorkoutTemplateExercise).where(
        WorkoutTemplateExercise.template_id == template_id
    ).order_by(WorkoutTemplateExercise.sort_order, WorkoutTemplateExercise.id)).all())


def save_workout_as_template(
    session: Session,
    workout_id: int,
    name: str,
    actor_id: int,
    is_global: bool = False,
) -> WorkoutTemplate:
    workout = session.get(PatientWorkout, workout_id)
    if not workout or not name.strip():
        raise WellnessError("Choose a workout and enter a template name.")
    template = WorkoutTemplate(
        name=name.strip(), description=workout.description,
        template_kind="workout", created_by_id=actor_id, is_global=bool(is_global),
    )
    session.add(template)
    session.flush()
    for order, item in enumerate(workout_items(session, workout.id)):
        session.add(WorkoutTemplateExercise(
            template_id=template.id, exercise_id=item.exercise_id,
            exercise_name=item.exercise_name, muscle_group=item.muscle_group,
            equipment=item.equipment, explanation=item.explanation,
            sets=item.sets, reps=item.reps,
            rest_seconds=item.rest_seconds, notes=item.notes, sort_order=order,
        ))
    session.commit()
    session.refresh(template)
    return template


def save_exercise_block_as_template(
    session: Session,
    workout_id: int,
    muscle_group: str,
    name: str,
    actor_id: int,
    is_global: bool = False,
) -> WorkoutTemplate:
    workout = session.get(PatientWorkout, workout_id)
    source_items = [
        item for item in workout_items(session, workout_id)
        if item.muscle_group == muscle_group
    ] if workout else []
    if not workout or not source_items or not name.strip():
        raise WellnessError("Choose an exercise block and enter a template name.")
    template = WorkoutTemplate(
        name=name.strip(),
        description=f"{muscle_group} block saved from {workout.name}",
        template_kind="exercise_block",
        created_by_id=actor_id,
        is_global=bool(is_global),
    )
    session.add(template)
    session.flush()
    for order, item in enumerate(source_items):
        session.add(WorkoutTemplateExercise(
            template_id=template.id, exercise_id=item.exercise_id,
            exercise_name=item.exercise_name, muscle_group=item.muscle_group,
            equipment=item.equipment, explanation=item.explanation,
            sets=item.sets, reps=item.reps, rest_seconds=item.rest_seconds,
            notes=item.notes, sort_order=order,
        ))
    session.commit()
    session.refresh(template)
    return template


def apply_exercise_block_template(
    session: Session, workout_id: int, template_id: int
) -> list[PatientWorkoutExercise]:
    workout = session.get(PatientWorkout, workout_id)
    template = session.get(WorkoutTemplate, template_id)
    if not workout or not template or not template.active or template.template_kind != "exercise_block":
        raise WellnessError("Choose a patient workout and an active exercise-block template.")
    created = []
    next_order = len(workout_items(session, workout.id))
    for offset, item in enumerate(template_items(session, template.id)):
        copied = PatientWorkoutExercise(
            workout_id=workout.id, exercise_id=item.exercise_id,
            exercise_name=item.exercise_name, muscle_group=item.muscle_group,
            equipment=item.equipment, explanation=item.explanation,
            sets=item.sets, reps=item.reps, rest_seconds=item.rest_seconds,
            notes=item.notes, sort_order=next_order + offset,
        )
        session.add(copied)
        created.append(copied)
    session.commit()
    return created


def create_workout_from_template(
    session: Session, plan_id: int, template_id: int, schedule: str = ""
) -> PatientWorkout:
    template = session.get(WorkoutTemplate, template_id)
    if not template or not template.active or template.template_kind != "workout":
        raise WellnessError("Workout template not found.")
    workout = create_workout(session, plan_id, template.name, schedule, template.description)
    for order, item in enumerate(template_items(session, template.id)):
        session.add(PatientWorkoutExercise(
            workout_id=workout.id, exercise_id=item.exercise_id,
            exercise_name=item.exercise_name, muscle_group=item.muscle_group,
            equipment=item.equipment, explanation=item.explanation,
            sets=item.sets, reps=item.reps,
            rest_seconds=item.rest_seconds, notes=item.notes, sort_order=order,
        ))
    session.commit()
    return workout


def deactivate_workout_template(session: Session, template_id: int) -> None:
    template = session.get(WorkoutTemplate, template_id)
    if not template:
        raise WellnessError("Workout template not found.")
    template.active = False
    session.add(template)
    session.commit()


def reminder_templates_for(
    session: Session, actor_id: int, is_admin: bool = False
) -> list[ReminderTemplate]:
    statement = select(ReminderTemplate).where(ReminderTemplate.active == True)  # noqa: E712
    if not is_admin:
        statement = statement.where(or_(
            ReminderTemplate.is_global == True,  # noqa: E712
            ReminderTemplate.created_by_id == actor_id,
        ))
    return list(session.exec(statement.order_by(ReminderTemplate.title)).all())


def patient_reminders(session: Session, plan_id: int) -> list[PatientReminder]:
    return list(session.exec(select(PatientReminder).where(
        PatientReminder.plan_id == plan_id,
        PatientReminder.active == True,  # noqa: E712
    ).order_by(PatientReminder.sort_order, PatientReminder.id)).all())


def save_patient_reminder(
    session: Session,
    plan_id: int,
    title: str,
    details: str,
    reminder_id: int | None = None,
    template_id: int | None = None,
) -> PatientReminder:
    title = title.strip()
    details = details.strip()
    if not session.get(DietPlan, plan_id) or not title or not details:
        raise WellnessError("Patient plan, reminder title, and details are required.")
    if reminder_id:
        reminder = session.get(PatientReminder, reminder_id)
        if not reminder or reminder.plan_id != plan_id:
            raise WellnessError("Patient reminder not found.")
    else:
        reminder = PatientReminder(
            plan_id=plan_id,
            template_id=template_id,
            sort_order=len(patient_reminders(session, plan_id)),
        )
    reminder.title = title
    reminder.details = details
    reminder.active = True
    session.add(reminder)
    session.commit()
    session.refresh(reminder)
    return reminder


def delete_patient_reminder(session: Session, reminder_id: int) -> None:
    reminder = session.get(PatientReminder, reminder_id)
    if not reminder:
        raise WellnessError("Patient reminder not found.")
    session.delete(reminder)
    session.commit()


def save_reminder_template(
    session: Session,
    title: str,
    details: str,
    actor_id: int,
    is_global: bool = False,
) -> ReminderTemplate:
    title = title.strip()
    details = details.strip()
    if not title or not details:
        raise WellnessError("Reminder template title and details are required.")
    template = ReminderTemplate(
        title=title,
        details=details,
        created_by_id=actor_id,
        is_global=bool(is_global),
    )
    session.add(template)
    session.commit()
    session.refresh(template)
    return template


def save_patient_reminder_as_template(
    session: Session,
    reminder_id: int,
    actor_id: int,
    title: str | None = None,
    is_global: bool = False,
) -> ReminderTemplate:
    reminder = session.get(PatientReminder, reminder_id)
    if not reminder:
        raise WellnessError("Patient reminder not found.")
    return save_reminder_template(
        session, title or reminder.title, reminder.details, actor_id, is_global
    )


def apply_reminder_template(
    session: Session, plan_id: int, template_id: int
) -> PatientReminder:
    template = session.get(ReminderTemplate, template_id)
    if not template or not template.active:
        raise WellnessError("Reminder template not found.")
    return save_patient_reminder(
        session, plan_id, template.title, template.details, template_id=template.id
    )


def copy_patient_reminder(
    session: Session, reminder_id: int, destination_plan_id: int
) -> PatientReminder:
    reminder = session.get(PatientReminder, reminder_id)
    if not reminder:
        raise WellnessError("Patient reminder not found.")
    return save_patient_reminder(
        session, destination_plan_id, reminder.title, reminder.details,
        template_id=reminder.template_id,
    )


def deactivate_reminder_template(session: Session, template_id: int) -> None:
    template = session.get(ReminderTemplate, template_id)
    if not template:
        raise WellnessError("Reminder template not found.")
    template.active = False
    session.add(template)
    session.commit()


def standard_reminders(session: Session, include_inactive: bool = False) -> list[StandardReminder]:
    statement = select(StandardReminder)
    if not include_inactive:
        statement = statement.where(StandardReminder.active == True)  # noqa: E712
    return list(session.exec(statement.order_by(StandardReminder.sort_order, StandardReminder.id)).all())


def save_standard_reminder(
    session: Session,
    title: str,
    details: str,
    actor_id: int | None = None,
    reminder_id: int | None = None,
) -> StandardReminder:
    title = title.strip()
    details = details.strip()
    if not title or not details:
        raise WellnessError("Reminder title and details are required.")
    if reminder_id:
        reminder = session.get(StandardReminder, reminder_id)
        if not reminder:
            raise WellnessError("Reminder not found.")
    else:
        reminder = next(
            (item for item in standard_reminders(session, include_inactive=True)
             if item.title.casefold() == title.casefold()),
            None,
        ) or StandardReminder(sort_order=len(standard_reminders(session, include_inactive=True)))
    reminder.title = title
    reminder.details = details
    reminder.created_by_id = reminder.created_by_id or actor_id
    reminder.active = True
    session.add(reminder)
    session.commit()
    session.refresh(reminder)
    return reminder


def deactivate_standard_reminder(session: Session, reminder_id: int) -> None:
    reminder = session.get(StandardReminder, reminder_id)
    if not reminder:
        raise WellnessError("Reminder not found.")
    reminder.active = False
    session.add(reminder)
    session.commit()


def format_rest(seconds: int) -> str:
    if seconds <= 0:
        return "No timed rest"
    minutes, remainder = divmod(seconds, 60)
    if minutes and remainder:
        return f"{minutes}:{remainder:02d} rest"
    if minutes:
        return f"{minutes} min rest"
    return f"{remainder} sec rest"


def structured_guidance_for_export(session: Session, plan_id: int) -> list[PatientGuidance]:
    workouts = workouts_for_plan(session, plan_id)
    if not workouts:
        return list(session.exec(select(PatientGuidance).where(
            PatientGuidance.plan_id == plan_id,
            PatientGuidance.active == True,  # noqa: E712
        ).order_by(PatientGuidance.sort_order, PatientGuidance.id)).all())
    result: list[PatientGuidance] = []
    for order, workout in enumerate(workouts):
        lines = []
        for item in workout_items(session, workout.id):
            line = f"{item.exercise_name}: {item.sets} set(s) × {item.reps}; {format_rest(item.rest_seconds)}"
            if item.explanation:
                line += f". What it is: {item.explanation}"
            if item.notes:
                line += f". Notes: {item.notes}"
            lines.append(line)
        result.append(PatientGuidance(
            plan_id=plan_id, category="exercise", title=workout.name,
            schedule=workout.schedule, details="\n".join(lines), sort_order=order,
        ))
    reminder_rows = [
        (reminder.title, reminder.details) for reminder in patient_reminders(session, plan_id)
    ] + [
        (reminder.title, reminder.details) for reminder in standard_reminders(session)
    ]
    for offset, (title, details) in enumerate(reminder_rows, start=len(result)):
        result.append(PatientGuidance(
            plan_id=plan_id, category="advice", title=title,
            details=details, schedule="", sort_order=offset,
        ))
    return result


def ensure_wellness_data(session: Session) -> None:
    """Idempotently seed shared data and convert legacy exercise paragraphs."""
    known_exercises = {item.name.casefold(): item for item in exercise_catalog(session, include_inactive=True)}
    for name, group, equipment, sets, reps, rest in STARTER_EXERCISES:
        explanation, instructions = STARTER_EXERCISE_DETAILS[name]
        if name.casefold() not in known_exercises:
            exercise = ExerciseCatalogItem(
                name=name, muscle_group=group, equipment=equipment,
                explanation=explanation, instructions=instructions,
                default_sets=sets, default_reps=reps, default_rest_seconds=rest,
            )
            session.add(exercise)
            session.flush()
            known_exercises[name.casefold()] = exercise

    for exercise in exercise_catalog(session, include_inactive=True):
        details = STARTER_EXERCISE_DETAILS.get(exercise.name)
        if not exercise.explanation:
            exercise.explanation = (
                details[0] if details else default_exercise_explanation(
                    exercise.name, exercise.muscle_group, exercise.equipment
                )
            )
        if not exercise.instructions:
            exercise.instructions = (
                details[1] if details else
                "Use a controlled, pain-free range of motion and stop if you feel pain."
            )
        session.add(exercise)

    for item in session.exec(select(PatientWorkoutExercise)).all():
        if not item.explanation:
            catalog_item = session.get(ExerciseCatalogItem, item.exercise_id) if item.exercise_id else None
            item.explanation = (
                catalog_item.explanation if catalog_item and catalog_item.explanation else
                default_exercise_explanation(item.exercise_name, item.muscle_group, item.equipment)
            )
        if not item.notes:
            catalog_item = session.get(ExerciseCatalogItem, item.exercise_id) if item.exercise_id else None
            item.notes = (
                catalog_item.instructions if catalog_item and catalog_item.instructions else
                "Use a controlled, pain-free range of motion and stop if you feel pain."
            )
        session.add(item)

    for item in session.exec(select(WorkoutTemplateExercise)).all():
        if not item.explanation:
            catalog_item = session.get(ExerciseCatalogItem, item.exercise_id) if item.exercise_id else None
            item.explanation = (
                catalog_item.explanation if catalog_item and catalog_item.explanation else
                default_exercise_explanation(item.exercise_name, item.muscle_group, item.equipment)
            )
        if not item.notes:
            catalog_item = session.get(ExerciseCatalogItem, item.exercise_id) if item.exercise_id else None
            item.notes = (
                catalog_item.instructions if catalog_item and catalog_item.instructions else
                "Use a controlled, pain-free range of motion and stop if you feel pain."
            )
        session.add(item)

    known_reminders = {item.title.casefold(): item for item in standard_reminders(session, include_inactive=True)}
    reminder_sources = list(DEFAULT_REMINDERS)
    for item in session.exec(select(PatientGuidance).where(
        PatientGuidance.category == "advice"
    ).order_by(PatientGuidance.sort_order, PatientGuidance.id)).all():
        reminder_sources.append((item.title, item.details))
    for title, details in reminder_sources:
        if title.casefold() not in known_reminders:
            reminder = StandardReminder(
                title=title, details=details,
                sort_order=len(known_reminders),
            )
            session.add(reminder)
            session.flush()
            known_reminders[title.casefold()] = reminder

    plans = session.exec(select(DietPlan).where(
        DietPlan.is_template == False  # noqa: E712
    )).all()
    for plan in plans:
        if workouts_for_plan(session, plan.id):
            continue
        legacy = session.exec(select(PatientGuidance).where(
            PatientGuidance.plan_id == plan.id,
            PatientGuidance.category == "exercise",
            PatientGuidance.active == True,  # noqa: E712
        ).order_by(PatientGuidance.sort_order, PatientGuidance.id)).all()
        for workout_order, guidance in enumerate(legacy):
            workout = PatientWorkout(
                plan_id=plan.id, name=guidance.title,
                schedule=guidance.schedule, sort_order=workout_order,
            )
            session.add(workout)
            session.flush()
            lines = [line.strip() for line in guidance.details.splitlines() if line.strip()]
            if not lines and guidance.details.strip():
                lines = [part.strip() for part in re.split(r"(?<=\.)\s+(?=[A-Z])", guidance.details) if part.strip()]
            for item_order, line in enumerate(lines):
                name, prescription = _exercise_name_and_prescription(line)
                muscle_group = classify_muscle_group(name, guidance.title)
                sets, reps, rest = parse_prescription(prescription)
                catalog_item = known_exercises.get(name.casefold())
                if not catalog_item:
                    catalog_item = ExerciseCatalogItem(
                        name=name, muscle_group=muscle_group,
                        equipment=infer_equipment(name),
                        explanation=default_exercise_explanation(
                            name, muscle_group, infer_equipment(name)
                        ),
                        instructions=prescription or "Use a controlled, pain-free range of motion and stop if you feel pain.",
                        default_sets=sets, default_reps=reps, default_rest_seconds=rest,
                    )
                    session.add(catalog_item)
                    session.flush()
                    known_exercises[name.casefold()] = catalog_item
                session.add(PatientWorkoutExercise(
                    workout_id=workout.id, exercise_id=catalog_item.id,
                    exercise_name=name, muscle_group=muscle_group,
                    equipment=catalog_item.equipment, explanation=catalog_item.explanation,
                    sets=sets, reps=reps, rest_seconds=rest,
                    notes=prescription or catalog_item.instructions, sort_order=item_order,
                ))
    session.commit()
