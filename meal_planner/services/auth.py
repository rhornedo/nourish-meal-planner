import hashlib
import hmac
import secrets

from sqlmodel import Session, select

from ..models import DietPlan, PatientAssignment, User


class AuthError(ValueError):
    pass


def hash_password(password: str) -> str:
    if len(password) < 8:
        raise AuthError("Password must be at least 8 characters.")
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 310_000)
    return f"pbkdf2_sha256$310000${salt.hex()}${digest.hex()}"


def verify_password(password: str, encoded: str) -> bool:
    try:
        algorithm, iterations, salt_hex, expected_hex = encoded.split("$", 3)
        if algorithm != "pbkdf2_sha256":
            return False
        actual = hashlib.pbkdf2_hmac(
            "sha256", password.encode(), bytes.fromhex(salt_hex), int(iterations)
        )
        return hmac.compare_digest(actual, bytes.fromhex(expected_hex))
    except (ValueError, TypeError):
        return False


def create_user(
    session: Session, email: str, full_name: str, password: str, role: str = "patient"
) -> User:
    email = email.strip().lower()
    full_name = full_name.strip()
    if role not in {"patient", "nutritionist", "admin"}:
        raise AuthError("Invalid account role.")
    if "@" not in email or not full_name:
        raise AuthError("Enter a valid email and full name.")
    if session.exec(select(User).where(User.email == email)).first():
        raise AuthError("An account already exists for this email.")
    user = User(
        email=email,
        full_name=full_name,
        password_hash=hash_password(password),
        role=role,
    )
    session.add(user)
    session.commit()
    session.refresh(user)
    return user


def authenticate(session: Session, email: str, password: str) -> User:
    user = session.exec(select(User).where(User.email == email.strip().lower())).first()
    if not user or not user.active or not verify_password(password, user.password_hash):
        raise AuthError("Incorrect email or password.")
    return user


def update_profile(
    session: Session,
    user_id: int,
    email: str,
    full_name: str,
    current_password: str,
    new_password: str = "",
) -> User:
    user = session.get(User, user_id)
    if not user or not verify_password(current_password, user.password_hash):
        raise AuthError("Enter your current password to save changes.")
    email = email.strip().lower()
    full_name = full_name.strip()
    if "@" not in email or not full_name:
        raise AuthError("Enter a valid email and full name.")
    duplicate = session.exec(select(User).where(User.email == email, User.id != user_id)).first()
    if duplicate:
        raise AuthError("Another account already uses this email.")
    if new_password:
        user.password_hash = hash_password(new_password)
    user.email = email
    user.full_name = full_name
    session.add(user)
    if user.role == "patient":
        for plan in session.exec(select(DietPlan).where(DietPlan.patient_id == user.id)).all():
            plan.patient_name = full_name
            session.add(plan)
    session.commit()
    session.refresh(user)
    return user


def assign_patient(session: Session, nutritionist_id: int, patient_id: int) -> PatientAssignment:
    nutritionist = session.get(User, nutritionist_id)
    patient = session.get(User, patient_id)
    if not nutritionist or nutritionist.role != "nutritionist":
        raise AuthError("Choose a valid nutritionist.")
    if not patient or patient.role != "patient":
        raise AuthError("Choose a valid patient.")
    existing = session.get(PatientAssignment, (nutritionist_id, patient_id))
    if existing:
        return existing
    assignment = PatientAssignment(nutritionist_id=nutritionist_id, patient_id=patient_id)
    session.add(assignment)
    session.commit()
    session.refresh(assignment)
    return assignment
