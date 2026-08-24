from datetime import date, timedelta
import os

from nicegui import app, ui
from sqlmodel import select

from ..database import get_session
from ..models import DietPlan, MealGroup, PatientAssignment, User
from ..seed import create_patient_plan
from ..services.auth import AuthError, assign_patient, authenticate, create_user
from ..services.catalog import (
    CatalogError, bulk_update_options, create_group, create_option, delete_group, delete_option,
    update_group, update_option,
)
from ..services.planner import (
    aggregate_groceries, assign_meal, meals_in_week, remove_meal, week_start,
)
from ..services.rules import (
    MealValidationError, generate_meal, groups_for, meal_signature, validate_meal,
)
from ..services.templates import (
    TemplateError, create_patient_plan_from_template, create_template_from_plan, templates_for,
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


def notify_error(error: Exception) -> None:
    ui.notify(str(error), type="negative", position="top")


def role_home(role: str) -> str:
    return {"patient": "/", "nutritionist": "/nutritionist", "admin": "/admin"}.get(role, "/login")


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


def auth_card(title: str, subtitle: str):
    apply_theme()
    with ui.column().classes("min-h-screen w-full items-center justify-center p-4"):
        with ui.card().classes("app-card w-[min(460px,96vw)] p-7"):
            with ui.row().classes("items-center gap-3 mb-4"):
                with ui.element("div").classes("h-11 w-11 rounded-xl bg-indigo-600 text-white flex items-center justify-center"):
                    ui.icon("restaurant", size="25px")
                with ui.column().classes("gap-0"):
                    ui.label("Nourish Plan").classes("text-xl font-black")
                    ui.label("Meal rules, made practical").classes("text-xs subtle")
            ui.label(title).classes("text-3xl font-black")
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
    shell(user.role, "Your profile", "Account identity and access are controlled here.", user)
    with ui.column().classes("page-shell pb-14"):
        with ui.card().classes("app-card w-full max-w-2xl p-6"):
            ui.label(user.full_name).classes("text-2xl font-black")
            ui.label(user.email).classes("subtle")
            ui.badge(user.role.title()).props("outline color=primary").classes("mt-2")

            def logout() -> None:
                app.storage.user.clear()
                ui.navigate.to("/login")

            ui.button("Sign out", icon="logout", on_click=logout).props("outline no-caps").classes("mt-5 self-start")


@ui.page("/")
def patient_page() -> None:
    user = require_role("patient")
    if not user:
        return
    apply_theme()
    shell(
        "patient", f"{user.full_name.split()[0]}'s week, exactly on plan",
        "Generate a complete meal, build one yourself, or replace only one group—all from your approved options.", user,
    )
    with get_session() as session:
        plan = active_plan_for(session, user.id)
    if not plan:
        with ui.card().classes("app-card page-shell p-6"):
            empty_state("hourglass_top", "Your plan is not ready yet", "An administrator must assign a nutritionist, who can then create your personal portions.")
        return
    state = {"week": week_start(), "draft": [], "signature": None, "day": date.today(), "meal_type": "breakfast"}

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

        with ui.dialog() as picker, ui.card().classes("w-[min(560px,95vw)] p-2"):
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

        with ui.dialog() as builder, ui.card().classes("w-[min(680px,96vw)] max-h-[92vh] p-2"):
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

    with ui.dialog() as generator_dialog, ui.card().classes("w-[min(650px,95vw)] p-1"):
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
                        ui.button("Change", icon="swap_horiz", on_click=lambda gid=group_id: choose_group_option(gid)).props("flat dense no-caps")

        render_draft()
        with ui.card_actions().classes("justify-between px-4 pb-4 pt-4"):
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
        with ui.column().classes("page-shell gap-5 pb-14"):
            with ui.grid(columns=3).classes("w-full gap-4 max-sm:grid-cols-1"):
                for icon, value, label, tint in (
                    ("event_available", f"{len(meals)}/21", "meals planned", "text-indigo-600 bg-indigo-50"),
                    ("calendar_today", f"{unique_days}/7", "days started", "text-teal-700 bg-teal-50"),
                    ("shopping_basket", str(len(groceries)), "grocery lines", "text-amber-700 bg-amber-50"),
                ):
                    with ui.row().classes("metric p-4 items-center gap-4"):
                        with ui.element("div").classes(f"h-11 w-11 rounded-xl flex items-center justify-center {tint}"):
                            ui.icon(icon, size="24px")
                        with ui.column().classes("gap-0"):
                            ui.label(value).classes("text-2xl font-black")
                            ui.label(label).classes("text-sm subtle")
            with ui.row().classes("w-full items-center justify-between gap-3"):
                with ui.column().classes("gap-0"):
                    ui.label(f"{start:%B %d} – {start + timedelta(days=6):%B %d}").classes("text-xl font-black")
                    ui.label("Select a slot, then generate or build from approved options.").classes("text-sm subtle")
                with ui.row().classes("gap-1"):
                    ui.button(icon="chevron_left", on_click=lambda: change_week(-7)).props("flat round")
                    ui.button("Today", on_click=lambda: (state.update(week=week_start()), dashboard.refresh())).props("outline no-caps")
                    ui.button(icon="chevron_right", on_click=lambda: change_week(7)).props("flat round")
            with ui.element("div").classes("week-grid"):
                for offset in range(7):
                    day = start + timedelta(days=offset)
                    with ui.card().classes("app-card day-card p-3"):
                        with ui.row().classes("w-full justify-between items-start mb-1"):
                            with ui.column().classes("gap-0"):
                                ui.label(day.strftime("%A")).classes("font-black")
                                ui.label(day.strftime("%b %d")).classes("text-xs subtle")
                            if day == date.today():
                                ui.badge("Today").props("color=primary")
                        for meal_type in MEAL_TYPES:
                            saved = next((m for m in meals if m.planned_date == day and m.meal_type == meal_type), None)
                            with ui.column().classes("slot slot-filled w-full p-2 mt-2" if saved else "slot w-full p-2 mt-2"):
                                with ui.row().classes("w-full items-center justify-between"):
                                    ui.label(meal_type.title()).classes("text-xs uppercase tracking-wide font-bold text-indigo-600")
                                    if saved:
                                        ui.button(icon="close", on_click=lambda mid=saved.id: delete_saved(mid)).props("flat dense round size=xs color=grey-6")
                                if saved:
                                    ui.label(" + ".join(saved_item_name(item) for item in saved.items)).classes("text-xs leading-snug")
                                    ui.button("Edit meal", icon="edit", on_click=lambda d=day, mt=meal_type, sm=saved: open_generator(d, mt, sm)).props("flat dense no-caps color=primary").classes("self-start -ml-2")
                                else:
                                    ui.button("Plan meal", icon="add", on_click=lambda d=day, mt=meal_type: open_generator(d, mt)).props("flat dense no-caps color=grey-7").classes("self-start -ml-2")
            with ui.card().classes("app-card w-full p-5"):
                with ui.row().classes("w-full items-start justify-between"):
                    with ui.column().classes("gap-0"):
                        ui.label("Grocery totals").classes("text-xl font-black")
                        ui.label("Calculated live from this displayed week.").classes("text-sm subtle")
                    ui.badge(f"{len(groceries)} items").props("outline color=secondary")
                if not groceries:
                    empty_state("shopping_cart", "Nothing to buy yet", "Plan at least one meal and exact quantities will appear here.")
                else:
                    with ui.grid(columns=2).classes("w-full gap-x-8 max-sm:grid-cols-1 mt-3"):
                        for row in groceries:
                            with ui.row().classes("food-row w-full justify-between py-3"):
                                ui.label(str(row["ingredient"])).classes("font-medium")
                                ui.label(f'{row["quantity"]:g} {row["unit"]}').classes("font-bold text-teal-700")
    dashboard()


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

    def option_dialog(group_id: int, option=None) -> None:
        with ui.dialog() as dialog, ui.card().classes("w-[min(520px,95vw)] p-2"):
            with ui.card_section():
                ui.label("Edit food option" if option else "Add food option").classes("text-2xl font-black")
                ui.label("Set this patient's full-equivalent amount. Meal fractions scale from it.").classes("subtle")
                option_name = ui.input("Patient-facing name", value=option.name if option else "").classes("w-full mt-4")
                ingredient = ui.input("Grocery ingredient", value=option.ingredient if option else "").classes("w-full")
                with ui.row().classes("w-full gap-3"):
                    quantity = ui.number("Full-equivalent quantity", value=option.quantity if option else None, min=0, step=0.1).classes("grow")
                    unit = ui.select(UNITS, value=option.unit if option else "g", label="Unit").classes("grow")

            def save_option() -> None:
                try:
                    with get_session() as session:
                        if option:
                            update_option(session, option.id, option_name.value, ingredient.value, quantity.value, unit.value)
                        else:
                            create_option(session, group_id, option_name.value, ingredient.value, quantity.value, unit.value)
                    dialog.close()
                    ui.notify("Patient-specific option saved", type="positive", position="top")
                    catalog.refresh()
                except (CatalogError, TypeError) as error:
                    notify_error(CatalogError("Enter a name, ingredient, positive quantity, and unit.") if isinstance(error, TypeError) else error)
            with ui.card_actions().classes("justify-end"):
                ui.button("Cancel", on_click=dialog.close).props("flat no-caps")
                ui.button("Save option", icon="save", on_click=save_option).props("unelevated no-caps")
        dialog.open()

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
                            with ui.row().classes("w-full items-center justify-between gap-3"):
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
                                    with ui.row().classes("w-full items-center gap-3"):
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

    @ui.refreshable
    def catalog():
        with ui.column().classes("page-shell gap-5 pb-14"):
            if not patients:
                with ui.card().classes("app-card w-full"):
                    empty_state("group_off", "No assigned patients", "An administrator must assign patients before you can create their plans.")
                return
            with ui.card().classes("app-card w-full p-5"):
                with ui.row().classes("w-full items-center justify-between gap-4"):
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
            with ui.grid(columns=3).classes("w-full gap-4 max-sm:grid-cols-1"):
                for value, label in ((len(groups), "rule groups"), (sum(len(g.options) for g in groups), "food options"), (len({g.meal_type for g in groups}), "meal types")):
                    with ui.column().classes("metric p-4 gap-0"):
                        ui.label(str(value)).classes("text-2xl font-black")
                        ui.label(label).classes("text-sm subtle")
            with ui.row().classes("w-full justify-between items-center"):
                with ui.column().classes("gap-0"):
                    ui.label(f"{patient.full_name} · {plan.name}").classes("text-xl font-black")
                    ui.label("Changing 90 g to 110 g here does not affect any other patient.").classes("text-sm subtle")
                with ui.row().classes("gap-2 flex-wrap justify-end"):
                    ui.button(
                        "Portion worksheet", icon="calculate",
                        on_click=lambda pid=plan.id, name=patient.full_name: portion_calculator_dialog(pid, name),
                    ).props("unelevated no-caps")
                    ui.button(
                        "Save as template", icon="library_add",
                        on_click=lambda pid=plan.id, name=patient.full_name: save_as_template_dialog(pid, name),
                    ).props("outline no-caps")
                    ui.button("New rule group", icon="add", on_click=group_dialog.open).props("flat no-caps")
            with ui.card().classes("app-card w-full p-4"):
                with ui.row().classes("w-full items-center gap-3"):
                    ui.icon("auto_awesome", color="primary", size="24px")
                    with ui.column().classes("gap-0 grow"):
                        ui.label("Fast nutritionist workflow").classes("font-black")
                        ui.label(
                            f"{len(reusable_templates)} reusable template(s). Save a proven structure once, copy it to new patients, then adjust all portions together in the worksheet."
                        ).classes("text-sm subtle")
            for meal_type in MEAL_TYPES:
                typed_groups = [g for g in groups if g.meal_type == meal_type]
                with ui.column().classes("w-full gap-3"):
                    with ui.row().classes("items-center gap-2"):
                        ui.label(meal_type.title()).classes("text-2xl font-black")
                        ui.badge(f"{len(typed_groups)} groups").props("outline color=grey-7")
                    with ui.grid(columns=2).classes("w-full gap-4 max-md:grid-cols-1"):
                        for group in typed_groups:
                            with ui.card().classes("app-card p-4"):
                                with ui.row().classes("w-full items-start justify-between"):
                                    with ui.column().classes("gap-0"):
                                        ui.label(group.name).classes("text-lg font-black")
                                        ui.label(
                                            "Patient-specific portions totaling 1 equivalent"
                                            if group.required else "Optional · full prescribed amount"
                                        ).classes("text-xs subtle")
                                    with ui.row().classes("gap-0"):
                                        ui.button(icon="edit", on_click=lambda g=group: group_edit_dialog(g)).props("flat dense round color=grey-7")
                                        ui.button(icon="delete_outline", on_click=lambda g=group: confirm_dialog("Delete rule group?", f"This removes {g.name} only from {patient.full_name}'s plan.", lambda: remove_group(g.id))).props("flat dense round color=negative")
                                if not group.options:
                                    ui.label("No options—generation is blocked for this required group.").classes("text-sm text-negative py-4")
                                for option in group.options:
                                    with ui.row().classes("food-row w-full items-center justify-between py-3"):
                                        with ui.column().classes("gap-0 min-w-0"):
                                            ui.label(option.name).classes("font-bold")
                                            ui.label(option.ingredient).classes("text-xs subtle")
                                        with ui.row().classes("items-center gap-0"):
                                            ui.badge(f"{option.quantity:g} {option.unit}").props("outline color=primary")
                                            ui.button(icon="edit", on_click=lambda gid=group.id, o=option: option_dialog(gid, o)).props("flat dense round color=grey-7")
                                            ui.button(icon="close", on_click=lambda o=option: confirm_dialog("Delete food option?", f"Remove {o.name} from this patient?", lambda: remove_option(o.id))).props("flat dense round color=negative")
                                ui.button("Add option", icon="add", on_click=lambda gid=group.id: option_dialog(gid)).props("flat no-caps color=primary").classes("self-start")
    catalog()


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
        with ui.column().classes("page-shell gap-5 pb-14"):
            with ui.grid(columns=3).classes("w-full gap-4 max-sm:grid-cols-1"):
                for value, label in ((len(patients), "patients"), (len(nutritionists), "nutritionists"), (len(assignments), "assignments")):
                    with ui.column().classes("metric p-4 gap-0"):
                        ui.label(str(value)).classes("text-2xl font-black")
                        ui.label(label).classes("text-sm subtle")
            with ui.row().classes("w-full justify-end"):
                ui.button("New nutritionist", icon="person_add", on_click=account_dialog.open).props("unelevated no-caps")
            with ui.card().classes("app-card w-full p-5"):
                ui.label("Assign a patient").classes("text-xl font-black")
                ui.label("A patient may be connected to more than one nutritionist when needed.").classes("text-sm subtle")
                with ui.row().classes("w-full gap-3 items-end"):
                    patient_control = ui.select({p.id: p.full_name for p in patients}, label="Patient").classes("grow")
                    nutritionist_control = ui.select({n.id: n.full_name for n in nutritionists}, label="Nutritionist").classes("grow")
                    ui.button("Assign", icon="link", on_click=lambda: make_assignment(patient_control, nutritionist_control)).props("unelevated no-caps")
            with ui.grid(columns=2).classes("w-full gap-4 max-md:grid-cols-1"):
                for nutritionist in nutritionists:
                    assigned_ids = [a.patient_id for a in assignments if a.nutritionist_id == nutritionist.id]
                    with ui.card().classes("app-card p-5"):
                        ui.label(nutritionist.full_name).classes("text-lg font-black")
                        ui.label(nutritionist.email).classes("text-sm subtle")
                        ui.separator().classes("my-3")
                        if not assigned_ids:
                            ui.label("No patients assigned").classes("text-sm subtle")
                        for patient in [p for p in patients if p.id in assigned_ids]:
                            ui.label(patient.full_name).classes("text-sm font-medium")
    directory()
