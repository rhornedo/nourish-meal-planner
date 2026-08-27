from datetime import date, timedelta
import json
import os
import re

from fastapi import HTTPException
from fastapi.responses import Response
from nicegui import app, ui
from sqlmodel import select

from ..database import get_session
from ..master_catalog import (
    MASTER_BY_KEY, MASTER_CATEGORIES, MASTER_FOODS,
    foods_for_categories, suggested_categories,
)
from ..models import (
    DietPlan, ExerciseCatalogItem, MealGroup, PatientAssignment, PatientGuidance,
    PatientReminder, PatientWorkout, PatientWorkoutExercise, ReminderTemplate,
    StandardReminder, User, WorkoutTemplate,
)
from ..nutrition_catalog import calorie_reference_for, reference_status
from ..seed import create_patient_plan
from ..services.auth import AuthError, assign_patient, authenticate, create_user, update_profile
from ..services.catalog import (
    CatalogError, bulk_update_options, create_group, create_option, delete_group, delete_option,
    move_group_position, transfer_group, update_group, update_option,
)
from ..services.exports import get_pdf_export, register_pdf_export
from ..services.guidance import (
    GuidanceError, completed_guidance_ids, delete_guidance, guidance_for,
    save_guidance, set_guidance_checkin,
)
from ..services.pdf_export import (
    build_formula_pdf, build_grocery_pdf, build_guidance_pdf,
    build_meals_pdf, build_weekly_plan_pdf,
)
from ..services.planner import (
    aggregate_groceries, assign_meal, meals_in_week, meals_on_day, remove_meal, week_start,
)
from ..services.nutrition import option_calories, planned_meals_calories, summarize_calories
from ..services.rules import (
    MealValidationError, generate_meal, groups_for, meal_signature, validate_meal,
)
from ..services.templates import (
    TemplateError, create_patient_plan_from_template, create_template_from_plan, templates_for,
)
from ..services.wellness import (
    WellnessError, add_workout_exercise, create_workout, create_workout_from_template,
    apply_exercise_block_template, apply_reminder_template, copy_patient_reminder,
    deactivate_exercise, deactivate_standard_reminder, deactivate_workout_template,
    deactivate_reminder_template, delete_patient_reminder,
    delete_workout, delete_workout_exercise, duplicate_workout, exercise_catalog,
    format_rest, move_workout_exercise_position, move_workout_position,
    patient_reminders, reminder_templates_for,
    save_exercise, save_standard_reminder, save_workout_as_template,
    save_exercise_block_as_template,
    save_patient_reminder, save_patient_reminder_as_template,
    standard_reminders, structured_guidance_for_export, template_items,
    transfer_workout_exercise, update_workout, update_workout_exercise,
    workout_items, workout_templates_for, workouts_for_plan,
)
from .theme import apply_theme, confirm_dialog, empty_state, shell

MEAL_TYPES = ["breakfast", "lunch", "dinner"]
UNITS = [
    "mg", "g", "kg", "ml", "l", "oz", "fl oz", "piece", "slice", "cup",
    "can", "tbsp", "tsp", "serving", "scoop", "packet", "container", "bunch",
]
PORTION_CHOICES = {
    0: "Not used",
    1.0: "Full (default)",
    1 / 2: "One half (½)",
    1 / 3: "One third (⅓)",
    1 / 4: "One quarter (¼)",
    1 / 5: "One fifth (⅕)",
}
PORTION_SYMBOLS = {
    1 / 5: "⅕",
    1 / 4: "¼",
    1 / 3: "⅓",
    1 / 2: "½",
    1.0: "Full",
}


def display_portion(portion: float) -> str:
    return next(
        (label for value, label in PORTION_SYMBOLS.items() if abs(portion - value) < 1e-6),
        f"{portion:g}x",
    )


def grouped_meal_items(meal) -> list[tuple[str, list]]:
    groups: list[tuple[str, list]] = []
    by_name: dict[str, list] = {}
    for item in meal.items:
        if item.group_name not in by_name:
            by_name[item.group_name] = []
            groups.append((item.group_name, by_name[item.group_name]))
        by_name[item.group_name].append(item)
    return groups


def item_calorie_text(item) -> str:
    calories = getattr(item, "calories_kcal", None)
    return f"≈ {calories:.0f} kcal" if calories is not None else "Calories to verify"


def items_by_muscle_group(items: list[PatientWorkoutExercise]) -> list[tuple[str, list[PatientWorkoutExercise]]]:
    groups: list[tuple[str, list[PatientWorkoutExercise]]] = []
    grouped: dict[str, list[PatientWorkoutExercise]] = {}
    for item in items:
        if item.muscle_group not in grouped:
            grouped[item.muscle_group] = []
            groups.append((item.muscle_group, grouped[item.muscle_group]))
        grouped[item.muscle_group].append(item)
    return groups


def formula_summary(groups: list[MealGroup]) -> str:
    required = [group.name for group in groups if group.required]
    optional = [group.name for group in groups if not group.required]
    summary = " + ".join(required) if required else "No required groups"
    if optional:
        summary += " + " + " / ".join(optional) + " (optional)"
    return summary


def plan_groups(session, plan_id: int) -> list[MealGroup]:
    groups = list(session.exec(
        select(MealGroup).where(MealGroup.plan_id == plan_id).order_by(
            MealGroup.meal_type, MealGroup.sort_order
        )
    ).all())
    for group in groups:
        _ = group.options
    return groups


def notify_error(error: Exception) -> None:
    ui.notify(str(error), type="negative", position="top")


def role_home(role: str) -> str:
    return {"patient": "/today", "nutritionist": "/nutritionist", "admin": "/admin"}.get(role, "/login")


def logged_in_user() -> User | None:
    user_id = app.storage.user.get("user_id")
    if not user_id:
        return None
    with get_session() as session:
        return session.get(User, user_id)


def require_role(*roles: str) -> User | None:
    user = logged_in_user()
    if not user:
        ui.navigate.to("/login")
        return None
    if user.role not in roles:
        ui.navigate.to(role_home(user.role))
        return None
    return user


def active_plan_for(session, patient_id: int) -> DietPlan | None:
    return session.exec(select(DietPlan).where(
        DietPlan.patient_id == patient_id,
        DietPlan.active == True,  # noqa: E712
        DietPlan.is_template == False,  # noqa: E712
    )).first()


@app.get("/api/plan-pdf/{token}")
def plan_pdf_download(token: str) -> Response:
    request = get_pdf_export(token)
    if not request:
        raise HTTPException(status_code=404, detail="This PDF link expired. Create a new export.")
    with get_session() as session:
        plan = session.get(DietPlan, request.plan_id)
        if not plan or plan.patient_id != request.user_id or plan.is_template:
            raise HTTPException(status_code=403, detail="This PDF does not belong to the patient.")
        meals = meals_in_week(session, plan.id, request.start)
        groceries = aggregate_groceries(meals)
        guidance = structured_guidance_for_export(session, plan.id)
        groups = plan_groups(session, plan.id)
        builders = {
            "complete": lambda: build_weekly_plan_pdf(
                plan, request.start, meals, groceries, guidance
            ),
            "meals": lambda: build_meals_pdf(plan, request.start, meals),
            "formula": lambda: build_formula_pdf(plan, groups),
            "wellness": lambda: build_guidance_pdf(plan, guidance),
            "groceries": lambda: build_grocery_pdf(plan, request.start, groceries),
        }
        if request.kind not in builders:
            raise HTTPException(status_code=404, detail="Unknown PDF document.")
        content = builders[request.kind]()
    safe_name = re.sub(r"[^A-Za-z0-9_-]+", "-", plan.patient_name).strip("-") or "patient"
    labels = {
        "complete": "complete-plan", "meals": "planned-meals", "formula": "diet-formula",
        "wellness": "exercise-and-advice", "groceries": "grocery-list",
    }
    filename = f"{safe_name}-{labels[request.kind]}-{request.start:%Y-%m-%d}.pdf"
    return Response(
        content=content,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def pdf_action_buttons(
    plan: DietPlan,
    user: User,
    start: date,
    kind: str = "complete",
    download_label: str = "Download PDF",
    share_label: str = "Share / AirDrop",
) -> None:
    token = register_pdf_export(plan.id, user.id, start, kind)
    url = f"/api/plan-pdf/{token}"
    safe_name = re.sub(r"[^A-Za-z0-9_-]+", "-", plan.patient_name).strip("-") or "patient"
    labels = {
        "complete": "complete-plan", "meals": "planned-meals", "formula": "diet-formula",
        "wellness": "exercise-and-advice", "groceries": "grocery-list",
    }
    filename = f"{safe_name}-{labels[kind]}-{start:%Y-%m-%d}.pdf"
    ui.button(
        download_label, icon="picture_as_pdf",
        on_click=lambda: ui.download(url, filename),
    ).props("outline no-caps")
    share_script = f"""async () => {{
        const url = {json.dumps(url)};
        const filename = {json.dumps(filename)};
        try {{
            const response = await fetch(url);
            if (!response.ok) throw new Error('PDF export failed');
            const blob = await response.blob();
            const file = new File([blob], filename, {{type: 'application/pdf'}});
            if (navigator.share && (!navigator.canShare || navigator.canShare({{files: [file]}}))) {{
                await navigator.share({{title: 'My Nourish Plan', files: [file]}});
                return;
            }}
            const link = document.createElement('a');
            link.href = URL.createObjectURL(blob);
            link.download = filename;
            link.click();
            URL.revokeObjectURL(link.href);
            alert('Native sharing is not available in this browser. The PDF was downloaded; open it in Finder and use Share > AirDrop.');
        }} catch (error) {{
            if (error && error.name === 'AbortError') return;
            alert('Could not open the share sheet. Please use Download PDF instead.');
        }}
    }}"""
    ui.button(share_label, icon="ios_share").props("unelevated no-caps").on(
        "click", js_handler=share_script
    )


def auth_card(title: str, subtitle: str):
    apply_theme()
    with ui.column().classes("min-h-screen w-full items-center justify-center p-4"):
        with ui.card().classes("app-card auth-card w-[min(460px,96vw)] p-7"):
            with ui.row().classes("items-center gap-3 mb-4"):
                with ui.element("div").classes("h-11 w-11 rounded-xl bg-indigo-600 text-white flex items-center justify-center"):
                    ui.icon("restaurant", size="25px")
                with ui.column().classes("gap-0"):
                    ui.label("Nourish Plan").classes("text-xl font-black")
                    ui.label("Meal rules, made practical").classes("text-xs subtle")
            ui.label(title).classes("auth-title text-3xl font-black")
            ui.label(subtitle).classes("subtle mb-3")
            return ui.column().classes("w-full gap-2")


@ui.page("/login")
def login_page() -> None:
    if logged_in_user():
        ui.navigate.to(role_home(logged_in_user().role))
        return
    with auth_card("Welcome back", "Sign in to the workspace for your role."):
        email = ui.input("Email").props("type=email outlined").classes("w-full")
        password = ui.input("Password", password=True, password_toggle_button=True).props("outlined").classes("w-full")

        def sign_in() -> None:
            try:
                with get_session() as session:
                    user = authenticate(session, email.value or "", password.value or "")
                app.storage.user["user_id"] = user.id
                ui.navigate.to(role_home(user.role))
            except AuthError as error:
                notify_error(error)

        ui.button("Sign in", icon="login", on_click=sign_in).props("unelevated no-caps size=lg").classes("w-full mt-2")
        ui.button("Create a patient account", on_click=lambda: ui.navigate.to("/register")).props("flat no-caps").classes("w-full")
        if os.getenv("APP_ENV", "development") == "development":
            with ui.expansion("Demo logins", icon="science").classes("w-full bg-slate-50 rounded-xl"):
                ui.label("Patient: patient@nourish.local / patient1234").classes("text-xs")
                ui.label("Nutritionist: nutritionist@nourish.local / nutrition1234").classes("text-xs")
                ui.label("Admin: admin@nourish.local / admin1234").classes("text-xs")


@ui.page("/register")
def register_page() -> None:
    with auth_card("Create patient account", "Nutritionist access can only be granted by an administrator."):
        name = ui.input("Full name").props("outlined").classes("w-full")
        email = ui.input("Email").props("type=email outlined").classes("w-full")
        password = ui.input("Password", password=True, password_toggle_button=True).props("outlined").classes("w-full")

        def register() -> None:
            try:
                with get_session() as session:
                    user = create_user(session, email.value or "", name.value or "", password.value or "", "patient")
                app.storage.user["user_id"] = user.id
                ui.navigate.to("/")
            except AuthError as error:
                notify_error(error)

        ui.button("Create patient account", icon="person_add", on_click=register).props("unelevated no-caps size=lg").classes("w-full mt-2")
        ui.button("Back to sign in", on_click=lambda: ui.navigate.to("/login")).props("flat no-caps").classes("w-full")


@ui.page("/profile")
def profile_page() -> None:
    user = require_role("patient", "nutritionist", "admin")
    if not user:
        return
    apply_theme()
    shell("profile", "Your profile", "Update your name, sign-in email, or temporary password.", user)
    with ui.column().classes("page-shell app-content pb-14"):
        with ui.card().classes("app-card mobile-card w-full max-w-2xl p-6"):
            ui.badge(user.role.title()).props("outline color=primary")
            name = ui.input("Full name", value=user.full_name).props("outlined").classes("w-full mt-3")
            email = ui.input("Email", value=user.email).props("type=email outlined").classes("w-full")
            current_password = ui.input(
                "Current password", password=True, password_toggle_button=True,
            ).props("outlined").classes("w-full")
            new_password = ui.input(
                "New password (optional)", password=True, password_toggle_button=True,
            ).props("outlined").classes("w-full")
            ui.label("Temporary local passwords should be changed before sharing access.").classes("text-xs subtle")

            def save_profile() -> None:
                try:
                    with get_session() as session:
                        saved = update_profile(
                            session, user.id, email.value or "", name.value or "",
                            current_password.value or "", new_password.value or "",
                        )
                    current_password.value = ""
                    new_password.value = ""
                    ui.notify("Profile updated", type="positive", position="top")
                    if saved.full_name != user.full_name:
                        ui.navigate.to("/profile")
                except AuthError as error:
                    notify_error(error)

            ui.button("Save profile", icon="save", on_click=save_profile).props("unelevated no-caps").classes("self-start mt-2")

            def logout() -> None:
                app.storage.user.clear()
                ui.navigate.to("/login")

            ui.button("Sign out", icon="logout", on_click=logout).props("outline no-caps").classes("mt-3 self-start")


@ui.page("/today")
def today_page() -> None:
    user = require_role("patient")
    if not user:
        return
    apply_theme()
    shell(
        "today", "Today, clearly laid out",
        "See every meal group, exact amount, exercise, and reminder without squeezing it into the weekly grid.", user,
    )
    with get_session() as session:
        plan = active_plan_for(session, user.id)
    if not plan:
        with ui.card().classes("app-card page-shell p-6"):
            empty_state("hourglass_top", "Your plan is not ready yet", "Your nutritionist can create your personal plan and guidance.")
        return
    state = {"day": date.today(), "snapshot": False}

    def generate_for(meal_type: str) -> None:
        try:
            with get_session() as session:
                existing = next(
                    (meal for meal in meals_on_day(session, plan.id, state["day"]) if meal.meal_type == meal_type),
                    None,
                )
                previous = None
                if existing and all(item.option_id for item in existing.items):
                    previous = tuple(sorted(
                        (item.option_id, round(item.portion * 1_000_000)) for item in existing.items
                    ))
                generated = generate_meal(groups_for(session, plan.id, meal_type), previous)
                assign_meal(session, plan.id, state["day"], meal_type, generated)
            ui.notify(f"{meal_type.title()} ready", type="positive", position="top")
            today_dashboard.refresh()
        except MealValidationError as error:
            notify_error(error)

    def generate_missing() -> None:
        try:
            with get_session() as session:
                existing_types = {
                    meal.meal_type for meal in meals_on_day(session, plan.id, state["day"])
                }
                missing = [meal_type for meal_type in MEAL_TYPES if meal_type not in existing_types]
                if not missing:
                    ui.notify("All three meals are already planned", position="top")
                    return
                for meal_type in missing:
                    generated = generate_meal(groups_for(session, plan.id, meal_type))
                    assign_meal(session, plan.id, state["day"], meal_type, generated)
            ui.notify(f"{len(missing)} meal{'s' if len(missing) != 1 else ''} ready", type="positive", position="top")
            today_dashboard.refresh()
        except MealValidationError as error:
            notify_error(error)

    def change_day(offset: int) -> None:
        state["day"] += timedelta(days=offset)
        today_dashboard.refresh()

    def open_in_week(meal_type: str) -> None:
        app.storage.user["planner_day"] = state["day"].isoformat()
        app.storage.user["planner_meal_type"] = meal_type
        ui.navigate.to("/")

    @ui.refreshable
    def today_dashboard() -> None:
        day = state["day"]
        with get_session() as session:
            meals = meals_on_day(session, plan.id, day)
            workouts = workouts_for_plan(session, plan.id)
            workout_entries = [(workout, workout_items(session, workout.id)) for workout in workouts]
            reminders = standard_reminders(session)
            personal_reminders = patient_reminders(session, plan.id)
            all_groups = plan_groups(session, plan.id)
        formula_by_meal = {
            meal_type: formula_summary([
                group for group in all_groups if group.meal_type == meal_type
            ])
            for meal_type in MEAL_TYPES
        }
        meal_count = len(meals)
        day_calories = planned_meals_calories(meals)
        with ui.column().classes("page-shell app-content gap-5 pb-14"):
            with ui.card().classes("app-card mobile-card day-controls w-full p-5 bg-gradient-to-br from-indigo-50 to-white"):
                with ui.row().classes("mobile-stack w-full items-center justify-between gap-4 flex-wrap"):
                    with ui.row().classes("day-controls-inner items-center gap-3"):
                        ui.button(icon="chevron_left", on_click=lambda: change_day(-1)).props("flat round")
                        with ui.column().classes("day-date gap-0 min-w-48 text-center"):
                            ui.label("TODAY" if day == date.today() else day.strftime("%A").upper()).classes("eyebrow")
                            ui.label(day.strftime("%B %d, %Y")).classes("text-2xl font-black")
                        ui.button(icon="chevron_right", on_click=lambda: change_day(1)).props("flat round")
                    with ui.row().classes("day-actions responsive-actions gap-2"):
                        if day != date.today():
                            ui.button("Back to today", on_click=lambda: (state.update(day=date.today()), today_dashboard.refresh())).props("flat no-caps")
                        ui.button(
                            "Screenshot view", icon="photo_camera",
                            on_click=lambda: (state.update(snapshot=True), today_dashboard.refresh()),
                        ).props("outline no-caps")
                        ui.button("Fill missing meals", icon="auto_awesome", on_click=generate_missing).props("unelevated no-caps")
            with ui.grid(columns=3).classes("summary-grid w-full gap-4"):
                for icon, value, label, tint in (
                    ("restaurant_menu", f"{meal_count}/3", "meals ready", "text-indigo-600 bg-indigo-50"),
                    ("local_fire_department", day_calories.label, "planned today", "text-rose-700 bg-rose-50"),
                    ("fitness_center", str(len(workouts)), "workout days", "text-amber-700 bg-amber-50"),
                ):
                    with ui.row().classes("metric p-4 items-center gap-4"):
                        with ui.element("div").classes(f"metric-icon h-11 w-11 rounded-xl flex items-center justify-center {tint}"):
                            ui.icon(icon, size="24px")
                        with ui.column().classes("gap-0"):
                            ui.label(value).classes("metric-value text-2xl font-black")
                            ui.label(label).classes("metric-label text-sm subtle")

            meal_visuals = {
                "breakfast": ("wb_sunny", "from-amber-50", "text-amber-700"),
                "lunch": ("light_mode", "from-teal-50", "text-teal-700"),
                "dinner": ("nights_stay", "from-indigo-50", "text-indigo-700"),
            }
            with ui.grid(columns=3).classes("desktop-meal-grid w-full gap-4 max-lg:grid-cols-1"):
                for meal_type in MEAL_TYPES:
                    meal = next((saved for saved in meals if saved.meal_type == meal_type), None)
                    meal_calories = summarize_calories(meal.items) if meal else None
                    icon, gradient, accent = meal_visuals[meal_type]
                    with ui.card().classes(f"app-card w-full p-5 bg-gradient-to-b {gradient} to-white"):
                        with ui.row().classes("w-full items-center justify-between"):
                            with ui.row().classes("items-center gap-3"):
                                with ui.element("div").classes(f"h-11 w-11 rounded-xl bg-white flex items-center justify-center {accent}"):
                                    ui.icon(icon, size="24px")
                                with ui.column().classes("gap-0"):
                                    ui.label(meal_type.title()).classes("text-xl font-black")
                                    ui.label("Complete formula" if meal else "Not planned yet").classes("text-xs subtle")
                            if meal:
                                with ui.column().classes("items-end gap-1"):
                                    ui.badge("On plan").props("color=positive")
                                    ui.badge(meal_calories.label).props("color=deep-orange-1 text-color=deep-orange-9")
                        with ui.element("div").classes("w-full rounded-xl bg-white/80 border border-indigo-100 p-3 mt-3"):
                            ui.label("YOUR FORMULA").classes("text-[10px] tracking-wider text-indigo-600 font-black")
                            ui.label(formula_by_meal[meal_type]).classes("text-sm font-bold leading-snug")
                        if not meal:
                            empty_state("restaurant", "Choose your meal", "Generate a full-portion suggestion that follows every required group.")
                            ui.button(
                                f"Generate {meal_type}", icon="auto_awesome",
                                on_click=lambda mt=meal_type: generate_for(mt),
                            ).props("unelevated no-caps").classes("w-full")
                            continue
                        ui.separator().classes("my-3")
                        for group_name, items in grouped_meal_items(meal):
                            with ui.column().classes("w-full gap-1 py-2"):
                                ui.label(group_name.upper()).classes("text-[10px] tracking-wider text-indigo-600 font-bold")
                                for item in items:
                                    with ui.row().classes("w-full items-center justify-between gap-2"):
                                        prefix = display_portion(item.portion)
                                        name = item.option_name if prefix == "Full" else f"{prefix} {item.option_name}"
                                        ui.label(name).classes("font-bold min-w-0")
                                        with ui.column().classes("items-end gap-1 shrink-0"):
                                            ui.badge(f"{item.quantity:g} {item.unit}").props("outline color=primary")
                                            ui.label(item_calorie_text(item)).classes("text-[10px] text-rose-700 font-semibold")
                        with ui.row().classes("w-full gap-2 mt-3"):
                            ui.button(
                                "Another full option", icon="refresh",
                                on_click=lambda mt=meal_type: generate_for(mt),
                            ).props("outline no-caps").classes("grow")
                            ui.button(
                                "Fine tune", icon="tune",
                                on_click=lambda mt=meal_type: open_in_week(mt),
                            ).props("flat no-caps")

            with ui.card().classes("nourish-mobile-only mobile-day-card app-card w-full"):
                for meal_type in MEAL_TYPES:
                    meal = next((saved for saved in meals if saved.meal_type == meal_type), None)
                    meal_calories = summarize_calories(meal.items) if meal else None
                    icon, _gradient, accent = meal_visuals[meal_type]
                    with ui.element("section").classes("mobile-meal-section"):
                        with ui.row().classes("w-full items-center justify-between gap-2"):
                            with ui.row().classes("items-center gap-2"):
                                ui.icon(icon, size="20px").classes(accent)
                                ui.label(meal_type.title()).classes("mobile-meal-title font-black")
                            ui.badge("On plan" if meal else "Open").props(
                                "color=positive" if meal else "outline color=grey-7"
                            )
                        if meal_calories:
                            ui.label(meal_calories.label).classes("text-xs text-rose-700 font-black")
                        ui.label(formula_by_meal[meal_type]).classes(
                            "mobile-formula text-indigo-700 font-semibold mt-1"
                        )
                        if not meal:
                            ui.button(
                                f"Generate {meal_type}", icon="auto_awesome",
                                on_click=lambda mt=meal_type: generate_for(mt),
                            ).props("unelevated dense no-caps").classes("w-full mt-2")
                            continue
                        with ui.element("div").classes("mobile-food-grid mt-2"):
                            for group_name, items in grouped_meal_items(meal):
                                for item_index, item in enumerate(items):
                                    ui.label(group_name.upper() if item_index == 0 else "").classes(
                                        "text-[9px] tracking-wider text-indigo-600 font-black"
                                    )
                                    prefix = display_portion(item.portion)
                                    item_name = item.option_name if prefix == "Full" else f"{prefix} {item.option_name}"
                                    ui.label(item_name).classes("text-sm font-bold break-anywhere")
                                    with ui.column().classes("items-end gap-0"):
                                        ui.badge(f"{item.quantity:g} {item.unit}").props("outline color=primary")
                                        ui.label(item_calorie_text(item)).classes("text-[9px] text-rose-700 font-semibold")
                        with ui.row().classes("mobile-meal-actions"):
                            ui.button(
                                "Another", icon="refresh",
                                on_click=lambda mt=meal_type: generate_for(mt),
                            ).props("outline dense no-caps")
                            ui.button(
                                "Fine tune", icon="tune",
                                on_click=lambda mt=meal_type: open_in_week(mt),
                            ).props("flat dense no-caps")

            with ui.grid(columns=2).classes("responsive-grid-2 w-full gap-4"):
                with ui.card().classes("app-card mobile-card w-full p-5"):
                    with ui.row().classes("items-center gap-2"):
                        ui.icon("fitness_center", size="24px").classes("text-teal-700")
                        ui.label("Training plan").classes("text-xl font-black")
                    if not workout_entries:
                        empty_state("fitness_center", "No workouts assigned", "Your nutritionist can build or apply a workout template.")
                    for workout, exercise_items in workout_entries[:4]:
                        muscle_groups = list(dict.fromkeys(item.muscle_group for item in exercise_items))
                        with ui.row().classes("food-row w-full items-start justify-between gap-3 py-3"):
                            with ui.column().classes("gap-0 grow"):
                                ui.label(workout.name).classes("font-bold")
                                ui.label(workout.schedule or "Flexible schedule").classes("text-xs font-semibold text-indigo-600")
                                ui.label(" · ".join(muscle_groups[:3]) or "Exercises pending").classes("text-xs subtle")
                            ui.badge(f"{len(exercise_items)} exercises").props("outline color=secondary")
                    ui.button("Open workouts", icon="arrow_forward", on_click=lambda: ui.navigate.to("/wellness")).props("flat no-caps").classes("self-start")

                with ui.card().classes("app-card mobile-card w-full p-5"):
                    with ui.row().classes("items-center gap-2"):
                        ui.icon("tips_and_updates", size="24px").classes("text-amber-700")
                        ui.label("Clinic reminders").classes("text-xl font-black")
                    ui.label("Always visible—nothing to check off every day.").classes("text-xs subtle")
                    if not reminders:
                        empty_state("tips_and_updates", "No clinic reminders", "A nutritionist or administrator can add standard reminders.")
                    for reminder in [*personal_reminders, *reminders][:4]:
                        with ui.row().classes("food-row w-full items-start gap-3 py-3"):
                            ui.icon("lightbulb", size="18px").classes("text-amber-600 mt-1")
                            with ui.column().classes("gap-0 grow"):
                                ui.label(reminder.title).classes("font-bold")
                                ui.label(reminder.details).classes("guidance-preview text-sm subtle")
                    ui.button("See all reminders", icon="arrow_forward", on_click=lambda: ui.navigate.to("/wellness")).props("flat no-caps").classes("self-start")

            with ui.card().classes("app-card mobile-card w-full p-5"):
                with ui.row().classes("mobile-stack w-full items-center justify-between gap-4 flex-wrap"):
                    with ui.column().classes("gap-0"):
                        ui.label("Take your plan with you").classes("text-xl font-black")
                        ui.label("The PDF includes meals, exact groups and amounts, groceries, exercises, and reminders.").classes("text-sm subtle")
                    with ui.row().classes("export-actions responsive-actions gap-2"):
                        pdf_action_buttons(plan, user, week_start(day))
                ui.label("Share opens the device share sheet when supported, including AirDrop on compatible Apple devices.").classes("text-xs subtle")

            if state["snapshot"]:
                with ui.element("div").classes("snapshot-overlay"):
                    with ui.card().classes("snapshot-sheet app-card"):
                        with ui.row().classes("w-full items-center justify-between gap-3 mb-2"):
                            with ui.column().classes("gap-0"):
                                ui.label("DAILY MEAL SNAPSHOT").classes("eyebrow")
                                ui.label(day.strftime("%A, %B %d, %Y")).classes("text-xl font-black")
                                ui.label(plan.patient_name).classes("text-xs subtle")
                                ui.label(day_calories.label).classes("text-sm font-black text-rose-700")
                                if plan.energy_kcal:
                                    ui.label(f"Daily plan target: {plan.energy_kcal:g} kcal").classes("text-[10px] subtle")
                            ui.button(
                                icon="close",
                                on_click=lambda: (state.update(snapshot=False), today_dashboard.refresh()),
                            ).props("flat round aria-label=Close")
                        with ui.element("div").classes("snapshot-meals"):
                            for meal_type in MEAL_TYPES:
                                meal = next((saved for saved in meals if saved.meal_type == meal_type), None)
                                meal_calories = summarize_calories(meal.items) if meal else None
                                icon, _gradient, accent = meal_visuals[meal_type]
                                with ui.element("section").classes("snapshot-meal"):
                                    with ui.row().classes("w-full items-center justify-between gap-2"):
                                        with ui.row().classes("items-center gap-2"):
                                            ui.icon(icon, size="19px").classes(accent)
                                            ui.label(meal_type.title()).classes("font-black")
                                        ui.badge("On plan" if meal else "Not planned").props(
                                            "color=positive" if meal else "outline color=grey-7"
                                        )
                                    if meal_calories:
                                        ui.label(meal_calories.label).classes("text-[10px] font-black text-rose-700")
                                    ui.label(formula_by_meal[meal_type]).classes(
                                        "text-[10px] leading-tight font-semibold text-indigo-700 mt-1"
                                    )
                                    if not meal:
                                        ui.label("No meal selected for this day.").classes("text-xs subtle mt-2")
                                        continue
                                    with ui.element("div").classes("snapshot-food-grid mt-2"):
                                        for group_name, items in grouped_meal_items(meal):
                                            for item_index, item in enumerate(items):
                                                ui.label(group_name.upper() if item_index == 0 else "").classes(
                                                    "text-[8px] tracking-wider text-indigo-600 font-black"
                                                )
                                                prefix = display_portion(item.portion)
                                                item_name = item.option_name if prefix == "Full" else f"{prefix} {item.option_name}"
                                                ui.label(item_name).classes("text-xs font-bold break-anywhere")
                                                with ui.column().classes("items-end gap-0"):
                                                    ui.badge(f"{item.quantity:g} {item.unit}").props("outline color=primary")
                                                    ui.label(item_calorie_text(item)).classes("text-[8px] text-rose-700 font-semibold")
    today_dashboard()


@ui.page("/plan")
def patient_plan_page() -> None:
    user = require_role("patient")
    if not user:
        return
    apply_theme()
    shell(
        "plan", "My plan and documents",
        "See the formula behind every meal, every approved amount, and focused files you can download or share.",
        user,
    )
    with get_session() as session:
        plan = active_plan_for(session, user.id)
        groups = plan_groups(session, plan.id) if plan else []
    if not plan:
        with ui.card().classes("app-card page-shell p-6"):
            empty_state("hourglass_top", "Your plan is not ready yet", "Your nutritionist can create your personal formulas and quantities.")
        return

    start = week_start()
    with ui.column().classes("page-shell app-content gap-6 pb-14"):
        with ui.card().classes("app-card mobile-card w-full p-6 bg-gradient-to-br from-indigo-50 via-white to-teal-50"):
            with ui.row().classes("w-full items-start justify-between gap-5 flex-wrap"):
                with ui.column().classes("gap-1 max-w-3xl"):
                    ui.label(plan.name).classes("text-2xl font-black")
                    ui.label("Assigned individually to you. Each full amount below is one approved equivalent.").classes("subtle")
                    if plan.plan_note:
                        with ui.row().classes("items-start gap-2 mt-2 rounded-xl bg-white/80 border border-indigo-100 p-3"):
                            ui.icon("info", size="20px").classes("text-indigo-600")
                            ui.label(plan.plan_note).classes("text-sm font-semibold")
                with ui.row().classes("responsive-actions gap-2"):
                    if plan.energy_kcal:
                        with ui.column().classes("metric px-4 py-3 gap-0 min-w-28 text-center"):
                            ui.label(f"{plan.energy_kcal:g}").classes("text-2xl font-black text-indigo-700")
                            ui.label("kcal plan").classes("text-xs subtle")
                    if plan.protein_g_per_kg:
                        with ui.column().classes("metric px-4 py-3 gap-0 min-w-28 text-center"):
                            ui.label(f"{plan.protein_g_per_kg:g} g/kg").classes("text-2xl font-black text-teal-700")
                            ui.label("protein").classes("text-xs subtle")

        with ui.column().classes("w-full gap-3"):
            ui.label("Meal formulas").classes("text-2xl font-black")
            ui.label("One full option from each required group makes a complete meal. Mixed recipes are valid only when fractions inside that group add to exactly one.").classes("subtle max-w-4xl")
            with ui.grid(columns=3).classes("responsive-grid-3 w-full gap-4"):
                for meal_type in MEAL_TYPES:
                    meal_groups = [group for group in groups if group.meal_type == meal_type]
                    with ui.card().classes("formula-card app-card mobile-card w-full p-5"):
                        with ui.row().classes("items-center gap-2"):
                            ui.icon(
                                {"breakfast": "wb_sunny", "lunch": "light_mode", "dinner": "nights_stay"}[meal_type],
                                size="24px",
                            ).classes("text-indigo-600")
                            ui.label(meal_type.title()).classes("text-xl font-black")
                        with ui.element("div").classes("w-full rounded-xl bg-indigo-50 border border-indigo-100 p-3 my-3"):
                            ui.label("FORMULA").classes("text-[10px] tracking-wider text-indigo-600 font-black")
                            ui.label(formula_summary(meal_groups)).classes("text-sm font-bold leading-snug")
                        if not meal_groups:
                            empty_state("rule", "No formula yet", "Your nutritionist can add meal groups and amounts.")
                        for group in meal_groups:
                            with ui.expansion(
                                group.name,
                                caption=("Required - choose 1 full equivalent" if group.required else "Optional - use the full prescribed amount"),
                                icon="check_circle" if group.required else "add_circle_outline",
                            ).classes("w-full rounded-xl bg-slate-50"):
                                for option in group.options:
                                    with ui.row().classes("plan-option-row food-row w-full justify-between items-center gap-2 py-2"):
                                        with ui.column().classes("gap-0 grow"):
                                            ui.label(option.name).classes("font-semibold break-anywhere")
                                            calories = option_calories(option)
                                            ui.label(
                                                f"≈ {calories:.0f} kcal per full option"
                                                if calories is not None else "Calories need verification"
                                            ).classes("text-xs text-rose-700 font-semibold")
                                        ui.badge(f"{option.quantity:g} {option.unit}").props("outline color=primary")

        with ui.column().classes("w-full gap-3"):
            ui.label("Document library").classes("text-2xl font-black")
            ui.label("Use one focused file for the job, or the complete plan when you want everything together. Share uses the device share sheet and can include AirDrop on compatible Apple devices.").classes("subtle max-w-4xl")
            documents = (
                ("meals", "Planned meals", "calendar_month", "The selected week's meals, food groups, and exact amounts."),
                ("formula", "Diet formula and options", "rule", "Every approved group, option, and full prescribed quantity."),
                ("wellness", "Exercise and advice", "fitness_center", "Assigned training, practical instructions, and reminders."),
                ("groceries", "Grocery list", "shopping_cart", "Exact totals calculated from the selected week's planned meals."),
                ("complete", "Complete plan", "library_books", "Meals, groceries, exercises, and advice in one file."),
            )
            with ui.grid(columns=2).classes("responsive-grid-2 w-full gap-4"):
                for kind, title, icon, detail in documents:
                    with ui.card().classes("document-card app-card mobile-card w-full p-5"):
                        with ui.row().classes("document-card-header items-start gap-3"):
                            with ui.element("div").classes("h-11 w-11 rounded-xl bg-indigo-50 text-indigo-700 flex items-center justify-center shrink-0"):
                                ui.icon(icon, size="23px")
                            with ui.column().classes("gap-1 grow"):
                                ui.label(title).classes("text-lg font-black")
                                ui.label(detail).classes("text-sm subtle")
                        with ui.row().classes("document-actions responsive-actions gap-2 mt-4 flex-wrap"):
                            pdf_action_buttons(
                                plan, user, start, kind=kind,
                                download_label="Download", share_label="Share / AirDrop",
                            )


@ui.page("/wellness")
def wellness_page() -> None:
    user = require_role("patient")
    if not user:
        return
    apply_theme()
    shell(
        "wellness", "Your training and wellness plan",
        "See each workout by muscle group, with the exact sets, repetitions, rest, and technique notes your care team assigned.", user,
    )
    with get_session() as session:
        plan = active_plan_for(session, user.id)
    if not plan:
        return

    with get_session() as session:
        workouts = workouts_for_plan(session, plan.id)
        workout_entries = [(workout, workout_items(session, workout.id)) for workout in workouts]
        reminders = standard_reminders(session)
        personal_reminders = patient_reminders(session, plan.id)
    exercise_total = sum(len(items) for _, items in workout_entries)
    muscle_groups = {
        item.muscle_group for _, items in workout_entries for item in items if item.muscle_group
    }

    with ui.column().classes("page-shell app-content gap-5 pb-14"):
        with ui.grid(columns=3).classes("summary-grid w-full gap-4"):
            for value, label, icon in (
                (len(workouts), "workout days", "calendar_month"),
                (exercise_total, "prescribed exercises", "fitness_center"),
                (len(muscle_groups), "muscle groups", "accessibility_new"),
            ):
                with ui.row().classes("metric items-center gap-3 p-4"):
                    with ui.element("div").classes("metric-icon h-10 w-10 rounded-xl bg-indigo-50 text-indigo-700 flex items-center justify-center"):
                        ui.icon(icon, size="22px")
                    with ui.column().classes("gap-0"):
                        ui.label(str(value)).classes("metric-value text-2xl font-black")
                        ui.label(label).classes("metric-label text-sm subtle")

        with ui.row().classes("wellness-heading w-full flex-nowrap items-start gap-3"):
            with ui.element("div").classes("h-11 w-11 rounded-xl bg-indigo-50 text-indigo-700 flex items-center justify-center shrink-0"):
                ui.icon("fitness_center", size="24px")
            with ui.column().classes("gap-0"):
                ui.label("My workout plan").classes("text-2xl font-black")
                ui.label("Exercises are grouped by the body area they train. Follow the prescription shown on each card.").classes("text-sm subtle")

        if not workout_entries:
            with ui.card().classes("app-card w-full"):
                empty_state("fitness_center", "No workouts assigned yet", "Your nutritionist can build a structured routine from the exercise library.")

        for index, (workout, items) in enumerate(workout_entries, start=1):
            with ui.card().classes("workout-card app-card mobile-card w-full p-0 overflow-hidden"):
                with ui.element("div").classes("workout-hero w-full p-5 bg-gradient-to-r from-indigo-600 to-violet-600 text-white"):
                    with ui.row().classes("workout-header w-full items-start justify-between gap-4"):
                        with ui.row().classes("items-start gap-3 grow"):
                            with ui.element("div").classes("workout-number h-10 w-10 rounded-xl bg-white/15 flex items-center justify-center font-black shrink-0"):
                                ui.label(str(index))
                            with ui.column().classes("gap-1 grow"):
                                ui.label(workout.name).classes("text-xl font-black break-anywhere")
                                if workout.schedule:
                                    with ui.row().classes("items-center gap-1 text-indigo-50"):
                                        ui.icon("event", size="17px")
                                        ui.label(workout.schedule).classes("text-sm font-semibold")
                                if workout.description:
                                    ui.label(workout.description).classes("text-sm text-indigo-50 leading-relaxed")
                        ui.badge(f"{len(items)} exercises").props("color=white text-color=indigo-8").classes("shrink-0")

                with ui.column().classes("w-full gap-5 p-5"):
                    if not items:
                        empty_state("hourglass_empty", "Exercises coming soon", "This workout exists, but its exercise prescription is not complete yet.")
                    for muscle_group, grouped_items in items_by_muscle_group(items):
                        with ui.column().classes("muscle-section w-full gap-2"):
                            with ui.row().classes("items-center gap-2"):
                                ui.icon("adjust", size="18px").classes("text-teal-700")
                                ui.label(muscle_group or "Full body").classes("text-sm font-black uppercase tracking-wide text-teal-800")
                                ui.separator().classes("grow")
                            for item in grouped_items:
                                with ui.element("div").classes("exercise-row w-full rounded-2xl border border-slate-200 bg-slate-50 p-4"):
                                    with ui.row().classes("exercise-row-main w-full items-start justify-between gap-4"):
                                        with ui.column().classes("gap-1 grow"):
                                            ui.label(item.exercise_name).classes("text-base font-black break-anywhere")
                                            if item.equipment:
                                                with ui.row().classes("items-center gap-1 subtle"):
                                                    ui.icon("construction", size="15px")
                                                    ui.label(item.equipment).classes("text-xs")
                                        with ui.row().classes("prescription-badges gap-1 justify-end"):
                                            ui.badge(f"{item.sets} sets").props("color=indigo-1 text-color=indigo-9")
                                            ui.badge(f"{item.reps} reps").props("color=teal-1 text-color=teal-9")
                                            ui.badge(format_rest(item.rest_seconds)).props("outline color=grey-7")
                                    with ui.expansion("What this exercise is", icon="help_outline").classes("wellness-details w-full rounded-xl bg-white mt-3"):
                                        ui.label(item.explanation).classes("text-sm leading-relaxed p-2 break-anywhere")
                                    with ui.expansion("Technique & nutritionist notes", icon="notes").classes("wellness-details w-full rounded-xl bg-white mt-2"):
                                        ui.label(item.notes).classes("text-sm subtle leading-relaxed p-2 break-anywhere")

        with ui.row().classes("wellness-heading w-full flex-nowrap items-start gap-3 mt-2"):
            with ui.element("div").classes("h-11 w-11 rounded-xl bg-amber-50 text-amber-700 flex items-center justify-center shrink-0"):
                ui.icon("tips_and_updates", size="24px")
            with ui.column().classes("gap-0"):
                ui.label("Your reminders").classes("text-2xl font-black")
                ui.label("Personal reminders appear first, followed by clinic-wide guidance. Nothing needs a daily checkbox.").classes("text-sm subtle")
        with ui.grid(columns=2).classes("responsive-grid-2 w-full gap-3"):
            for reminder in [*personal_reminders, *reminders]:
                with ui.card().classes("reminder-card app-card mobile-card w-full p-4"):
                    with ui.row().classes("items-start gap-3"):
                        with ui.element("div").classes("h-9 w-9 rounded-xl bg-amber-50 text-amber-700 flex items-center justify-center shrink-0"):
                            ui.icon("lightbulb", size="20px")
                        with ui.column().classes("gap-1 grow"):
                            ui.label(reminder.title).classes("font-black")
                            if isinstance(reminder, PatientReminder):
                                ui.badge("For you").props("color=indigo-1 text-color=indigo-9")
                            ui.label(reminder.details).classes("text-sm subtle leading-relaxed break-anywhere")


@ui.page("/")
def patient_page() -> None:
    user = require_role("patient")
    if not user:
        return
    apply_theme()
    shell(
        "week", f"{user.full_name.split()[0]}'s week, exactly on plan",
        "Generate a complete meal, build one yourself, or replace only one group—all from your approved options.", user,
    )
    with get_session() as session:
        plan = active_plan_for(session, user.id)
    if not plan:
        with ui.card().classes("app-card page-shell p-6"):
            empty_state("hourglass_top", "Your plan is not ready yet", "An administrator must assign a nutritionist, who can then create your personal portions.")
        return
    initial_day = date.today()
    stored_day = app.storage.user.pop("planner_day", None)
    stored_meal_type = app.storage.user.pop("planner_meal_type", None)
    if stored_day:
        try:
            initial_day = date.fromisoformat(stored_day)
        except ValueError:
            pass
    initial_meal_type = stored_meal_type if stored_meal_type in MEAL_TYPES else "breakfast"
    open_requested_meal = bool(stored_day and stored_meal_type in MEAL_TYPES)
    state = {
        "week": week_start(initial_day), "draft": [], "signature": None,
        "day": initial_day, "meal_type": initial_meal_type,
    }

    def draft_selections() -> dict[int, dict[int, float]]:
        selections: dict[int, dict[int, float]] = {}
        for item in state["draft"]:
            selections.setdefault(item.group_id, {})[item.option_id] = item.portion
        return selections

    def portion_name(portion: float) -> str:
        return next(
            (label for value, label in PORTION_SYMBOLS.items() if abs(portion - value) < 1e-6),
            f"{portion:g}×",
        )

    def saved_item_name(item) -> str:
        prefix = portion_name(item.portion)
        return item.option_name if prefix == "Full" else f"{prefix} {item.option_name}"

    def equivalent_status(total: float, required: bool) -> str:
        if not required:
            return "Optional · none or 1 full prescribed equivalent"
        if abs(total - 1) < 1e-6:
            return "✓ Complete · selected 1 of 1 required equivalent"
        if total < 1:
            return f"Selected {total:g} of 1 · add {1 - total:g} more"
        return f"Selected {total:g} of 1 · remove {total - 1:g}"

    def apply_selections(selections) -> bool:
        try:
            with get_session() as session:
                state["draft"] = validate_meal(groups_for(session, plan.id, state["meal_type"]), selections)
                state["signature"] = meal_signature(state["draft"])
            render_draft.refresh()
            return True
        except MealValidationError as error:
            notify_error(error)
            return False

    def choose_group_option(group_id: int) -> None:
        with get_session() as session:
            groups = groups_for(session, plan.id, state["meal_type"])
            group = next(g for g in groups if g.id == group_id)
            options = list(group.options)
        current = draft_selections().get(group_id, {})
        controls = {}

        def update_picker_total() -> None:
            total = sum(float(control.value or 0) for control in controls.values())
            picker_total.set_text(equivalent_status(total, group.required))

        with ui.dialog() as picker, ui.card().classes("responsive-dialog w-[min(560px,95vw)] p-2"):
            with ui.card_section():
                ui.label(f"Change {group.name.lower()}").classes("text-2xl font-black")
                ui.label(
                    "Combine up to five foods. Their portions must add to exactly 1 full equivalent."
                    if group.required else "This extra is optional and uses its full prescribed quantity."
                ).classes("subtle")
                picker_total = ui.label().classes("text-sm font-bold text-indigo-700 mt-2")

            with ui.column().classes("w-full px-4 pb-2 gap-2"):
                for option in options:
                    with ui.row().classes("food-row w-full items-center justify-between gap-3 py-2"):
                        with ui.column().classes("gap-0 grow"):
                            ui.label(option.name).classes("font-bold")
                            ui.label(f"Full amount: {option.quantity:g} {option.unit}").classes("text-xs subtle")
                            calories = option_calories(option)
                            ui.label(
                                f"≈ {calories:.0f} kcal at Full"
                                if calories is not None else "Calories need verification"
                            ).classes("text-xs text-rose-700 font-semibold")
                        choices = PORTION_CHOICES if group.required else {0: "Not used", 1.0: "Full"}
                        controls[option.id] = ui.select(
                            choices, value=current.get(option.id, 0), label="Portion",
                            on_change=lambda: update_picker_total(),
                        ).props("outlined dense options-dense").classes("w-44")
            update_picker_total()

            def use_group_mix() -> None:
                selections = draft_selections()
                chosen = {
                    option_id: float(control.value)
                    for option_id, control in controls.items()
                    if control.value and float(control.value) > 0
                }
                selections[group_id] = chosen
                if apply_selections(selections):
                    picker.close()

            with ui.card_actions().classes("justify-end px-4 pb-4"):
                ui.button("Cancel", on_click=picker.close).props("flat no-caps")
                ui.button("Apply", icon="check", on_click=use_group_mix).props("unelevated no-caps")
        picker.open()

    def manual_builder() -> None:
        with get_session() as session:
            groups = groups_for(session, plan.id, state["meal_type"])
        # Deliberately blank: building a recipe should never require removing a suggestion first.
        current: dict[int, dict[int, float]] = {}
        controls: dict[int, dict[int, object]] = {}
        total_labels = {}

        def update_builder_total(group_id: int, required: bool) -> None:
            total = sum(float(control.value or 0) for control in controls[group_id].values())
            total_labels[group_id].set_text(equivalent_status(total, required))

        with ui.dialog() as builder, ui.card().classes("responsive-dialog w-[min(680px,96vw)] max-h-[92vh] p-2"):
            with ui.card_section():
                ui.label("Build your own meal").classes("text-2xl font-black")
                ui.label("Start blank. Full is the quick default; use fractions only for mixed recipes.").classes("subtle")
            with ui.scroll_area().classes("w-full h-[62vh] px-4"):
                with ui.column().classes("w-full gap-4 pb-3"):
                    for group in groups:
                        controls[group.id] = {}
                        with ui.card().classes("w-full bg-slate-50 p-3 shadow-none"):
                            ui.label(group.name).classes("text-lg font-black")
                            ui.label(
                                "Must total 1 · mix halves, thirds, quarters, or fifths"
                                if group.required else "Optional: leave unused or select Full"
                            ).classes("text-xs subtle mb-1")
                            total_labels[group.id] = ui.label().classes("text-sm font-bold text-indigo-700 mb-1")
                            for option in group.options:
                                with ui.row().classes("food-row w-full items-center justify-between gap-3 py-2"):
                                    with ui.column().classes("gap-0 grow"):
                                        ui.label(option.name).classes("font-bold")
                                        ui.label(f"Full amount: {option.quantity:g} {option.unit}").classes("text-xs subtle")
                                        calories = option_calories(option)
                                        ui.label(
                                            f"≈ {calories:.0f} kcal at Full"
                                            if calories is not None else "Calories need verification"
                                        ).classes("text-xs text-rose-700 font-semibold")
                                    choices = PORTION_CHOICES if group.required else {0: "Not used", 1.0: "Full"}
                                    controls[group.id][option.id] = ui.select(
                                        choices,
                                        value=current.get(group.id, {}).get(option.id, 0),
                                        label="Portion",
                                        on_change=lambda gid=group.id, required=group.required: update_builder_total(gid, required),
                                    ).props("outlined dense options-dense").classes("w-44")
                            update_builder_total(group.id, group.required)

            def use_manual() -> None:
                selections = {
                    group_id: {
                        option_id: float(control.value)
                        for option_id, control in group_controls.items()
                        if control.value and float(control.value) > 0
                    }
                    for group_id, group_controls in controls.items()
                }
                if apply_selections(selections):
                    builder.close()

            with ui.card_actions().classes("justify-end"):
                ui.button("Cancel", on_click=builder.close).props("flat no-caps")
                ui.button("Use this meal", icon="check", on_click=use_manual).props("unelevated no-caps")
        builder.open()

    def open_generator(day: date, meal_type: str, saved=None) -> None:
        state.update(day=day, meal_type=meal_type, draft=[], signature=None)
        generator_title.set_text(f"{meal_type.title()} · {day:%A, %b %d}")
        render_draft.refresh()
        generator_dialog.open()
        if saved:
            try:
                with get_session() as session:
                    groups = groups_for(session, plan.id, meal_type)
                    selections = {}
                    for group in groups:
                        group_selection = {}
                        for saved_item in (item for item in saved.items if item.group_name == group.name):
                            option = next((candidate for candidate in group.options if candidate.name == saved_item.option_name), None)
                            if option:
                                group_selection[option.id] = saved_item.portion
                        selections[group.id] = group_selection
                    state["draft"] = validate_meal(groups, selections)
                    state["signature"] = meal_signature(state["draft"])
                render_draft.refresh()
            except MealValidationError:
                generate_draft()
        else:
            generate_draft()

    def generate_draft() -> None:
        try:
            with get_session() as session:
                groups = groups_for(session, plan.id, state["meal_type"])
                state["draft"] = generate_meal(groups, state["signature"])
                state["signature"] = meal_signature(state["draft"])
            render_draft.refresh()
        except MealValidationError as error:
            notify_error(error)

    def save_draft() -> None:
        if not state["draft"]:
            return
        with get_session() as session:
            # Revalidate at the write boundary; UI state alone is never trusted.
            groups = groups_for(session, plan.id, state["meal_type"])
            try:
                validated = validate_meal(groups, draft_selections())
                assign_meal(session, plan.id, state["day"], state["meal_type"], validated)
            except MealValidationError as error:
                notify_error(error)
                return
        generator_dialog.close()
        ui.notify("Meal saved and groceries updated", type="positive", position="top")
        dashboard.refresh()

    with ui.dialog() as generator_dialog, ui.card().classes("responsive-dialog w-[min(650px,95vw)] p-1"):
        with ui.card_section().classes("pb-2"):
            ui.label("YOUR APPROVED OPTIONS").classes("eyebrow")
            generator_title = ui.label().classes("text-2xl font-black")
            ui.label("Suggestions use full portions. Use Build my own only when you want a mixed recipe.").classes("subtle")

        @ui.refreshable
        def render_draft():
            with ui.column().classes("w-full px-4 gap-2"):
                if not state["draft"]:
                    ui.spinner("dots", size="35px").classes("self-center my-6")
                grouped_items = []
                for item in state["draft"]:
                    if not grouped_items or grouped_items[-1][0] != item.group_id:
                        grouped_items.append((item.group_id, item.group_name, []))
                    grouped_items[-1][2].append(item)
                for group_id, group_name, items in grouped_items:
                    with ui.row().classes("w-full items-center justify-between p-3 rounded-xl bg-slate-50"):
                        with ui.column().classes("gap-1 min-w-0 grow"):
                            ui.label(group_name.upper()).classes("text-[10px] tracking-wider text-indigo-600 font-bold")
                            for item in items:
                                with ui.row().classes("items-center gap-2"):
                                    ui.label(f"{portion_name(item.portion)} {item.option_name}").classes("font-bold")
                                    ui.badge(f"{item.quantity:g} {item.unit}").props("outline color=primary")
                                    ui.label(item_calorie_text(item)).classes("text-xs text-rose-700 font-semibold")
                        ui.button("Change", icon="swap_horiz", on_click=lambda gid=group_id: choose_group_option(gid)).props("flat dense no-caps")
                if state["draft"]:
                    with ui.row().classes("w-full justify-between items-center rounded-xl bg-rose-50 border border-rose-100 p-3 mt-1"):
                        ui.label("Estimated meal energy").classes("font-bold text-rose-900")
                        ui.label(summarize_calories(state["draft"]).label).classes("font-black text-rose-800")

        render_draft()
        with ui.card_actions().classes("dialog-actions justify-between px-4 pb-4 pt-4"):
            with ui.row().classes("gap-2"):
                ui.button("Another meal", icon="refresh", on_click=generate_draft).props("outline no-caps")
                ui.button("Build my own", icon="tune", on_click=manual_builder).props("flat no-caps")
            ui.button("Save to this day", icon="check", on_click=save_draft).props("unelevated no-caps")

    def change_week(days: int) -> None:
        state["week"] += timedelta(days=days)
        dashboard.refresh()

    def delete_saved(meal_id: int) -> None:
        with get_session() as session:
            remove_meal(session, meal_id)
        ui.notify("Meal removed; groceries recalculated", type="positive", position="top")
        dashboard.refresh()

    @ui.refreshable
    def dashboard():
        start = state["week"]
        with get_session() as session:
            meals = meals_in_week(session, plan.id, start)
            groceries = aggregate_groceries(meals)
        unique_days = len({meal.planned_date for meal in meals})
        with ui.column().classes("page-shell app-content gap-5 pb-14"):
            with ui.grid(columns=3).classes("summary-grid w-full gap-4"):
                for icon, value, label, tint in (
                    ("event_available", f"{len(meals)}/21", "meals planned", "text-indigo-600 bg-indigo-50"),
                    ("calendar_today", f"{unique_days}/7", "days started", "text-teal-700 bg-teal-50"),
                    ("shopping_basket", str(len(groceries)), "grocery lines", "text-amber-700 bg-amber-50"),
                ):
                    with ui.row().classes("metric p-4 items-center gap-4"):
                        with ui.element("div").classes(f"metric-icon h-11 w-11 rounded-xl flex items-center justify-center {tint}"):
                            ui.icon(icon, size="24px")
                        with ui.column().classes("gap-0"):
                            ui.label(value).classes("metric-value text-2xl font-black")
                            ui.label(label).classes("metric-label text-sm subtle")
            with ui.row().classes("week-header w-full items-center justify-between gap-3"):
                with ui.column().classes("gap-0"):
                    ui.label(f"{start:%B %d} – {start + timedelta(days=6):%B %d}").classes("text-xl font-black")
                    ui.label("Select a slot, then generate or build from approved options.").classes("text-sm subtle")
                with ui.row().classes("week-actions gap-1 flex-wrap justify-end"):
                    ui.button(icon="chevron_left", on_click=lambda: change_week(-7)).props("flat round")
                    ui.button("Today", on_click=lambda: (state.update(week=week_start()), dashboard.refresh())).props("outline no-caps")
                    ui.button(icon="chevron_right", on_click=lambda: change_week(7)).props("flat round")
                    pdf_action_buttons(plan, user, start)
            with ui.element("div").classes("week-grid"):
                for offset in range(7):
                    day = start + timedelta(days=offset)
                    day_meals = [meal for meal in meals if meal.planned_date == day]
                    with ui.card().classes("app-card day-card p-3"):
                        with ui.row().classes("w-full justify-between items-start mb-1"):
                            with ui.column().classes("gap-0"):
                                ui.label(day.strftime("%A")).classes("font-black")
                                ui.label(day.strftime("%b %d")).classes("text-xs subtle")
                            if day == date.today():
                                ui.badge("Today").props("color=primary")
                        if day_meals:
                            ui.label(planned_meals_calories(day_meals).label).classes(
                                "text-xs font-black text-rose-700"
                            )
                        for meal_type in MEAL_TYPES:
                            saved = next((m for m in meals if m.planned_date == day and m.meal_type == meal_type), None)
                            with ui.column().classes("slot slot-filled w-full p-2 mt-2" if saved else "slot w-full p-2 mt-2"):
                                with ui.row().classes("w-full items-center justify-between"):
                                    ui.label(meal_type.title()).classes("text-xs uppercase tracking-wide font-bold text-indigo-600")
                                    if saved:
                                        ui.button(icon="close", on_click=lambda mid=saved.id: delete_saved(mid)).props("flat dense round size=xs color=grey-6")
                                if saved:
                                    ui.label(" + ".join(saved_item_name(item) for item in saved.items)).classes("text-xs leading-snug")
                                    ui.label(summarize_calories(saved.items).label).classes("text-[10px] font-black text-rose-700")
                                    ui.button("Edit meal", icon="edit", on_click=lambda d=day, mt=meal_type, sm=saved: open_generator(d, mt, sm)).props("flat dense no-caps color=primary").classes("self-start -ml-2")
                                else:
                                    ui.button("Plan meal", icon="add", on_click=lambda d=day, mt=meal_type: open_generator(d, mt)).props("flat dense no-caps color=grey-7").classes("self-start -ml-2")
            with ui.card().classes("app-card mobile-card w-full p-5"):
                with ui.row().classes("w-full items-start justify-between"):
                    with ui.column().classes("gap-0"):
                        ui.label("Grocery totals").classes("text-xl font-black")
                        ui.label("Calculated live from this displayed week.").classes("text-sm subtle")
                    ui.badge(f"{len(groceries)} items").props("outline color=secondary")
                if not groceries:
                    empty_state("shopping_cart", "Nothing to buy yet", "Plan at least one meal and exact quantities will appear here.")
                else:
                    with ui.grid(columns=2).classes("responsive-grid-2 w-full gap-x-8 mt-3"):
                        for row in groceries:
                            with ui.row().classes("food-row w-full justify-between py-3"):
                                ui.label(str(row["ingredient"])).classes("font-medium")
                                ui.label(f'{row["quantity"]:g} {row["unit"]}').classes("font-bold text-teal-700")
    dashboard()
    if open_requested_meal:
        with get_session() as session:
            saved_to_open = next(
                (
                    meal for meal in meals_on_day(session, plan.id, initial_day)
                    if meal.meal_type == initial_meal_type
                ),
                None,
            )
        ui.timer(
            0.1,
            lambda: open_generator(initial_day, initial_meal_type, saved_to_open),
            once=True,
        )


@ui.page("/nutritionist")
def nutritionist_page() -> None:
    user = require_role("nutritionist", "admin")
    if not user:
        return
    apply_theme()
    shell(
        "nutritionist", "Patient-specific diet plans",
        "Choose a patient before editing. Every rule and quantity below belongs only to that patient.", user,
    )
    with get_session() as session:
        if user.role == "admin":
            patients = session.exec(select(User).where(User.role == "patient", User.active == True).order_by(User.full_name)).all()  # noqa: E712
        else:
            assignments = session.exec(select(PatientAssignment).where(PatientAssignment.nutritionist_id == user.id)).all()
            patient_ids = [assignment.patient_id for assignment in assignments]
            patients = session.exec(select(User).where(User.id.in_(patient_ids)).order_by(User.full_name)).all() if patient_ids else []
    patient_choices = {patient.id: patient.full_name for patient in patients}
    state = {"patient_id": patients[0].id if patients else None}

    def open_wellness_builder(patient_id: int) -> None:
        app.storage.user["wellness_patient_id"] = patient_id
        ui.navigate.to("/nutritionist/wellness")

    def selected_patient() -> User | None:
        with get_session() as session:
            return session.get(User, state["patient_id"]) if state["patient_id"] else None

    def selected_plan(session) -> DietPlan | None:
        return active_plan_for(session, state["patient_id"]) if state["patient_id"] else None

    def choose_patient(event) -> None:
        state["patient_id"] = event.value
        catalog.refresh()

    def create_patient_plan_from_source(template_id: int | None = None) -> None:
        patient = selected_patient()
        if not patient:
            return
        try:
            with get_session() as session:
                attached_patient = session.get(User, patient.id)
                nutritionist = session.get(User, user.id) if user.role == "nutritionist" else None
                if template_id:
                    create_patient_plan_from_template(
                        session, attached_patient, nutritionist, int(template_id)
                    )
                else:
                    create_patient_plan(
                        session, attached_patient, nutritionist, f"{patient.full_name}'s plan"
                    )
            ui.notify(
                "Patient plan created from reusable template" if template_id else "Patient plan created from standard rules",
                type="positive", position="top",
            )
            catalog.refresh()
        except TemplateError as error:
            notify_error(error)

    def current_plan_id() -> int:
        with get_session() as session:
            plan = selected_plan(session)
            if not plan:
                raise CatalogError("Create this patient's plan first.")
            return plan.id

    def save_new_group() -> None:
        try:
            with get_session() as session:
                create_group(session, current_plan_id(), new_meal_type.value, new_group_name.value, new_required.value)
            group_dialog.close()
            ui.notify("Rule group created", type="positive", position="top")
            catalog.refresh()
        except CatalogError as error:
            notify_error(error)

    with ui.dialog() as group_dialog, ui.card().classes("w-[min(480px,95vw)] p-2"):
        with ui.card_section():
            ui.label("New rule group").classes("text-2xl font-black")
            ui.label("This group is added only to the selected patient's plan.").classes("subtle")
            new_meal_type = ui.select(MEAL_TYPES, value="breakfast", label="Meal type").classes("w-full mt-4")
            new_group_name = ui.input("Group name", placeholder="e.g. Protein").classes("w-full")
            new_required = ui.switch("Required in every generated meal", value=True)
        with ui.card_actions().classes("justify-end"):
            ui.button("Cancel", on_click=group_dialog.close).props("flat no-caps")
            ui.button("Create group", icon="add", on_click=save_new_group).props("unelevated no-caps")

    def open_group_dialog(meal_type: str = "breakfast") -> None:
        new_meal_type.set_value(meal_type)
        new_group_name.set_value("")
        new_required.set_value(True)
        group_dialog.open()

    def option_dialog(group_id: int, option=None) -> None:
        with get_session() as session:
            group = session.get(MealGroup, group_id)
        inferred = suggested_categories(group.name if group else "")
        default_category = inferred[0] if inferred else "All"

        def master_choices(category: str) -> dict[str, str]:
            foods = MASTER_FOODS if category == "All" else foods_for_categories([category])
            return {food.key: food.name for food in foods}

        with ui.dialog() as dialog, ui.card().classes("w-[min(620px,96vw)] max-h-[92vh] p-2"):
            with ui.card_section():
                ui.label("Edit food option" if option else "Add food option").classes("text-2xl font-black")
                ui.label("Set this patient's full-equivalent amount. Meal fractions scale from it.").classes("subtle")
                if not option:
                    with ui.element("div").classes("w-full rounded-xl bg-indigo-50 border border-indigo-100 p-4 mt-4"):
                        ui.label("MASTER FOOD LIST").classes("eyebrow")
                        ui.label(
                            f"Pick from {len(MASTER_FOODS)} common foods, then set the exact amount for this patient."
                        ).classes("text-sm font-semibold mb-3")
                        category = ui.select(
                            {"All": "All foods", **{value: value for value in MASTER_CATEGORIES}},
                            value=default_category,
                            label="Food group",
                        ).props("outlined dense").classes("w-full")
                        master_food = ui.select(
                            master_choices(default_category),
                            label="Search and choose a food",
                        ).props("outlined dense use-input input-debounce=0 clearable").classes("w-full")
                option_name = ui.input("Patient-facing name", value=option.name if option else "").classes("w-full mt-4")
                ingredient = ui.input("Grocery ingredient", value=option.ingredient if option else "").classes("w-full")
                with ui.row().classes("option-field-row w-full gap-3"):
                    quantity = ui.number("Full-equivalent quantity", value=option.quantity if option else None, min=0, step=0.1).classes("grow")
                    unit = ui.select(UNITS, value=option.unit if option else "g", label="Unit").classes("grow")
                initial_mode = "custom" if option and option.calorie_quality == "custom" else "catalog"
                with ui.element("div").classes("w-full rounded-xl bg-rose-50 border border-rose-100 p-4 mt-2"):
                    ui.label("PORTION CALORIES").classes("eyebrow text-rose-700")
                    ui.label("USDA is the default. Use a package label for branded foods when available.").classes("text-sm font-semibold")
                    calorie_mode = ui.select(
                        {
                            "catalog": "Use master / USDA reference",
                            "custom": "Use package label or nutritionist value",
                        },
                        value=initial_mode,
                        label="Calorie source",
                    ).props("outlined dense").classes("w-full mt-2")
                    calorie_value = ui.number(
                        f"Calories per 1 {option.unit if option else 'unit'}",
                        value=option.calories_per_unit if option else None,
                        min=0,
                        step=0.01,
                    ).props("outlined dense").classes("w-full")
                    calorie_note = ui.input(
                        "Source / label note",
                        value=option.calorie_note if option else "",
                        placeholder="e.g. Brand label checked Aug 2026",
                    ).props("outlined dense").classes("w-full")
                    calorie_status_label = ui.label().classes("text-xs font-semibold text-rose-800")
                    full_kcal_label = ui.label().classes("text-sm font-black text-rose-900")

                def refresh_full_calories() -> None:
                    try:
                        kcal = float(quantity.value or 0) * float(calorie_value.value)
                    except (TypeError, ValueError):
                        kcal = None
                    full_kcal_label.set_text(
                        f"Estimated full option: ≈ {kcal:.0f} kcal"
                        if kcal is not None else "Full option calories will remain unverified"
                    )

                def refresh_calorie_reference() -> None:
                    reference = calorie_reference_for(ingredient.value or "", unit.value or "")
                    if calorie_mode.value == "catalog":
                        calorie_value.set_value(reference.calories_per_unit if reference else None)
                        calorie_note.set_value(reference.note if reference else "")
                        calorie_value.set_enabled(False)
                        calorie_note.set_enabled(False)
                        detail = reference_status(reference)
                        if reference:
                            detail += f" · {reference.reference_food}"
                    else:
                        calorie_value.set_enabled(True)
                        calorie_note.set_enabled(True)
                        detail = "Enter the value for one selected unit and record the package or recipe source."
                    calorie_status_label.set_text(detail)
                    refresh_full_calories()

                if not option:
                    def choose_category(event) -> None:
                        master_food.set_options(master_choices(event.value or "All"))
                        master_food.set_value(None)

                    def choose_master_food(event) -> None:
                        food = MASTER_BY_KEY.get(event.value)
                        if not food:
                            return
                        option_name.set_value(food.name)
                        ingredient.set_value(food.ingredient)
                        unit.set_value(food.unit)
                        quantity.set_value(None)
                        refresh_calorie_reference()

                    category.on_value_change(choose_category)
                    master_food.on_value_change(choose_master_food)

                calorie_mode.on_value_change(lambda: refresh_calorie_reference())
                ingredient.on_value_change(lambda: refresh_calorie_reference())
                unit.on_value_change(lambda: refresh_calorie_reference())
                quantity.on_value_change(lambda: refresh_calorie_reference())
                calorie_value.on_value_change(lambda: refresh_full_calories())
                refresh_calorie_reference()

            def save_option() -> None:
                try:
                    with get_session() as session:
                        if option:
                            update_option(
                                session, option.id, option_name.value, ingredient.value,
                                quantity.value, unit.value, calorie_value.value,
                                calorie_note.value or "", calorie_mode.value,
                            )
                        else:
                            create_option(
                                session, group_id, option_name.value, ingredient.value,
                                quantity.value, unit.value, calorie_value.value,
                                calorie_note.value or "", calorie_mode.value,
                            )
                    dialog.close()
                    ui.notify("Patient-specific option saved", type="positive", position="top")
                    catalog.refresh()
                except (CatalogError, TypeError, ValueError) as error:
                    notify_error(
                        CatalogError("Enter a name, ingredient, positive quantity, and unit.")
                        if isinstance(error, (TypeError, ValueError)) else error
                    )
            with ui.card_actions().classes("justify-end"):
                ui.button("Cancel", on_click=dialog.close).props("flat no-caps")
                ui.button("Save option", icon="save", on_click=save_option).props("unelevated no-caps")
        dialog.open()

    def transfer_group_dialog(group) -> None:
        destinations = {
            meal_type: meal_type.title()
            for meal_type in MEAL_TYPES
            if meal_type != group.meal_type
        }
        with ui.dialog() as dialog, ui.card().classes("w-[min(520px,95vw)] p-2"):
            with ui.card_section():
                ui.label(f"Copy or move {group.name}").classes("text-2xl font-black")
                ui.label(
                    f"Transfer the complete block from {group.meal_type.title()}, including every food and this patient's exact amounts."
                ).classes("subtle")
                mode = ui.select(
                    {"copy": "Copy - keep it in both meals", "move": "Move - remove it from the original meal"},
                    value="copy", label="Action",
                ).props("outlined").classes("w-full mt-4")
                destination = ui.select(
                    destinations, value=next(iter(destinations)), label="Destination meal",
                ).props("outlined").classes("w-full")
                with ui.element("div").classes("rounded-xl bg-amber-50 border border-amber-100 p-3"):
                    ui.label("If the destination already has a group with this name, missing foods are merged. Existing destination amounts are kept.").classes("text-sm")

            def apply_transfer() -> None:
                try:
                    with get_session() as session:
                        result = transfer_group(
                            session, group.id, destination.value, mode.value,
                        )
                    dialog.close()
                    detail = f"{result.options_added} option(s) added"
                    if result.options_kept:
                        detail += f"; {result.options_kept} existing option(s) kept"
                    ui.notify(f"Group {result.action}: {detail}", type="positive", position="top")
                    catalog.refresh()
                except CatalogError as error:
                    notify_error(error)

            with ui.card_actions().classes("justify-end"):
                ui.button("Cancel", on_click=dialog.close).props("flat no-caps")
                ui.button("Apply", icon="drive_file_move", on_click=apply_transfer).props("unelevated no-caps")
        dialog.open()

    def shift_group(group_id: int, direction: int) -> None:
        try:
            with get_session() as session:
                move_group_position(session, group_id, direction)
            catalog.refresh()
        except CatalogError as error:
            notify_error(error)

    def group_edit_dialog(group) -> None:
        with ui.dialog() as dialog, ui.card().classes("w-[min(460px,95vw)] p-2"):
            with ui.card_section():
                ui.label("Edit rule group").classes("text-2xl font-black")
                group_name = ui.input("Group name", value=group.name).classes("w-full mt-4")
                required = ui.switch("Required in every generated meal", value=group.required)
            def save_group() -> None:
                try:
                    with get_session() as session:
                        update_group(session, group.id, group_name.value, required.value)
                    dialog.close()
                    catalog.refresh()
                except CatalogError as error:
                    notify_error(error)
            with ui.card_actions().classes("justify-end"):
                ui.button("Cancel", on_click=dialog.close).props("flat no-caps")
                ui.button("Save changes", icon="save", on_click=save_group).props("unelevated no-caps")
        dialog.open()

    def remove_group(group_id: int) -> None:
        with get_session() as session:
            delete_group(session, group_id)
        catalog.refresh()

    def remove_option(option_id: int) -> None:
        with get_session() as session:
            delete_option(session, option_id)
        catalog.refresh()

    def save_as_template_dialog(plan_id: int, patient_name: str) -> None:
        with ui.dialog() as dialog, ui.card().classes("w-[min(520px,95vw)] p-2"):
            with ui.card_section():
                ui.label("Save reusable plan template").classes("text-2xl font-black")
                ui.label(
                    "Copies every meal group, food, unit, and full-equivalent quantity. Future patients receive independent copies."
                ).classes("subtle")
                template_name = ui.input(
                    "Template name", value=f"{patient_name} structure"
                ).classes("w-full mt-4")

            def save_template() -> None:
                try:
                    with get_session() as session:
                        create_template_from_plan(session, plan_id, user.id, template_name.value or "")
                    dialog.close()
                    ui.notify("Reusable template saved", type="positive", position="top")
                    catalog.refresh()
                except TemplateError as error:
                    notify_error(error)

            with ui.card_actions().classes("justify-end"):
                ui.button("Cancel", on_click=dialog.close).props("flat no-caps")
                ui.button("Save template", icon="library_add", on_click=save_template).props("unelevated no-caps")
        dialog.open()

    def portion_calculator_dialog(plan_id: int, patient_name: str) -> None:
        with get_session() as session:
            groups = session.exec(select(MealGroup).where(
                MealGroup.plan_id == plan_id
            ).order_by(MealGroup.meal_type, MealGroup.sort_order)).all()
            for group in groups:
                _ = group.options

        quantity_controls = {}
        unit_controls = {}
        reference_labels = {}

        def reference_text(option_id: int) -> str:
            quantity = float(quantity_controls[option_id].value or 0)
            unit = unit_controls[option_id].value or ""
            return " · ".join(
                f"{label} {quantity * portion:.2f} {unit}"
                for label, portion in (("½", 1 / 2), ("⅓", 1 / 3), ("¼", 1 / 4), ("⅕", 1 / 5))
            )

        def refresh_reference(option_id: int) -> None:
            if option_id in reference_labels:
                reference_labels[option_id].set_text(reference_text(option_id))

        with ui.dialog() as dialog, ui.card().classes("w-[min(900px,97vw)] max-h-[94vh] p-2"):
            with ui.card_section().classes("pb-2"):
                ui.label("SMART PORTION WORKSHEET").classes("eyebrow")
                ui.label(f"{patient_name}'s full equivalents").classes("text-2xl font-black")
                ui.label(
                    "Edit every base portion in one place. Fraction previews show exactly what mixed recipes will use."
                ).classes("subtle")
            with ui.scroll_area().classes("w-full h-[68vh] px-4"):
                with ui.column().classes("w-full gap-4 pb-4"):
                    for group in groups:
                        with ui.card().classes("w-full bg-slate-50 p-4 shadow-none"):
                            with ui.row().classes("portion-heading w-full items-center justify-between gap-3"):
                                with ui.column().classes("gap-0"):
                                    ui.label(f"{group.meal_type.title()} · {group.name}").classes("text-lg font-black")
                                    ui.label("Full-equivalent amounts for this patient only").classes("text-xs subtle")
                                with ui.row().classes("items-end gap-2"):
                                    scale = ui.number("Scale group %", value=100, min=1, step=5).classes("w-32")

                                    def scale_group(g=group, scale_control=scale) -> None:
                                        factor = float(scale_control.value or 100) / 100
                                        for food in g.options:
                                            control = quantity_controls[food.id]
                                            control.set_value(round(float(control.value or 0) * factor, 2))
                                            refresh_reference(food.id)
                                        scale_control.set_value(100)

                                    ui.button("Apply %", on_click=scale_group).props("outline dense no-caps")
                            for option in group.options:
                                with ui.column().classes("food-row w-full gap-1 py-3"):
                                    with ui.row().classes("portion-option-row w-full items-center gap-3"):
                                        ui.label(option.name).classes("font-bold grow")
                                        quantity_controls[option.id] = ui.number(
                                            "Full quantity", value=option.quantity, min=0.01, step=0.1,
                                            on_change=lambda oid=option.id: refresh_reference(oid),
                                        ).classes("w-36")
                                        unit_controls[option.id] = ui.select(
                                            UNITS, value=option.unit, label="Unit",
                                            on_change=lambda oid=option.id: refresh_reference(oid),
                                        ).classes("w-32")
                                    reference_labels[option.id] = ui.label(
                                        reference_text(option.id)
                                    ).classes("text-xs text-indigo-700")

            def save_portions() -> None:
                try:
                    updates = [
                        (option_id, float(control.value), unit_controls[option_id].value)
                        for option_id, control in quantity_controls.items()
                    ]
                    with get_session() as session:
                        bulk_update_options(session, plan_id, updates)
                    dialog.close()
                    ui.notify("All patient portions saved", type="positive", position="top")
                    catalog.refresh()
                except (CatalogError, TypeError, ValueError) as error:
                    notify_error(error if isinstance(error, CatalogError) else CatalogError("Every quantity must be positive and have a unit."))

            with ui.card_actions().classes("justify-end px-4 pb-4"):
                ui.button("Cancel", on_click=dialog.close).props("flat no-caps")
                ui.button("Save all portions", icon="save", on_click=save_portions).props("unelevated no-caps")
        dialog.open()

    def guidance_manager_dialog(plan_id: int, patient_name: str) -> None:
        def item_form(item: PatientGuidance | None = None) -> None:
            with ui.dialog() as form, ui.card().classes("w-[min(560px,95vw)] p-2"):
                with ui.card_section():
                    ui.label("Edit guidance" if item else "Add guidance").classes("text-2xl font-black")
                    ui.label("This appears in the patient's Today, Wellness, and PDF views.").classes("subtle")
                    category = ui.select(
                        {"exercise": "Exercise", "advice": "Advice / reminder"},
                        value=item.category if item else "exercise", label="Section",
                    ).classes("w-full mt-4")
                    title = ui.input("Title", value=item.title if item else "").classes("w-full")
                    schedule = ui.input(
                        "When / schedule", value=item.schedule if item else "",
                        placeholder="e.g. Monday, Wednesday, Friday or After breakfast",
                    ).classes("w-full")
                    details = ui.textarea(
                        "Helpful instructions", value=item.details if item else "",
                        placeholder="Explain duration, sets, precautions, or the reminder in plain language.",
                    ).classes("w-full")

                def save_item() -> None:
                    try:
                        with get_session() as session:
                            save_guidance(
                                session, plan_id, category.value, title.value or "",
                                details.value or "", schedule.value or "", item.id if item else None,
                            )
                        form.close()
                        guidance_list.refresh()
                        ui.notify("Patient guidance saved", type="positive", position="top")
                    except GuidanceError as error:
                        notify_error(error)

                with ui.card_actions().classes("justify-end"):
                    ui.button("Cancel", on_click=form.close).props("flat no-caps")
                    ui.button("Save", icon="save", on_click=save_item).props("unelevated no-caps")
            form.open()

        def remove_item(guidance_id: int) -> None:
            try:
                with get_session() as session:
                    delete_guidance(session, plan_id, guidance_id)
                guidance_list.refresh()
            except GuidanceError as error:
                notify_error(error)

        with ui.dialog() as dialog, ui.card().classes("w-[min(760px,96vw)] max-h-[92vh] p-2"):
            with ui.card_section().classes("pb-2"):
                ui.label("PATIENT GUIDANCE").classes("eyebrow")
                ui.label(f"{patient_name}'s exercises and reminders").classes("text-2xl font-black")
                ui.label("Keep instructions short, actionable, and specific to this patient.").classes("subtle")

            @ui.refreshable
            def guidance_list() -> None:
                with get_session() as session:
                    items = guidance_for(session, plan_id)
                with ui.scroll_area().classes("w-full h-[58vh] px-4"):
                    with ui.column().classes("w-full gap-3 pb-3"):
                        if not items:
                            empty_state("self_improvement", "No guidance yet", "Add the patient's exercises, advice, or recurring reminders.")
                        for category, heading, icon in (
                            ("exercise", "Exercises", "fitness_center"),
                            ("advice", "Advice and reminders", "tips_and_updates"),
                        ):
                            category_items = [item for item in items if item.category == category]
                            if not category_items:
                                continue
                            with ui.row().classes("items-center gap-2 mt-2"):
                                ui.icon(icon).classes("text-indigo-600")
                                ui.label(heading).classes("text-lg font-black")
                            for item in category_items:
                                with ui.card().classes("w-full bg-slate-50 p-4 shadow-none"):
                                    with ui.row().classes("w-full items-start justify-between gap-3"):
                                        with ui.column().classes("gap-1 grow"):
                                            ui.label(item.title).classes("font-black")
                                            if item.schedule:
                                                ui.badge(item.schedule).props("outline color=primary")
                                            if item.details:
                                                ui.label(item.details).classes(
                                                    "guidance-manager-preview text-sm subtle"
                                                )
                                        with ui.row().classes("gap-0"):
                                            ui.button(icon="edit", on_click=lambda saved=item: item_form(saved)).props("flat dense round")
                                            ui.button(
                                                icon="delete_outline",
                                                on_click=lambda saved=item: confirm_dialog(
                                                    "Delete guidance?", saved.title,
                                                    lambda: remove_item(saved.id),
                                                ),
                                            ).props("flat dense round color=negative")

            guidance_list()
            with ui.card_actions().classes("justify-between px-4 pb-4"):
                ui.button("Close", on_click=dialog.close).props("flat no-caps")
                ui.button("Add guidance", icon="add", on_click=lambda: item_form()).props("unelevated no-caps")
        dialog.open()

    @ui.refreshable
    def catalog():
        with ui.column().classes("page-shell app-content gap-5 pb-14"):
            if not patients:
                with ui.card().classes("app-card w-full"):
                    empty_state("group_off", "No assigned patients", "An administrator must assign patients before you can create their plans.")
                return
            with ui.card().classes("app-card mobile-card w-full p-5"):
                with ui.row().classes("nutritionist-toolbar w-full items-center justify-between gap-4"):
                    ui.select(patient_choices, value=state["patient_id"], label="Editing patient", on_change=choose_patient).classes("w-full max-w-md")
                    ui.badge("Patient-scoped data").props("outline color=secondary")
            with get_session() as session:
                plan = selected_plan(session)
                reusable_templates = templates_for(session, None if user.role == "admin" else user.id)
                groups = []
                if plan:
                    groups = session.exec(select(MealGroup).where(MealGroup.plan_id == plan.id).order_by(MealGroup.meal_type, MealGroup.sort_order)).all()
                    for group in groups:
                        _ = group.options
            patient = selected_patient()
            if not plan:
                with ui.card().classes("app-card w-full"):
                    empty_state(
                        "assignment_late", f"{patient.full_name} has no plan",
                        "Start from the standard catalog or copy a reusable nutritionist template. The new plan remains independent.",
                    )
                    sources = {0: "Standard Nourish starter"}
                    sources.update({template.id: template.name for template in reusable_templates})
                    source = ui.select(
                        sources, value=0, label="Plan source"
                    ).classes("w-full max-w-md self-center")
                    ui.button(
                        "Create independent patient plan", icon="content_copy",
                        on_click=lambda: create_patient_plan_from_source(source.value or None),
                    ).props("unelevated no-caps").classes("self-center mb-7")
                return
            with ui.grid(columns=3).classes("summary-grid w-full gap-4"):
                for value, label in ((len(groups), "rule groups"), (sum(len(g.options) for g in groups), "food options"), (len({g.meal_type for g in groups}), "meal types")):
                    with ui.column().classes("metric p-4 gap-0"):
                        ui.label(str(value)).classes("metric-value text-2xl font-black")
                        ui.label(label).classes("metric-label text-sm subtle")
            with ui.row().classes("catalog-heading w-full justify-between items-center gap-3"):
                with ui.column().classes("gap-0"):
                    ui.label(f"{patient.full_name} · {plan.name}").classes("text-xl font-black")
                    ui.label("Changing 90 g to 110 g here does not affect any other patient.").classes("text-sm subtle")
                with ui.row().classes("nutritionist-actions gap-2 flex-wrap justify-end"):
                    ui.button(
                        "Portion worksheet", icon="calculate",
                        on_click=lambda pid=plan.id, name=patient.full_name: portion_calculator_dialog(pid, name),
                    ).props("unelevated no-caps")
                    ui.button(
                        "Save as template", icon="library_add",
                        on_click=lambda pid=plan.id, name=patient.full_name: save_as_template_dialog(pid, name),
                    ).props("outline no-caps")
                    ui.button(
                        "Wellness builder", icon="fitness_center",
                        on_click=lambda pid=patient.id: open_wellness_builder(pid),
                    ).props("outline no-caps")
                    ui.button(
                        "New rule group", icon="add",
                        on_click=lambda: open_group_dialog("breakfast"),
                    ).props("flat no-caps")
            with ui.card().classes("app-card mobile-card w-full p-4"):
                with ui.row().classes("w-full items-center gap-3"):
                    ui.icon("auto_awesome", color="primary", size="24px")
                    with ui.column().classes("gap-0 grow"):
                        ui.label("Fast nutritionist workflow").classes("font-black")
                        ui.label(
                            f"{len(reusable_templates)} reusable template(s) and {len(MASTER_FOODS)} master foods. Reorder cards, copy or move a complete group between meals, then adjust patient portions."
                        ).classes("text-sm subtle")
            for meal_type in MEAL_TYPES:
                typed_groups = [g for g in groups if g.meal_type == meal_type]
                with ui.column().classes("w-full gap-3"):
                    with ui.row().classes("w-full items-center justify-between gap-2"):
                        with ui.row().classes("items-center gap-2"):
                            ui.label(meal_type.title()).classes("text-2xl font-black")
                            ui.badge(f"{len(typed_groups)} groups").props("outline color=grey-7")
                        ui.button(
                            f"Add group to {meal_type.title()}", icon="add",
                            on_click=lambda mt=meal_type: open_group_dialog(mt),
                        ).props("flat dense no-caps color=primary")
                    with ui.grid(columns=2).classes("responsive-grid-2 w-full gap-4"):
                        for group in typed_groups:
                            with ui.card().classes("app-card mobile-card p-4"):
                                with ui.row().classes("catalog-group-header w-full items-start justify-between"):
                                    with ui.column().classes("gap-0"):
                                        ui.label(group.name).classes("text-lg font-black")
                                        ui.label(
                                            "Patient-specific portions totaling 1 equivalent"
                                            if group.required else "Optional · full prescribed amount"
                                        ).classes("text-xs subtle")
                                    with ui.row().classes("gap-0"):
                                        ui.button(
                                            icon="arrow_upward",
                                            on_click=lambda gid=group.id: shift_group(gid, -1),
                                        ).props("flat dense round color=grey-7").tooltip("Move block up")
                                        ui.button(
                                            icon="arrow_downward",
                                            on_click=lambda gid=group.id: shift_group(gid, 1),
                                        ).props("flat dense round color=grey-7").tooltip("Move block down")
                                        ui.button(icon="edit", on_click=lambda g=group: group_edit_dialog(g)).props("flat dense round color=grey-7")
                                        ui.button(icon="delete_outline", on_click=lambda g=group: confirm_dialog("Delete rule group?", f"This removes {g.name} only from {patient.full_name}'s plan.", lambda: remove_group(g.id))).props("flat dense round color=negative")
                                ui.button(
                                    "Copy / move block", icon="drive_file_move",
                                    on_click=lambda g=group: transfer_group_dialog(g),
                                ).props("flat dense no-caps color=primary").classes("self-start")
                                if not group.options:
                                    ui.label("No options—generation is blocked for this required group.").classes("text-sm text-negative py-4")
                                for option in group.options:
                                    with ui.row().classes("catalog-option-row food-row w-full items-center justify-between py-3"):
                                        with ui.column().classes("gap-0 min-w-0"):
                                            ui.label(option.name).classes("font-bold")
                                            ui.label(option.ingredient).classes("text-xs subtle")
                                            calories = option_calories(option)
                                            ui.label(
                                                f"≈ {calories:.0f} kcal · {reference_status(calorie_reference_for(option.ingredient, option.unit)) if option.calorie_quality != 'custom' else 'Custom / label'}"
                                                if calories is not None else "Calories need verification"
                                            ).classes("text-xs text-rose-700 font-semibold")
                                        with ui.row().classes("items-center gap-0"):
                                            ui.badge(f"{option.quantity:g} {option.unit}").props("outline color=primary")
                                            ui.button(icon="edit", on_click=lambda gid=group.id, o=option: option_dialog(gid, o)).props("flat dense round color=grey-7")
                                            ui.button(icon="close", on_click=lambda o=option: confirm_dialog("Delete food option?", f"Remove {o.name} from this patient?", lambda: remove_option(o.id))).props("flat dense round color=negative")
                                ui.button(
                                    "Add from master list", icon="playlist_add",
                                    on_click=lambda gid=group.id: option_dialog(gid),
                                ).props("flat no-caps color=primary").classes("self-start")
    catalog()


@ui.page("/nutritionist/wellness")
def nutritionist_wellness_page() -> None:
    user = require_role("nutritionist", "admin")
    if not user:
        return
    apply_theme()
    shell(
        "nutritionist", "Workout and wellness builder",
        "Build patient routines from a shared exercise library, reuse templates, and keep clinic reminders useful for everyone.", user,
    )
    with get_session() as session:
        if user.role == "admin":
            patients = list(session.exec(select(User).where(
                User.role == "patient", User.active == True  # noqa: E712
            ).order_by(User.full_name)).all())
        else:
            assignments = list(session.exec(select(PatientAssignment).where(
                PatientAssignment.nutritionist_id == user.id
            )).all())
            patient_ids = [assignment.patient_id for assignment in assignments]
            patients = list(session.exec(select(User).where(
                User.id.in_(patient_ids), User.active == True  # noqa: E712
            ).order_by(User.full_name)).all()) if patient_ids else []
    patient_choices = {patient.id: patient.full_name for patient in patients}
    requested_id = app.storage.user.get("wellness_patient_id")
    state = {
        "patient_id": requested_id if requested_id in patient_choices else (patients[0].id if patients else None)
    }

    def context() -> tuple[User | None, DietPlan | None]:
        if not state["patient_id"]:
            return None, None
        with get_session() as session:
            patient = session.get(User, state["patient_id"])
            plan = active_plan_for(session, state["patient_id"])
            return patient, plan

    def select_patient(event) -> None:
        state["patient_id"] = event.value
        app.storage.user["wellness_patient_id"] = event.value
        workspace.refresh()

    def run_change(action, message: str = "Changes saved") -> bool:
        try:
            with get_session() as session:
                action(session)
            ui.notify(message, type="positive", position="top")
            workspace.refresh()
            return True
        except (WellnessError, TypeError, ValueError) as error:
            notify_error(error if isinstance(error, WellnessError) else WellnessError("Check the prescription values and try again."))
            return False

    def workout_form(plan_id: int, workout: PatientWorkout | None = None) -> None:
        with ui.dialog() as dialog, ui.card().classes("responsive-dialog w-[min(560px,96vw)] p-2"):
            with ui.card_section():
                ui.label("Edit workout" if workout else "New patient workout").classes("text-2xl font-black")
                ui.label("Give the routine a clear name and tell the patient when to perform it.").classes("subtle")
                name = ui.input("Workout name", value=workout.name if workout else "").props("outlined").classes("w-full mt-4")
                schedule = ui.input(
                    "Schedule", value=workout.schedule if workout else "",
                    placeholder="e.g. Monday and Thursday",
                ).props("outlined").classes("w-full")
                description = ui.textarea(
                    "Patient instructions", value=workout.description if workout else "",
                    placeholder="Goal, warm-up, intensity, or other session-level notes.",
                ).props("outlined autogrow").classes("w-full")

            def save() -> None:
                success = run_change(
                    lambda session: update_workout(
                        session, workout.id, name.value or "", schedule.value or "", description.value or ""
                    ) if workout else create_workout(
                        session, plan_id, name.value or "", schedule.value or "", description.value or ""
                    ),
                    "Workout updated" if workout else "Workout created",
                )
                if success:
                    dialog.close()

            with ui.card_actions().classes("justify-end"):
                ui.button("Cancel", on_click=dialog.close).props("flat no-caps")
                ui.button("Save workout", icon="save", on_click=save).props("unelevated no-caps")
        dialog.open()

    def exercise_form(exercise: ExerciseCatalogItem | None = None, after_save=None) -> None:
        groups = [
            "Chest", "Back", "Shoulders", "Biceps", "Triceps", "Quadriceps",
            "Hamstrings", "Glutes", "Calves", "Core", "Full body", "Cardio", "Mobility",
        ]
        with ui.dialog() as dialog, ui.card().classes("responsive-dialog w-[min(620px,96vw)] p-2"):
            with ui.card_section():
                ui.label("Edit master exercise" if exercise else "Add to master exercise library").classes("text-2xl font-black")
                ui.label("Defaults speed up prescribing. Every patient workout can still override them.").classes("subtle")
                name = ui.input("Exercise name", value=exercise.name if exercise else "").props("outlined").classes("w-full mt-4")
                muscle = ui.select(
                    groups, value=exercise.muscle_group if exercise else "Full body",
                    label="Muscle group", new_value_mode="add-unique",
                ).props("outlined use-input").classes("w-full")
                equipment = ui.input("Equipment", value=exercise.equipment if exercise else "").props("outlined").classes("w-full")
                explanation = ui.textarea(
                    "What this exercise is",
                    value=exercise.explanation if exercise else "",
                    placeholder="Plain-language explanation of the movement and main muscles trained.",
                ).props("outlined autogrow").classes("w-full")
                with ui.row().classes("prescription-fields w-full gap-3"):
                    sets = ui.number("Default sets", value=exercise.default_sets if exercise else 3, min=1, step=1).props("outlined").classes("grow")
                    reps = ui.input("Default reps", value=exercise.default_reps if exercise else "10").props("outlined").classes("grow")
                    rest = ui.number("Rest (seconds)", value=exercise.default_rest_seconds if exercise else 60, min=0, step=15).props("outlined").classes("grow")
                instructions = ui.textarea(
                    "Technique instructions", value=exercise.instructions if exercise else "",
                    placeholder="Simple cues the patient can follow safely.",
                ).props("outlined autogrow").classes("w-full")

            def save() -> None:
                try:
                    with get_session() as session:
                        save_exercise(
                            session, name.value or "", muscle.value or "", equipment.value or "",
                            instructions.value or "", int(sets.value or 0), reps.value or "",
                            int(rest.value or 0), user.id, exercise.id if exercise else None,
                            explanation=explanation.value or "",
                        )
                    dialog.close()
                    ui.notify("Master exercise saved", type="positive", position="top")
                    if after_save:
                        after_save()
                except (WellnessError, TypeError, ValueError) as error:
                    notify_error(error if isinstance(error, WellnessError) else WellnessError("Enter valid exercise defaults."))

            with ui.card_actions().classes("justify-end"):
                ui.button("Cancel", on_click=dialog.close).props("flat no-caps")
                ui.button("Save exercise", icon="save", on_click=save).props("unelevated no-caps")
        dialog.open()

    def exercise_library_dialog() -> None:
        with ui.dialog() as dialog, ui.card().classes("responsive-dialog w-[min(900px,97vw)] max-h-[94vh] p-2"):
            with ui.card_section().classes("pb-2"):
                with ui.row().classes("dialog-heading w-full items-start justify-between gap-3"):
                    with ui.column().classes("gap-0"):
                        ui.label("MASTER EXERCISE LIBRARY").classes("eyebrow")
                        ui.label("Reusable exercises").classes("text-2xl font-black")
                        ui.label("Organized by muscle group with sensible prescription defaults.").classes("subtle")
                    ui.button("Add exercise", icon="add", on_click=lambda: exercise_form(after_save=library.refresh)).props("unelevated no-caps")

            @ui.refreshable
            def library() -> None:
                with get_session() as session:
                    exercises = exercise_catalog(session)
                grouped: dict[str, list[ExerciseCatalogItem]] = {}
                for exercise in exercises:
                    grouped.setdefault(exercise.muscle_group, []).append(exercise)
                with ui.scroll_area().classes("w-full h-[66vh] px-4"):
                    with ui.column().classes("w-full gap-4 pb-4"):
                        for muscle_group, group_exercises in grouped.items():
                            with ui.column().classes("w-full gap-2"):
                                with ui.row().classes("items-center gap-2"):
                                    ui.label(muscle_group).classes("font-black text-teal-800")
                                    ui.badge(str(len(group_exercises))).props("outline color=secondary")
                                for exercise in group_exercises:
                                    with ui.element("div").classes("library-row w-full rounded-xl border border-slate-200 p-3"):
                                        with ui.row().classes("library-row-main w-full items-start justify-between gap-3"):
                                            with ui.column().classes("gap-1 grow"):
                                                ui.label(exercise.name).classes("font-black")
                                                ui.label(exercise.equipment or "No equipment specified").classes("text-xs subtle")
                                                ui.label(exercise.explanation).classes("text-xs text-slate-700 leading-relaxed")
                                                with ui.row().classes("gap-1"):
                                                    ui.badge(f"{exercise.default_sets} sets").props("color=indigo-1 text-color=indigo-9")
                                                    ui.badge(f"{exercise.default_reps} reps").props("color=teal-1 text-color=teal-9")
                                                    ui.badge(format_rest(exercise.default_rest_seconds)).props("outline color=grey-7")
                                            with ui.row().classes("compact-icon-actions gap-0"):
                                                ui.button(icon="edit", on_click=lambda saved=exercise: exercise_form(saved, library.refresh)).props("flat dense round")
                                                ui.button(
                                                    icon="delete_outline",
                                                    on_click=lambda saved=exercise: confirm_dialog(
                                                        "Remove from master library?",
                                                        "Existing patient prescriptions keep their saved copy of this exercise.",
                                                        lambda: (run_change(lambda session: deactivate_exercise(session, saved.id), "Exercise removed"), library.refresh()),
                                                    ),
                                                ).props("flat dense round color=negative")
            library()
            with ui.card_actions().classes("justify-end"):
                ui.button("Done", on_click=dialog.close).props("flat no-caps")
        dialog.open()

    def reminder_form(reminder: StandardReminder | None = None, after_save=None) -> None:
        with ui.dialog() as dialog, ui.card().classes("responsive-dialog w-[min(560px,96vw)] p-2"):
            with ui.card_section():
                ui.label("Edit standard reminder" if reminder else "New standard reminder").classes("text-2xl font-black")
                ui.label("Active reminders appear passively for every patient; no daily checkbox is required.").classes("subtle")
                title = ui.input("Short title", value=reminder.title if reminder else "").props("outlined").classes("w-full mt-4")
                details = ui.textarea("Helpful explanation", value=reminder.details if reminder else "").props("outlined autogrow").classes("w-full")

            def save() -> None:
                try:
                    with get_session() as session:
                        save_standard_reminder(
                            session, title.value or "", details.value or "", user.id,
                            reminder.id if reminder else None,
                        )
                    dialog.close()
                    ui.notify("Standard reminder saved", type="positive", position="top")
                    workspace.refresh()
                    if after_save:
                        after_save()
                except WellnessError as error:
                    notify_error(error)

            with ui.card_actions().classes("justify-end"):
                ui.button("Cancel", on_click=dialog.close).props("flat no-caps")
                ui.button("Save reminder", icon="save", on_click=save).props("unelevated no-caps")
        dialog.open()

    def patient_reminder_form(
        plan_id: int, reminder: PatientReminder | None = None, after_save=None
    ) -> None:
        with ui.dialog() as dialog, ui.card().classes("responsive-dialog w-[min(560px,96vw)] p-2"):
            with ui.card_section():
                ui.label("Edit patient reminder" if reminder else "New patient reminder").classes("text-2xl font-black")
                ui.label("This reminder belongs only to the selected patient's profile.").classes("subtle")
                title = ui.input("Short title", value=reminder.title if reminder else "").props("outlined").classes("w-full mt-4")
                details = ui.textarea("Helpful explanation", value=reminder.details if reminder else "").props("outlined autogrow").classes("w-full")

            def save() -> None:
                if run_change(
                    lambda session: save_patient_reminder(
                        session, plan_id, title.value or "", details.value or "",
                        reminder.id if reminder else None,
                    ),
                    "Patient reminder saved",
                ):
                    dialog.close()
                    if after_save:
                        after_save()

            with ui.card_actions().classes("justify-end"):
                ui.button("Cancel", on_click=dialog.close).props("flat no-caps")
                ui.button("Save reminder", icon="save", on_click=save).props("unelevated no-caps")
        dialog.open()

    def save_reminder_template_dialog(reminder: PatientReminder, after_save=None) -> None:
        with ui.dialog() as dialog, ui.card().classes("responsive-dialog w-[min(520px,96vw)] p-2"):
            with ui.card_section():
                ui.label("Save reminder as template").classes("text-2xl font-black")
                ui.label("Future patient reminders will be independent copies.").classes("subtle")
                title = ui.input("Template title", value=reminder.title).props("outlined").classes("w-full mt-4")
                make_global = ui.switch("Make available to every nutritionist", value=False) if user.role == "admin" else None

            def save() -> None:
                if run_change(
                    lambda session: save_patient_reminder_as_template(
                        session, reminder.id, user.id, title.value or "",
                        make_global.value if make_global else False,
                    ), "Reminder template saved",
                ):
                    dialog.close()
                    if after_save:
                        after_save()

            with ui.card_actions().classes("justify-end"):
                ui.button("Cancel", on_click=dialog.close).props("flat no-caps")
                ui.button("Save template", icon="library_add", on_click=save).props("unelevated no-caps")
        dialog.open()

    def copy_reminder_dialog(reminder: PatientReminder, source_plan_id: int, after_save=None) -> None:
        with get_session() as session:
            destinations = {}
            for patient in patients:
                destination_plan = active_plan_for(session, patient.id)
                if destination_plan and destination_plan.id != source_plan_id:
                    destinations[destination_plan.id] = patient.full_name
        if not destinations:
            ui.notify("No other assigned patient has an active plan yet.", type="warning", position="top")
            return
        with ui.dialog() as dialog, ui.card().classes("responsive-dialog w-[min(520px,96vw)] p-2"):
            with ui.card_section():
                ui.label("Copy reminder to another patient").classes("text-2xl font-black")
                ui.label("The destination gets an independent copy that can be edited safely.").classes("subtle")
                destination = ui.select(destinations, value=next(iter(destinations)), label="Destination patient").props("outlined").classes("w-full mt-4")

            def copy() -> None:
                if run_change(
                    lambda session: copy_patient_reminder(session, reminder.id, int(destination.value)),
                    "Reminder copied to patient",
                ):
                    dialog.close()
                    if after_save:
                        after_save()

            with ui.card_actions().classes("justify-end"):
                ui.button("Cancel", on_click=dialog.close).props("flat no-caps")
                ui.button("Copy reminder", icon="content_copy", on_click=copy).props("unelevated no-caps")
        dialog.open()

    def reminders_dialog(plan_id: int) -> None:
        with ui.dialog() as dialog, ui.card().classes("responsive-dialog w-[min(900px,97vw)] max-h-[94vh] p-2"):
            with ui.card_section().classes("pb-2"):
                with ui.row().classes("dialog-heading w-full items-start justify-between gap-3"):
                    with ui.column().classes("gap-0"):
                        ui.label("REMINDER CENTER").classes("eyebrow")
                        ui.label("Patient, templates, and clinic defaults").classes("text-2xl font-black")
                        ui.label("Apply reusable copies to individual profiles; clinic defaults remain visible to everyone.").classes("subtle")
                    with ui.row().classes("responsive-actions gap-2"):
                        ui.button("New patient reminder", icon="person_add", on_click=lambda: patient_reminder_form(plan_id, after_save=reminder_list.refresh)).props("unelevated no-caps")
                        ui.button("New clinic default", icon="campaign", on_click=lambda: reminder_form(after_save=reminder_list.refresh)).props("outline no-caps")

            @ui.refreshable
            def reminder_list() -> None:
                with get_session() as session:
                    personal = patient_reminders(session, plan_id)
                    templates = reminder_templates_for(session, user.id, user.role == "admin")
                    standards = standard_reminders(session)
                with ui.scroll_area().classes("w-full h-[66vh] px-4"):
                    with ui.column().classes("w-full gap-4 pb-4"):
                        with ui.column().classes("w-full gap-2"):
                            ui.label("THIS PATIENT").classes("eyebrow")
                            if not personal:
                                ui.label("No patient-specific reminders yet.").classes("text-sm subtle")
                            for reminder in personal:
                                with ui.element("div").classes("library-row w-full rounded-xl border border-indigo-100 bg-indigo-50/40 p-4"):
                                    with ui.row().classes("library-row-main w-full items-start justify-between gap-3"):
                                        with ui.column().classes("gap-1 grow"):
                                            ui.label(reminder.title).classes("font-black")
                                            ui.label(reminder.details).classes("text-sm subtle break-anywhere")
                                        with ui.row().classes("compact-icon-actions gap-0"):
                                            ui.button(icon="edit", on_click=lambda saved=reminder: patient_reminder_form(plan_id, saved, reminder_list.refresh)).props("flat dense round")
                                            ui.button(icon="library_add", on_click=lambda saved=reminder: save_reminder_template_dialog(saved, reminder_list.refresh)).props("flat dense round color=primary").tooltip("Save as template")
                                            ui.button(icon="person_add", on_click=lambda saved=reminder: copy_reminder_dialog(saved, plan_id, reminder_list.refresh)).props("flat dense round color=secondary").tooltip("Copy to another patient")
                                            ui.button(
                                                icon="delete_outline",
                                                on_click=lambda saved=reminder: confirm_dialog(
                                                    "Delete patient reminder?", "The reusable template, if any, is not affected.",
                                                    lambda: (run_change(lambda session: delete_patient_reminder(session, saved.id), "Patient reminder deleted"), reminder_list.refresh()),
                                                ),
                                            ).props("flat dense round color=negative")

                        ui.separator()
                        with ui.column().classes("w-full gap-2"):
                            ui.label("REUSABLE REMINDER TEMPLATES").classes("eyebrow")
                            if not templates:
                                ui.label("Save any patient reminder as a template to reuse it here.").classes("text-sm subtle")
                            for template in templates:
                                with ui.element("div").classes("library-row w-full rounded-xl border border-teal-100 bg-teal-50/40 p-4"):
                                    with ui.row().classes("library-row-main w-full items-start justify-between gap-3"):
                                        with ui.column().classes("gap-1 grow"):
                                            ui.label(template.title).classes("font-black")
                                            ui.label(template.details).classes("text-sm subtle break-anywhere")
                                        with ui.row().classes("responsive-actions gap-1"):
                                            ui.button(
                                                "Apply", icon="content_copy",
                                                on_click=lambda saved=template: (run_change(lambda session: apply_reminder_template(session, plan_id, saved.id), "Template applied to patient"), reminder_list.refresh()),
                                            ).props("unelevated dense no-caps")
                                            if user.role == "admin" or template.created_by_id == user.id:
                                                ui.button(
                                                    icon="delete_outline",
                                                    on_click=lambda saved=template: confirm_dialog(
                                                        "Remove reminder template?", "Existing patient reminders are not affected.",
                                                        lambda: (run_change(lambda session: deactivate_reminder_template(session, saved.id), "Template removed"), reminder_list.refresh()),
                                                    ),
                                                ).props("flat dense round color=negative")

                        ui.separator()
                        with ui.column().classes("w-full gap-2"):
                            ui.label("CLINIC-WIDE DEFAULTS").classes("eyebrow")
                            for reminder in standards:
                                with ui.element("div").classes("library-row w-full rounded-xl border border-slate-200 p-4"):
                                    with ui.row().classes("library-row-main w-full items-start justify-between gap-3"):
                                        with ui.column().classes("gap-1 grow"):
                                            ui.label(reminder.title).classes("font-black")
                                            ui.label(reminder.details).classes("text-sm subtle break-anywhere")
                                        with ui.row().classes("compact-icon-actions gap-0"):
                                            ui.button(icon="edit", on_click=lambda saved=reminder: reminder_form(saved, reminder_list.refresh)).props("flat dense round")
                                            ui.button(
                                                icon="delete_outline",
                                                on_click=lambda saved=reminder: confirm_dialog(
                                                    "Remove this clinic default?", "It will disappear for every patient.",
                                                    lambda: (run_change(lambda session: deactivate_standard_reminder(session, saved.id), "Reminder removed"), reminder_list.refresh()),
                                                ),
                                            ).props("flat dense round color=negative")
            reminder_list()
            with ui.card_actions().classes("justify-end"):
                ui.button("Done", on_click=dialog.close).props("flat no-caps")
        dialog.open()

    def prescription_form(workout_id: int, item: PatientWorkoutExercise | None = None) -> None:
        with get_session() as session:
            catalog_items = exercise_catalog(session)
        catalog_choices = {
            exercise.id: f"{exercise.muscle_group} · {exercise.name}" for exercise in catalog_items
        }
        default_exercise = catalog_items[0] if catalog_items else None
        with ui.dialog() as dialog, ui.card().classes("responsive-dialog w-[min(620px,96vw)] p-2"):
            with ui.card_section():
                ui.label("Edit patient prescription" if item else "Add exercise from master library").classes("text-2xl font-black")
                ui.label("These values are saved specifically for this patient.").classes("subtle")
                selected = None
                if not item:
                    selected = ui.select(
                        catalog_choices, value=default_exercise.id if default_exercise else None,
                        label="Master exercise", with_input=True,
                    ).props("outlined use-input input-debounce=0").classes("w-full mt-4")
                muscle = ui.input(
                    "Muscle group",
                    value=item.muscle_group if item else (default_exercise.muscle_group if default_exercise else ""),
                ).props("outlined").classes("w-full" if item else "hidden")
                with ui.element("div").classes("w-full rounded-xl bg-indigo-50 border border-indigo-100 p-3"):
                    ui.label("WHAT THIS EXERCISE IS").classes("eyebrow")
                    exercise_explanation = ui.label(
                        item.explanation if item else (default_exercise.explanation if default_exercise else "Choose an exercise to see its explanation.")
                    ).classes("text-sm leading-relaxed")
                with ui.row().classes("prescription-fields w-full gap-3 mt-3"):
                    sets = ui.number(
                        "Sets", value=item.sets if item else (default_exercise.default_sets if default_exercise else 3),
                        min=1, step=1,
                    ).props("outlined").classes("grow")
                    reps = ui.input(
                        "Repetitions", value=item.reps if item else (default_exercise.default_reps if default_exercise else "10"),
                    ).props("outlined").classes("grow")
                    rest = ui.number(
                        "Rest (seconds)", value=item.rest_seconds if item else (default_exercise.default_rest_seconds if default_exercise else 60),
                        min=0, step=15,
                    ).props("outlined").classes("grow")
                notes = ui.textarea(
                    "Technique / patient notes",
                    value=item.notes if item else (default_exercise.instructions if default_exercise else ""),
                ).props("outlined autogrow").classes("w-full")

                if selected:
                    def choose_exercise(event) -> None:
                        exercise = next((candidate for candidate in catalog_items if candidate.id == event.value), None)
                        if exercise:
                            sets.set_value(exercise.default_sets)
                            reps.set_value(exercise.default_reps)
                            rest.set_value(exercise.default_rest_seconds)
                            notes.set_value(exercise.instructions)
                            exercise_explanation.set_text(exercise.explanation)
                    selected.on_value_change(choose_exercise)

            def save() -> None:
                try:
                    with get_session() as session:
                        if item:
                            update_workout_exercise(
                                session, item.id, int(sets.value or 0), reps.value or "",
                                int(rest.value or 0), notes.value or "", muscle.value or None,
                            )
                        else:
                            if not selected.value:
                                raise WellnessError("Choose an exercise from the master library.")
                            add_workout_exercise(
                                session, workout_id, int(selected.value), int(sets.value or 0),
                                reps.value or "", int(rest.value or 0), notes.value or "",
                            )
                    dialog.close()
                    ui.notify("Patient prescription saved", type="positive", position="top")
                    workspace.refresh()
                except (WellnessError, TypeError, ValueError) as error:
                    notify_error(error if isinstance(error, WellnessError) else WellnessError("Enter valid prescription values."))

            with ui.card_actions().classes("justify-between"):
                if not item:
                    ui.button("Add a new master exercise", icon="library_add", on_click=lambda: exercise_form()).props("flat no-caps")
                else:
                    ui.element("div")
                with ui.row().classes("gap-2"):
                    ui.button("Cancel", on_click=dialog.close).props("flat no-caps")
                    ui.button("Save prescription", icon="save", on_click=save).props("unelevated no-caps")
        dialog.open()

    def transfer_exercise_dialog(item: PatientWorkoutExercise, workouts: list[PatientWorkout]) -> None:
        destinations = {workout.id: workout.name for workout in workouts if workout.id != item.workout_id}
        if not destinations:
            ui.notify("Create another workout before copying or moving this exercise.", type="warning", position="top")
            return
        with ui.dialog() as dialog, ui.card().classes("responsive-dialog w-[min(520px,96vw)] p-2"):
            with ui.card_section():
                ui.label(f"Copy or move {item.exercise_name}").classes("text-2xl font-black")
                ui.label("The exact sets, repetitions, rest, and notes travel with it.").classes("subtle")
                mode = ui.select(
                    {"copy": "Copy — keep it in both workouts", "move": "Move — remove it from this workout"},
                    value="copy", label="Action",
                ).props("outlined").classes("w-full mt-4")
                destination = ui.select(destinations, value=next(iter(destinations)), label="Destination workout").props("outlined").classes("w-full")

            def transfer() -> None:
                if run_change(
                    lambda session: transfer_workout_exercise(session, item.id, int(destination.value), mode.value),
                    "Exercise copied" if mode.value == "copy" else "Exercise moved",
                ):
                    dialog.close()

            with ui.card_actions().classes("justify-end"):
                ui.button("Cancel", on_click=dialog.close).props("flat no-caps")
                ui.button("Apply", icon="drive_file_move", on_click=transfer).props("unelevated no-caps")
        dialog.open()

    def save_template_dialog(workout: PatientWorkout) -> None:
        with ui.dialog() as dialog, ui.card().classes("responsive-dialog w-[min(520px,96vw)] p-2"):
            with ui.card_section():
                ui.label("Save workout as template").classes("text-2xl font-black")
                ui.label("Future patient workouts are independent copies of this routine.").classes("subtle")
                name = ui.input("Template name", value=workout.name).props("outlined").classes("w-full mt-4")
                global_template = ui.switch("Make available to every nutritionist", value=False) if user.role == "admin" else None

            def save() -> None:
                if run_change(
                    lambda session: save_workout_as_template(
                        session, workout.id, name.value or "", user.id,
                        global_template.value if global_template else False,
                    ), "Workout template saved",
                ):
                    dialog.close()

            with ui.card_actions().classes("justify-end"):
                ui.button("Cancel", on_click=dialog.close).props("flat no-caps")
                ui.button("Save template", icon="library_add", on_click=save).props("unelevated no-caps")
        dialog.open()

    def save_block_template_dialog(workout: PatientWorkout, muscle_group: str) -> None:
        with ui.dialog() as dialog, ui.card().classes("responsive-dialog w-[min(520px,96vw)] p-2"):
            with ui.card_section():
                ui.label("Save exercise block as template").classes("text-2xl font-black")
                ui.label(
                    f"Copies the {muscle_group} section with its exact exercises, sets, repetitions, rest, explanations, and notes."
                ).classes("subtle")
                name = ui.input(
                    "Template name", value=f"{muscle_group} block"
                ).props("outlined").classes("w-full mt-4")
                global_template = ui.switch("Make available to every nutritionist", value=False) if user.role == "admin" else None

            def save() -> None:
                if run_change(
                    lambda session: save_exercise_block_as_template(
                        session, workout.id, muscle_group, name.value or "", user.id,
                        global_template.value if global_template else False,
                    ), "Exercise-block template saved",
                ):
                    dialog.close()

            with ui.card_actions().classes("justify-end"):
                ui.button("Cancel", on_click=dialog.close).props("flat no-caps")
                ui.button("Save block template", icon="library_add", on_click=save).props("unelevated no-caps")
        dialog.open()

    def templates_dialog(plan_id: int) -> None:
        with ui.dialog() as dialog, ui.card().classes("responsive-dialog w-[min(820px,97vw)] max-h-[94vh] p-2"):
            with ui.card_section().classes("pb-2"):
                ui.label("WORKOUT TEMPLATES").classes("eyebrow")
                ui.label("Start from a proven routine").classes("text-2xl font-black")
                ui.label("Applying a template creates a patient-specific copy you can freely adjust.").classes("subtle")

            @ui.refreshable
            def template_list() -> None:
                with get_session() as session:
                    templates = workout_templates_for(session, user.id, user.role == "admin")
                    entries = [(template, template_items(session, template.id)) for template in templates]
                    destination_workouts = workouts_for_plan(session, plan_id)
                workout_choices = {workout.id: workout.name for workout in destination_workouts}
                with ui.scroll_area().classes("w-full h-[62vh] px-4"):
                    with ui.column().classes("w-full gap-3 pb-4"):
                        if not entries:
                            empty_state("library_books", "No workout templates yet", "Save any patient workout as a reusable template.")
                        for template, items in entries:
                            with ui.card().classes("w-full bg-slate-50 p-4 shadow-none"):
                                with ui.row().classes("template-row w-full items-start justify-between gap-3"):
                                    with ui.column().classes("gap-1 grow"):
                                        ui.label(template.name).classes("font-black")
                                        ui.label(template.description or "Reusable workout structure").classes("text-sm subtle")
                                        with ui.row().classes("gap-1"):
                                            ui.badge(
                                                "Exercise block" if template.template_kind == "exercise_block" else "Full workout"
                                            ).props("color=teal-1 text-color=teal-9")
                                            ui.badge(f"{len(items)} exercises").props("outline color=primary")
                                    with ui.row().classes("responsive-actions gap-2"):
                                        if template.template_kind == "exercise_block":
                                            destination = ui.select(
                                                workout_choices,
                                                value=next(iter(workout_choices), None),
                                                label="Add to workout",
                                            ).props("outlined dense").classes("w-44")

                                            def apply_block(saved=template, target=destination) -> None:
                                                if not target.value:
                                                    ui.notify("Create a patient workout first.", type="warning", position="top")
                                                    return
                                                if run_change(
                                                    lambda session: apply_exercise_block_template(
                                                        session, int(target.value), saved.id
                                                    ), "Exercise block applied to workout",
                                                ):
                                                    dialog.close()
                                            ui.button("Apply block", icon="playlist_add", on_click=apply_block).props("unelevated dense no-caps")
                                        else:
                                            def apply(saved=template) -> None:
                                                if run_change(
                                                    lambda session: create_workout_from_template(session, plan_id, saved.id),
                                                    "Template applied to patient",
                                                ):
                                                    dialog.close()
                                            ui.button("Apply workout", icon="content_copy", on_click=apply).props("unelevated dense no-caps")
                                        if user.role == "admin" or template.created_by_id == user.id:
                                            ui.button(
                                                icon="delete_outline",
                                                on_click=lambda saved=template: confirm_dialog(
                                                    "Remove workout template?", "Existing patient workouts are not affected.",
                                                    lambda: (run_change(lambda session: deactivate_workout_template(session, saved.id), "Template removed"), template_list.refresh()),
                                                ),
                                            ).props("flat dense round color=negative")
            template_list()
            with ui.card_actions().classes("justify-end"):
                ui.button("Close", on_click=dialog.close).props("flat no-caps")
        dialog.open()

    @ui.refreshable
    def workspace() -> None:
        patient, plan = context()
        with ui.column().classes("page-shell app-content gap-5 pb-14"):
            if not patients:
                with ui.card().classes("app-card w-full"):
                    empty_state("group_off", "No assigned patients", "An administrator must assign a patient before you can build a wellness plan.")
                return
            with ui.card().classes("app-card mobile-card w-full p-5"):
                with ui.row().classes("nutritionist-toolbar w-full items-center justify-between gap-4"):
                    ui.select(patient_choices, value=state["patient_id"], label="Editing patient", on_change=select_patient).props("outlined").classes("w-full max-w-md")
                    ui.button("Back to meal plans", icon="arrow_back", on_click=lambda: ui.navigate.to("/nutritionist")).props("flat no-caps")
            if not plan:
                with ui.card().classes("app-card w-full"):
                    empty_state("assignment_late", "Create the patient's meal plan first", "The structured wellness plan attaches to the same patient-specific plan.")
                return

            with get_session() as session:
                workouts = workouts_for_plan(session, plan.id)
                workout_entries = [(workout, workout_items(session, workout.id)) for workout in workouts]
                templates = workout_templates_for(session, user.id, user.role == "admin")
                catalog_count = len(exercise_catalog(session))
                reminder_count = len(standard_reminders(session))
            exercise_total = sum(len(items) for _, items in workout_entries)

            with ui.grid(columns=3).classes("summary-grid w-full gap-4"):
                for value, label in (
                    (len(workouts), "patient workouts"),
                    (exercise_total, "exercise prescriptions"),
                    (len(templates), "reusable templates"),
                ):
                    with ui.column().classes("metric p-4 gap-0"):
                        ui.label(str(value)).classes("metric-value text-2xl font-black")
                        ui.label(label).classes("metric-label text-sm subtle")

            with ui.row().classes("builder-heading w-full items-start justify-between gap-4"):
                with ui.column().classes("gap-0 grow"):
                    ui.label(f"{patient.full_name}'s training plan").classes("text-2xl font-black")
                    ui.label("Reorder full workouts, duplicate them, or move individual exercises while preserving the exact prescription.").classes("text-sm subtle")
                with ui.row().classes("builder-actions responsive-actions gap-2 justify-end"):
                    ui.button("New workout", icon="add", on_click=lambda: workout_form(plan.id)).props("unelevated no-caps")
                    ui.button("Use template", icon="content_copy", on_click=lambda: templates_dialog(plan.id)).props("outline no-caps")
                    ui.button(f"Exercise library · {catalog_count}", icon="fitness_center", on_click=exercise_library_dialog).props("outline no-caps")
                    ui.button(
                        f"Reminder center · {reminder_count}", icon="tips_and_updates",
                        on_click=lambda pid=plan.id: reminders_dialog(pid),
                    ).props("flat no-caps")

            if not workout_entries:
                with ui.card().classes("app-card w-full"):
                    empty_state("fitness_center", "Build the first workout", "Create a blank routine or apply a reusable workout template.")

            for workout_index, (workout, items) in enumerate(workout_entries, start=1):
                with ui.card().classes("builder-workout-card app-card mobile-card w-full p-0 overflow-hidden"):
                    with ui.element("div").classes("builder-workout-header w-full p-4 bg-slate-900 text-white"):
                        with ui.row().classes("builder-workout-header-row w-full items-start justify-between gap-3"):
                            with ui.row().classes("items-start gap-3 grow"):
                                with ui.element("div").classes("h-9 w-9 rounded-xl bg-white/10 flex items-center justify-center font-black shrink-0"):
                                    ui.label(str(workout_index))
                                with ui.column().classes("gap-1 grow"):
                                    ui.label(workout.name).classes("text-lg font-black break-anywhere")
                                    if workout.schedule:
                                        ui.label(workout.schedule).classes("text-xs text-slate-300")
                                    if workout.description:
                                        ui.label(workout.description).classes("text-sm text-slate-300")
                            with ui.row().classes("compact-icon-actions gap-0"):
                                ui.button(icon="arrow_upward", on_click=lambda wid=workout.id: run_change(lambda session: move_workout_position(session, wid, -1), "Workout moved")).props("flat dense round color=white").tooltip("Move workout up")
                                ui.button(icon="arrow_downward", on_click=lambda wid=workout.id: run_change(lambda session: move_workout_position(session, wid, 1), "Workout moved")).props("flat dense round color=white").tooltip("Move workout down")
                                ui.button(icon="edit", on_click=lambda saved=workout: workout_form(plan.id, saved)).props("flat dense round color=white")
                                with ui.button(icon="more_vert").props("flat dense round color=white"):
                                    with ui.menu():
                                        ui.menu_item("Duplicate workout", lambda wid=workout.id: run_change(lambda session: duplicate_workout(session, wid), "Workout duplicated"))
                                        ui.menu_item("Save as template", lambda saved=workout: save_template_dialog(saved))
                                        ui.separator()
                                        ui.menu_item("Delete workout", lambda saved=workout: confirm_dialog(
                                            "Delete workout?", "This removes its patient prescriptions but not the master exercises.",
                                            lambda: run_change(lambda session: delete_workout(session, saved.id), "Workout deleted"),
                                        ))
                    with ui.column().classes("w-full gap-4 p-4"):
                        if not items:
                            ui.label("No exercises yet. Add the first prescription from the master library.").classes("text-sm subtle")
                        for muscle_group, grouped_items in items_by_muscle_group(items):
                            with ui.column().classes("muscle-section w-full gap-2"):
                                with ui.row().classes("items-center gap-2"):
                                    ui.label(muscle_group or "Full body").classes("text-sm font-black uppercase tracking-wide text-teal-800")
                                    ui.separator().classes("grow")
                                    ui.button(
                                        "Save block", icon="library_add",
                                        on_click=lambda saved=workout, group=muscle_group: save_block_template_dialog(saved, group),
                                    ).props("flat dense no-caps color=primary")
                                for item in grouped_items:
                                    with ui.element("div").classes("builder-exercise-row w-full rounded-xl border border-slate-200 bg-slate-50 p-3"):
                                        with ui.row().classes("builder-exercise-main w-full items-start justify-between gap-3"):
                                            with ui.column().classes("gap-1 grow"):
                                                ui.label(item.exercise_name).classes("font-black")
                                                if item.equipment:
                                                    ui.label(item.equipment).classes("text-xs subtle")
                                                with ui.row().classes("prescription-badges gap-1"):
                                                    ui.badge(f"{item.sets} sets").props("color=indigo-1 text-color=indigo-9")
                                                    ui.badge(f"{item.reps} reps").props("color=teal-1 text-color=teal-9")
                                                    ui.badge(format_rest(item.rest_seconds)).props("outline color=grey-7")
                                                ui.label(f"What it is: {item.explanation}").classes("guidance-preview text-xs text-slate-700")
                                                if item.notes:
                                                    ui.label(f"Notes: {item.notes}").classes("guidance-preview text-xs subtle")
                                            with ui.row().classes("compact-icon-actions gap-0"):
                                                ui.button(icon="arrow_upward", on_click=lambda iid=item.id: run_change(lambda session: move_workout_exercise_position(session, iid, -1), "Exercise moved")).props("flat dense round").tooltip("Move up")
                                                ui.button(icon="arrow_downward", on_click=lambda iid=item.id: run_change(lambda session: move_workout_exercise_position(session, iid, 1), "Exercise moved")).props("flat dense round").tooltip("Move down")
                                                ui.button(icon="edit", on_click=lambda saved=item: prescription_form(saved.workout_id, saved)).props("flat dense round")
                                                ui.button(icon="drive_file_move", on_click=lambda saved=item, routines=workouts: transfer_exercise_dialog(saved, routines)).props("flat dense round color=primary").tooltip("Copy or move")
                                                ui.button(
                                                    icon="delete_outline",
                                                    on_click=lambda saved=item: confirm_dialog(
                                                        "Remove exercise from this workout?", "The master exercise remains available.",
                                                        lambda: run_change(lambda session: delete_workout_exercise(session, saved.id), "Exercise removed"),
                                                    ),
                                                ).props("flat dense round color=negative")
                        ui.button("Add from master exercise library", icon="playlist_add", on_click=lambda wid=workout.id: prescription_form(wid)).props("flat no-caps color=primary").classes("self-start")
    workspace()


@ui.page("/admin")
def admin_page() -> None:
    user = require_role("admin")
    if not user:
        return
    apply_theme()
    shell("admin", "People and access", "Only administrators can create nutritionists and connect them with patients.", user)

    def create_nutritionist_account() -> None:
        try:
            with get_session() as session:
                create_user(session, nutritionist_email.value or "", nutritionist_name.value or "", nutritionist_password.value or "", "nutritionist")
            account_dialog.close()
            ui.notify("Nutritionist account created", type="positive", position="top")
            directory.refresh()
        except AuthError as error:
            notify_error(error)

    with ui.dialog() as account_dialog, ui.card().classes("w-[min(500px,95vw)] p-2"):
        with ui.card_section():
            ui.label("Create nutritionist").classes("text-2xl font-black")
            ui.label("Patients cannot grant themselves this role.").classes("subtle")
            nutritionist_name = ui.input("Full name").classes("w-full mt-4")
            nutritionist_email = ui.input("Email").props("type=email").classes("w-full")
            nutritionist_password = ui.input("Temporary password", password=True, password_toggle_button=True).classes("w-full")
        with ui.card_actions().classes("justify-end"):
            ui.button("Cancel", on_click=account_dialog.close).props("flat no-caps")
            ui.button("Create account", icon="person_add", on_click=create_nutritionist_account).props("unelevated no-caps")

    def make_assignment(patient_control, nutritionist_control) -> None:
        try:
            with get_session() as session:
                assign_patient(session, nutritionist_control.value, patient_control.value)
            ui.notify("Patient assigned", type="positive", position="top")
            directory.refresh()
        except AuthError as error:
            notify_error(error)

    @ui.refreshable
    def directory():
        with get_session() as session:
            patients = session.exec(select(User).where(User.role == "patient").order_by(User.full_name)).all()
            nutritionists = session.exec(select(User).where(User.role == "nutritionist").order_by(User.full_name)).all()
            assignments = session.exec(select(PatientAssignment)).all()
        with ui.column().classes("page-shell app-content gap-5 pb-14"):
            with ui.grid(columns=3).classes("summary-grid w-full gap-4"):
                for value, label in ((len(patients), "patients"), (len(nutritionists), "nutritionists"), (len(assignments), "assignments")):
                    with ui.column().classes("metric p-4 gap-0"):
                        ui.label(str(value)).classes("metric-value text-2xl font-black")
                        ui.label(label).classes("metric-label text-sm subtle")
            with ui.row().classes("w-full justify-end"):
                ui.button("New nutritionist", icon="person_add", on_click=account_dialog.open).props("unelevated no-caps")
            with ui.card().classes("app-card mobile-card w-full p-5"):
                ui.label("Assign a patient").classes("text-xl font-black")
                ui.label("A patient may be connected to more than one nutritionist when needed.").classes("text-sm subtle")
                with ui.row().classes("admin-assignment w-full gap-3 items-end"):
                    patient_control = ui.select({p.id: p.full_name for p in patients}, label="Patient").classes("grow")
                    nutritionist_control = ui.select({n.id: n.full_name for n in nutritionists}, label="Nutritionist").classes("grow")
                    ui.button("Assign", icon="link", on_click=lambda: make_assignment(patient_control, nutritionist_control)).props("unelevated no-caps")
            with ui.grid(columns=2).classes("responsive-grid-2 w-full gap-4"):
                for nutritionist in nutritionists:
                    assigned_ids = [a.patient_id for a in assignments if a.nutritionist_id == nutritionist.id]
                    with ui.card().classes("app-card mobile-card p-5"):
                        ui.label(nutritionist.full_name).classes("text-lg font-black")
                        ui.label(nutritionist.email).classes("long-email text-sm subtle")
                        ui.separator().classes("my-3")
                        if not assigned_ids:
                            ui.label("No patients assigned").classes("text-sm subtle")
                        for patient in [p for p in patients if p.id in assigned_ids]:
                            ui.label(patient.full_name).classes("text-sm font-medium")
    directory()
