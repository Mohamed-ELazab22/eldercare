"""Demo seed script (FR-008; M1 decision 7)."""

import pytest
from pydantic import SecretStr
from sqlalchemy import delete, select

from app import seed_demo
from app.modules.auth.models import RefreshToken, User
from app.modules.care.models import CareRelationship, ConnectionInvitation, ConsentRecord
from app.modules.profiles.models import PatientProfile, ProviderProfile
from app.modules.profiles.schemas import PatientProfileUpdate, ProviderProfileUpdate
from app.modules.profiles.specialties import SPECIALTIES_BY_ROLE
from tests.conftest import auth_header

DEMO_PASSWORD = "demo-password-for-tests"
DEMO_EMAILS = User.email.like(f"%@{seed_demo.DEMO_EMAIL_DOMAIN}")


@pytest.fixture
def empty_demo(db_session):
    """Remove demo users that may already be seeded in the local database. This happens
    inside the test transaction, so it is rolled back: the real demo users stay.
    After a live demo the local database also holds invitations and relationships of
    these users (M2); they are removed first because they reference the users."""
    demo_ids = select(User.id).where(DEMO_EMAILS)
    demo_relationships = select(CareRelationship.id).where(
        CareRelationship.patient_id.in_(demo_ids) | CareRelationship.doctor_id.in_(demo_ids)
    )
    db_session.execute(
        delete(ConsentRecord).where(ConsentRecord.relationship_id.in_(demo_relationships))
    )
    db_session.execute(delete(CareRelationship).where(CareRelationship.id.in_(demo_relationships)))
    db_session.execute(
        delete(ConnectionInvitation).where(
            ConnectionInvitation.initiator_id.in_(demo_ids)
            | ConnectionInvitation.accepted_by_id.in_(demo_ids)
        )
    )
    for model in (RefreshToken, PatientProfile, ProviderProfile):
        db_session.execute(delete(model).where(model.user_id.in_(demo_ids)))
    db_session.execute(delete(User).where(DEMO_EMAILS))
    return db_session


def _demo_users(db):
    return db.scalars(select(User).where(DEMO_EMAILS)).all()


def test_seed_creates_three_patients_two_doctors_two_physiotherapists(empty_demo):
    result = seed_demo.seed(empty_demo, DEMO_PASSWORD)

    assert list(result.values()) == ["created"] * 7
    roles = sorted(u.role for u in _demo_users(empty_demo))
    assert roles == ["doctor"] * 2 + ["patient"] * 3 + ["physiotherapist"] * 2
    for user in _demo_users(empty_demo):
        if user.role == "patient":
            assert empty_demo.get(PatientProfile, user.id).full_name
        else:
            profile = empty_demo.get(ProviderProfile, user.id)
            assert profile.profile_completed is True
            assert profile.is_demo_account is True


def test_seed_is_safe_to_run_again(empty_demo):
    seed_demo.seed(empty_demo, DEMO_PASSWORD)

    second = seed_demo.seed(empty_demo, DEMO_PASSWORD)

    assert list(second.values()) == ["already exists"] * 7
    assert len(_demo_users(empty_demo)) == 7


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
            ProviderProfileUpdate(full_name=demo.full_name, **demo.profile)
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
