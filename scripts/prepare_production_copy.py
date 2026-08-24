"""Create a production-safe copy of a local Nourish SQLite database.

The source is never modified. Development-only accounts are deactivated in the
copy, and unchanged documented starter passwords are rotated. New temporary
passwords are written to a local owner-readable handoff file, never stdout.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from pathlib import Path
import secrets
import shutil

from sqlmodel import Session, create_engine, select

from meal_planner.models import User
from meal_planner.services.auth import hash_password, verify_password


DEVELOPMENT_ONLY_EMAILS = {
    "admin@nourish.local",
    "nutritionist@nourish.local",
    "patient@nourish.local",
}

STARTER_ACCOUNTS = {
    "ian@nourish.local": ("Ian Caldera", "ian12345"),
    "sophiakim@nourish.local": ("Sophia Kim", "sophia1234"),
    "brendamalacara@nourish.local": ("Brenda Malacara", "brenda1234"),
}


@dataclass(frozen=True)
class PreparationResult:
    credentials_rotated: int
    development_accounts_deactivated: int


def prepare_production_copy(
    source_path: Path,
    output_path: Path,
    credentials_path: Path,
    additional_deactivate: set[str] | None = None,
) -> PreparationResult:
    source_path = source_path.expanduser().resolve()
    output_path = output_path.expanduser().resolve()
    credentials_path = credentials_path.expanduser().resolve()
    if not source_path.is_file():
        raise RuntimeError(f"SQLite database not found: {source_path}")
    if output_path.exists():
        raise RuntimeError(f"Output already exists; choose a new path: {output_path}")
    if credentials_path.exists():
        raise RuntimeError(
            f"Credentials file already exists; move or delete it first: {credentials_path}"
        )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    credentials_path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source_path, output_path)

    engine = create_engine(
        f"sqlite:///{output_path}", connect_args={"check_same_thread": False}
    )
    deactivated_emails = DEVELOPMENT_ONLY_EMAILS | {
        email.strip().lower() for email in (additional_deactivate or set()) if email.strip()
    }
    rotated: list[tuple[str, str, str]] = []
    deactivated = 0
    try:
        with Session(engine) as session:
            users = list(session.exec(select(User)).all())
            for user in users:
                if user.email.lower() in deactivated_emails and user.active:
                    user.active = False
                    session.add(user)
                    deactivated += 1

            by_email = {user.email.lower(): user for user in users}
            for email, (name, starter_password) in STARTER_ACCOUNTS.items():
                user = by_email.get(email)
                if not user or not verify_password(starter_password, user.password_hash):
                    continue
                temporary_password = secrets.token_urlsafe(18)
                user.password_hash = hash_password(temporary_password)
                user.active = True
                session.add(user)
                rotated.append((name, email, temporary_password))
            session.commit()
    except Exception:
        output_path.unlink(missing_ok=True)
        raise
    finally:
        engine.dispose()

    lines = [
        "Nourish production access",
        "==========================",
        "",
        "These temporary passwords exist only for accounts that still used a public local starter password.",
        "Share each password privately and change it from Profile after the first sign-in.",
        "Ricardo's and the primary admin's existing private passwords were preserved.",
        "",
    ]
    if rotated:
        for name, email, password in rotated:
            lines.extend((name, f"Email: {email}", f"Temporary password: {password}", ""))
    else:
        lines.append("No starter passwords required rotation.")
    credentials_path.write_text("\n".join(lines), encoding="utf-8")
    credentials_path.chmod(0o600)
    output_path.chmod(0o600)
    return PreparationResult(len(rotated), deactivated)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Create a secured SQLite copy before migrating Nourish to Postgres."
    )
    parser.add_argument("--source", type=Path, default=Path("meal_planner.db"))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--credentials", type=Path, required=True)
    parser.add_argument(
        "--deactivate-email", action="append", default=[],
        help="Additional local/test account to deactivate in the production copy (repeatable)",
    )
    args = parser.parse_args()
    result = prepare_production_copy(
        args.source, args.output, args.credentials, set(args.deactivate_email)
    )
    print(
        "Production copy ready: "
        f"{result.credentials_rotated} starter password(s) rotated; "
        f"{result.development_accounts_deactivated} development account(s) deactivated."
    )
    print(f"Temporary access details were saved privately to: {args.credentials.resolve()}")


if __name__ == "__main__":
    main()
