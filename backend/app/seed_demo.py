"""Create demo users for local development and the demo (FR-008; M1 decision 7).

Run from backend/ with the virtual environment active:

    python -m app.seed_demo

- 3 patients, 2 doctors, 2 physiotherapists. All names and details are invented
  (synthetic data only); phone numbers use the non-existent prefix +20 000.
- Every demo user gets the password from SEED_DEMO_PASSWORD in .env (never committed).
- Safe to run again: an existing demo user keeps its account and password, and its
  profile is brought back to the values below (name and the fields listed), so a
  reset or a changed seed keeps the demo in sync. Nothing else is touched.
- Refuses to run when ENVIRONMENT=production.
"""

import sys
import uuid
from dataclasses import dataclass, field
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_session_factory
from app.core.roles import Role
from app.core.security import hash_password
from app.modules.auth.models import User
from app.modules.profiles.models import PatientProfile, ProviderProfile, VerificationStatus

DEMO_EMAIL_DOMAIN = "eldercare.example"  # ".example" is reserved: these addresses never exist
DEMO_INSTITUTION_HOSPITAL = "مستشفى تجريبي - القاهرة"  # "Demo Hospital - Cairo"
DEMO_INSTITUTION_REHAB = "مركز تأهيل تجريبي - الجيزة"  # "Demo Rehabilitation Centre - Giza"
# Demo clinicians' syndicate numbers (90000001-90000004) are made up, like everything here.


@dataclass(frozen=True)
class DemoUser:
    username: str  # becomes <username>@eldercare.example
    role: Role
    full_name: str
    profile: dict = field(default_factory=dict)

    @property
    def email(self) -> str:
        return f"{self.username}@{DEMO_EMAIL_DOMAIN}"


DEMO_USERS = (
    DemoUser(
        "patient1",
        Role.PATIENT,
        "سعاد عبد الرحمن محمود",
        {
            "date_of_birth": date(1948, 3, 12),
            "gender": "female",
            "emergency_contact_name": "خالد عبد الرحمن",
            "emergency_contact_phone": "+20 000 000 0101",
            "emergency_contact_relationship": "ابن",  # son
        },
    ),
    DemoUser(
        "patient2",
        Role.PATIENT,
        "محمود إبراهيم السيد",
        {
            "date_of_birth": date(1952, 9, 25),
            "gender": "male",
            "emergency_contact_name": "منى محمود إبراهيم",
            "emergency_contact_phone": "+20 000 000 0102",
            "emergency_contact_relationship": "ابنة",  # daughter
        },
    ),
    DemoUser(
        "patient3",
        Role.PATIENT,
        # She uses the app in English, so her name is written in English too.
        "Fatma Hassan Ali",
        {"date_of_birth": date(1945, 12, 1), "gender": "female", "preferred_language": "en"},
    ),
    # M14 demo of the doctor's follow-up section (seed_follow_up, step 8 of seed_story).
    DemoUser(
        "patient4",
        Role.PATIENT,
        "عادل فتحي يوسف",
        {"date_of_birth": date(1950, 6, 18), "gender": "male"},
    ),
    DemoUser(
        "patient5",
        Role.PATIENT,
        "نادية سمير حافظ",
        {"date_of_birth": date(1949, 2, 7), "gender": "female"},
    ),
    DemoUser(
        "doctor1",
        Role.DOCTOR,
        "أحمد كمال نصار",
        {
            "specialty": "geriatrics",
            "demo_institution": DEMO_INSTITUTION_HOSPITAL,
            "syndicate_number": "90000001",
        },
    ),
    DemoUser(
        "doctor2",
        Role.DOCTOR,
        "منى سامي فؤاد",
        {
            "specialty": "cardiology",
            "demo_institution": DEMO_INSTITUTION_HOSPITAL,
            "syndicate_number": "90000002",
        },
    ),
    DemoUser(
        "physio1",
        Role.PHYSIOTHERAPIST,
        "كريم عادل منصور",
        {
            "specialty": "geriatric",
            "demo_institution": DEMO_INSTITUTION_REHAB,
            "syndicate_number": "90000003",
        },
    ),
    DemoUser(
        "physio2",
        Role.PHYSIOTHERAPIST,
        "نهى طارق رشدي",
        {
            "specialty": "orthopedic",
            "demo_institution": DEMO_INSTITUTION_REHAB,
            "syndicate_number": "90000004",
        },
    ),
)


def _sync_profile(db: Session, user: User, demo: DemoUser) -> bool:
    """Set the existing demo profile's name and seeded fields to the seed's values.
    Only fields the seed lists are written; returns True if any changed."""
    model = PatientProfile if demo.role == Role.PATIENT else ProviderProfile
    profile = db.get(model, user.id)
    if profile is None:
        return False
    changed = False
    fields = {"full_name": demo.full_name, **demo.profile}
    if model is ProviderProfile:
        # Demo clinicians are always approved, so the demo works (ADR-042).
        fields["verification_status"] = VerificationStatus.APPROVED
    for name, value in fields.items():
        if getattr(profile, name) != value:
            setattr(profile, name, value)
            changed = True
    return changed


def seed(db: Session, password: str) -> dict[str, str]:
    """Create the missing demo users and sync the profiles of existing ones. Returns
    {email: "created" | "updated" | "already exists"} ("updated" when a profile field
    differed from the seed)."""
    result: dict[str, str] = {}
    for demo in DEMO_USERS:
        existing = db.scalar(select(User).where(User.email == demo.email))
        if existing is not None:
            result[demo.email] = (
                "updated" if _sync_profile(db, existing, demo) else "already exists"
            )
            continue

        user = User(
            id=uuid.uuid4(),
            email=demo.email,
            password_hash=hash_password(password),
            role=demo.role,
        )
        db.add(user)
        db.flush()
        if demo.role == Role.PATIENT:
            db.add(PatientProfile(user_id=user.id, full_name=demo.full_name, **demo.profile))
        else:
            # Demo provider profiles are complete, so they can be used right away.
            db.add(
                ProviderProfile(
                    user_id=user.id,
                    full_name=demo.full_name,
                    profile_completed=True,
                    verification_status=VerificationStatus.APPROVED,
                    **demo.profile,
                )
            )
        result[demo.email] = "created"
    db.commit()
    return result


def _password_or_exit() -> str:
    settings = get_settings()
    if settings.environment == "production":
        sys.exit("Refusing to create demo users: ENVIRONMENT is production.")
    password = settings.seed_demo_password.get_secret_value() if settings.seed_demo_password else ""
    if not 8 <= len(password) <= 128:
        sys.exit("Set SEED_DEMO_PASSWORD in .env (8-128 characters) and run again.")
    return password


def main() -> None:
    password = _password_or_exit()
    with get_session_factory()() as db:
        result = seed(db, password)
    for email, status in result.items():
        print(f"{email:32} {status}")  # emails only; the password is never printed
    print("Password: the value of SEED_DEMO_PASSWORD in .env")


if __name__ == "__main__":
    main()
