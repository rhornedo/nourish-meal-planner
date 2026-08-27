import logging
import os

from nicegui import run, ui

from meal_planner.database import create_db_and_tables, get_session
from meal_planner.clinic_seed import ensure_clinic_profiles
from meal_planner.seed import seed_database
from meal_planner.services.wellness import ensure_wellness_data
from meal_planner.services.nutrition import ensure_calorie_data
from meal_planner.ui import pages  # noqa: F401


# Some restricted environments disallow OS semaphores. The app does not call
# run.cpu_bound, so it can safely continue without NiceGUI's optional process pool.
_nicegui_setup = run.setup


def _setup_execution_pool() -> None:
    try:
        _nicegui_setup()
    except PermissionError:
        logging.warning("Process pool unavailable; continuing without CPU workers.")


run.setup = _setup_execution_pool

create_db_and_tables()
with get_session() as session:
    seed_database(session)
    ensure_clinic_profiles(session)
    ensure_calorie_data(session)
    ensure_wellness_data(session)

ui.run(
    title="MealPlan",
    favicon="🍽️",
    # localhost is the reliable default for macOS development. Render sets
    # HOST=0.0.0.0 so the deployed service remains publicly reachable.
    host=os.getenv("HOST", "127.0.0.1"),
    port=int(os.getenv("PORT", "8080")),
    # Keep reload opt-in. On macOS, the reload supervisor can occasionally
    # race its child process and report "Address already in use" even when no
    # other application owns the port.
    reload=os.getenv("NICEGUI_RELOAD", "false").lower() in {"1", "true", "yes", "on"},
    show=False,
    storage_secret=os.getenv("STORAGE_SECRET", "local-development-secret-change-me"),
)
