from sqlalchemy import inspect, text
from sqlmodel import Session, SQLModel, create_engine

from .config import DATABASE_URL

connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}
engine = create_engine(
    DATABASE_URL,
    connect_args=connect_args,
    pool_pre_ping=not DATABASE_URL.startswith("sqlite"),
)


def create_db_and_tables() -> None:
    SQLModel.metadata.create_all(engine)
    _migrate_legacy_database()


def _migrate_legacy_database() -> None:
    """Preserve existing data while adding backwards-compatible columns.

    New installations get the complete schema from SQLModel. Existing V1
    SQLite databases need these two additive columns before ORM queries run.
    """
    inspector = inspect(engine)
    if "dietplan" not in inspector.get_table_names():
        return
    columns = {column["name"] for column in inspector.get_columns("dietplan")}
    with engine.begin() as connection:
        if "patient_id" not in columns:
            connection.execute(text("ALTER TABLE dietplan ADD COLUMN patient_id INTEGER"))
        if "nutritionist_id" not in columns:
            connection.execute(text("ALTER TABLE dietplan ADD COLUMN nutritionist_id INTEGER"))
        if "seed_version" not in columns:
            connection.execute(text("ALTER TABLE dietplan ADD COLUMN seed_version INTEGER NOT NULL DEFAULT 0"))
        if "is_template" not in columns:
            connection.execute(text("ALTER TABLE dietplan ADD COLUMN is_template BOOLEAN NOT NULL DEFAULT 0"))
    if "plannedmealitem" in inspector.get_table_names():
        item_columns = {column["name"] for column in inspector.get_columns("plannedmealitem")}
        with engine.begin() as connection:
            if "group_id" not in item_columns:
                connection.execute(text("ALTER TABLE plannedmealitem ADD COLUMN group_id INTEGER"))
            if "option_id" not in item_columns:
                connection.execute(text("ALTER TABLE plannedmealitem ADD COLUMN option_id INTEGER"))
            if "portion" not in item_columns:
                connection.execute(text("ALTER TABLE plannedmealitem ADD COLUMN portion FLOAT NOT NULL DEFAULT 1.0"))


def get_session() -> Session:
    return Session(engine)
