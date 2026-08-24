import stat

from sqlmodel import Session, SQLModel, create_engine, select

from meal_planner.models import User
from meal_planner.services.auth import hash_password, verify_password
from scripts.prepare_production_copy import prepare_production_copy


def test_production_copy_rotates_starters_without_touching_source(tmp_path):
    source_path = tmp_path / "local.db"
    output_path = tmp_path / "production.db"
    credentials_path = tmp_path / "access.txt"
    source = create_engine(f"sqlite:///{source_path}")
    SQLModel.metadata.create_all(source)
    with Session(source) as session:
        session.add(User(
            email="admin@nourish.local", full_name="Demo Admin",
            password_hash=hash_password("admin1234"), role="admin",
        ))
        session.add(User(
            email="ian@nourish.local", full_name="Ian Caldera",
            password_hash=hash_password("ian12345"), role="nutritionist",
        ))
        session.add(User(
            email="richiehornedo@gmail.com", full_name="Ricardo Hornedo",
            password_hash=hash_password("private-password"), role="patient",
        ))
        session.add(User(
            email="old-test@example.com", full_name="Old Test",
            password_hash=hash_password("private-password"), role="patient",
        ))
        session.commit()
    source.dispose()

    result = prepare_production_copy(
        source_path, output_path, credentials_path, {"old-test@example.com"}
    )
    assert result.credentials_rotated == 1
    assert result.development_accounts_deactivated == 2

    source = create_engine(f"sqlite:///{source_path}")
    with Session(source) as session:
        demo = session.exec(select(User).where(User.email == "admin@nourish.local")).one()
        ian = session.exec(select(User).where(User.email == "ian@nourish.local")).one()
        assert demo.active is True
        assert verify_password("ian12345", ian.password_hash)
    source.dispose()

    production = create_engine(f"sqlite:///{output_path}")
    with Session(production) as session:
        demo = session.exec(select(User).where(User.email == "admin@nourish.local")).one()
        ian = session.exec(select(User).where(User.email == "ian@nourish.local")).one()
        ricardo = session.exec(
            select(User).where(User.email == "richiehornedo@gmail.com")
        ).one()
        old_test = session.exec(
            select(User).where(User.email == "old-test@example.com")
        ).one()
        assert demo.active is False
        assert old_test.active is False
        assert not verify_password("ian12345", ian.password_hash)
        assert verify_password("private-password", ricardo.password_hash)
    production.dispose()

    handoff = credentials_path.read_text(encoding="utf-8")
    assert "Ian Caldera" in handoff
    assert "ian12345" not in handoff
    assert stat.S_IMODE(credentials_path.stat().st_mode) == 0o600
