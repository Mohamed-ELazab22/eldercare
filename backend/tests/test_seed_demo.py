"""Demo seed script (FR-008; M1 decision 7)."""

import pytest
from pydantic import SecretStr
from sqlalchemy import select

from app import seed_demo
from app.modules.auth.models import User
from app.modules.auth.schemas import _normalize_syndicate_number
from app.modules.profiles.models import PatientProfile, ProviderProfile
from app.modules.profiles.schemas import PatientProfileUpdate, ProviderProfileUpdate
from app.modules.profiles.specialties import SPECIALTIES_BY_ROLE
from tests.conftest import DEMO_EMAILS, auth_header

DEMO_PASSWORD = "demo-password-for-tests"


def _demo_users(db):
    return db.scalars(select(User).where(DEMO_EMAILS)).all()


def test_seed_creates_five_patients_two_doctors_two_physiotherapists(empty_demo):
    result = seed_demo.seed(empty_demo, DEMO_PASSWORD)

    assert list(result.values()) == ["created"] * 9
    roles = sorted(u.role for u in _demo_users(empty_demo))
    assert roles == ["doctor"] * 2 + ["patient"] * 5 + ["physiotherapist"] * 2
    for user in _demo_users(empty_demo):
        if user.role == "patient":
            assert empty_demo.get(PatientProfile, user.id).full_name
        else:
            profile = empty_demo.get(ProviderProfile, user.id)
            assert profile.profile_completed is True
            assert profile.is_demo_account is True
            assert profile.verification_status == "approved"  # ADR-042: the demo works
            assert profile.syndicate_number.startswith("9000000")  # made up


def test_seed_is_safe_to_run_again(empty_demo):
    seed_demo.seed(empty_demo, DEMO_PASSWORD)

    second = seed_demo.seed(empty_demo, DEMO_PASSWORD)

    assert list(second.values()) == ["already exists"] * 9
    assert len(_demo_users(empty_demo)) == 9


def test_seed_brings_existing_demo_profiles_back_in_sync(empty_demo):
    seed_demo.seed(empty_demo, DEMO_PASSWORD)
    patient3 = empty_demo.scalar(
        select(User).where(User.email == f"patient3@{seed_demo.DEMO_EMAIL_DOMAIN}")
    )
    doctor1 = empty_demo.scalar(
        select(User).where(User.email == f"doctor1@{seed_demo.DEMO_EMAIL_DOMAIN}")
    )
    password_hash = patient3.password_hash
    # As if seeded by an older version, or changed in the app.
    empty_demo.get(PatientProfile, patient3.id).full_name = "فاطمة حسن علي"
    empty_demo.get(ProviderProfile, doctor1.id).specialty = "cardiology"
    empty_demo.commit()

    result = seed_demo.seed(empty_demo, DEMO_PASSWORD)

    assert result[patient3.email] == "updated"
    assert result[doctor1.email] == "updated"
    assert list(result.values()).count("already exists") == 7
    assert empty_demo.get(PatientProfile, patient3.id).full_name == "Fatma Hassan Ali"
    assert empty_demo.get(PatientProfile, patient3.id).preferred_language == "en"
    assert empty_demo.get(ProviderProfile, doctor1.id).specialty == "geriatrics"
    assert patient3.password_hash == password_hash  # the account itself is untouched


def test_seed_approves_a_demo_clinician_that_is_pending(empty_demo):
    """ADR-042: a reset keeps the demo clinicians approved, whatever happened before."""
    seed_demo.seed(empty_demo, DEMO_PASSWORD)
    physio1 = empty_demo.scalar(
        select(User).where(User.email == f"physio1@{seed_demo.DEMO_EMAIL_DOMAIN}")
    )
    empty_demo.get(ProviderProfile, physio1.id).verification_status = "pending"
    empty_demo.commit()

    result = seed_demo.seed(empty_demo, DEMO_PASSWORD)

    assert result[physio1.email] == "updated"
    assert empty_demo.get(ProviderProfile, physio1.id).verification_status == "approved"


def test_seeded_users_can_log_in_and_doctors_find_physiotherapists(client, empty_demo):
    seed_demo.seed(empty_demo, DEMO_PASSWORD)

    login = client.post(
        "/api/v1/auth/login",
        json={"email": f"doctor1@{seed_demo.DEMO_EMAIL_DOMAIN}", "password": DEMO_PASSWORD},
    )
    directory = client.get(
        "/api/v1/physiotherapists",
        params={"q": "نهى طارق"},
        headers=auth_header(login.json()["access_token"]),
    )

    assert login.status_code == 200
    assert [item["full_name"] for item in directory.json()["items"]] == ["نهى طارق رشدي"]


def test_seed_data_passes_api_validation():
    """Seed values must follow the same rules the API applies to user input."""
    for demo in seed_demo.DEMO_USERS:
        if demo.role == "patient":
            fields = dict(demo.profile)
            contact = {
                key.removeprefix("emergency_contact_"): fields.pop(key)
                for key in list(fields)
                if key.startswith("emergency_contact_")
            }
            PatientProfileUpdate(
                full_name=demo.full_name, emergency_contact=contact or None, **fields
            )
        else:
            fields = dict(demo.profile)
            # Given at sign-up, not editable on the profile: checked with the sign-up rule.
            number = fields.pop("syndicate_number")
            assert _normalize_syndicate_number(number) == number
            ProviderProfileUpdate(full_name=demo.full_name, **fields)
            assert demo.profile["specialty"] in SPECIALTIES_BY_ROLE[demo.role]


@pytest.mark.parametrize(
    ("environment", "password", "message"),
    [
        ("production", "long-enough-password", "production"),
        ("development", None, "SEED_DEMO_PASSWORD"),
        ("development", "short", "SEED_DEMO_PASSWORD"),
    ],
)
def test_seed_refuses_unsafe_settings(monkeypatch, environment, password, message):
    class FakeSettings:
        pass

    settings = FakeSettings()
    settings.environment = environment
    settings.seed_demo_password = SecretStr(password) if password else None
    monkeypatch.setattr(seed_demo, "get_settings", lambda: settings)

    with pytest.raises(SystemExit) as exit_info:
        seed_demo._password_or_exit()
    assert message in str(exit_info.value)
