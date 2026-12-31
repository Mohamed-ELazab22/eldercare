"""Health-data consent and patient details at sign-up (M16, ADR-041)."""

import pytest
from sqlalchemy import update

from app.modules.auth.models import CONSENT_VERSION, User
from app.modules.profiles.models import PatientProfile
from tests.conftest import PASSWORD, audit_events, auth_header

REGISTER = "/api/v1/auth/register"
LOGIN = "/api/v1/auth/login"
CONSENT = "/api/v1/auth/consent"


def _body(**overrides) -> dict:
    body = {
        "email": "consent.user@example.test",
        "password": "a-good-password",
        "full_name": "Consent User",
        "role": "patient",
        "health_data_consent": True,
        "consent_version": CONSENT_VERSION,
    }
    body.update(overrides)
    return body


def _forget_consent(db_session, user_id) -> None:
    """Make the account look like one made before M16."""
    db_session.execute(
        update(User)
        .where(User.id == user_id)
        .values(health_data_consent_at=None, health_data_consent_version=None)
    )
    db_session.flush()
    db_session.expire_all()


@pytest.mark.parametrize("value", [False, None, "yes", 1])
def test_sign_up_without_the_ticked_box_is_refused(client, value):
    response = client.post(REGISTER, json=_body(health_data_consent=value))

    assert response.status_code == 422


def test_sign_up_without_the_consent_field_is_refused(client):
    body = _body()
    del body["health_data_consent"]

    assert client.post(REGISTER, json=body).status_code == 422


@pytest.mark.parametrize("version", ["2020-01-01", "", None])
def test_sign_up_with_another_consent_text_is_refused(client, version):
    response = client.post(REGISTER, json=_body(consent_version=version))

    assert response.status_code == 422


def test_sign_up_stores_and_audits_the_consent(client, db_session):
    response = client.post(REGISTER, json=_body())

    assert response.status_code == 201
    user_id = response.json()["user"]["id"]
    assert response.json()["user"]["consent_needed"] is False
    user = db_session.get(User, user_id)
    assert user.health_data_consent_at is not None
    assert user.health_data_consent_version == CONSENT_VERSION
    events = audit_events(db_session, resource_id=user.id, action="account.health_data_consent")
    assert len(events) == 1
    assert events[0].details == {"consent_version": CONSENT_VERSION}


def test_patient_sign_up_stores_gender_and_birth_date(client, db_session):
    response = client.post(REGISTER, json=_body(gender="female", date_of_birth="1950-04-02"))

    assert response.status_code == 201
    profile = db_session.get(PatientProfile, response.json()["user"]["id"])
    assert profile.gender == "female"
    assert profile.date_of_birth.isoformat() == "1950-04-02"


def test_patient_sign_up_without_gender_is_allowed(client, db_session):
    response = client.post(REGISTER, json=_body())

    assert response.status_code == 201
    profile = db_session.get(PatientProfile, response.json()["user"]["id"])
    assert profile.gender is None
    assert profile.date_of_birth is None


@pytest.mark.parametrize("gender", ["other", "Male", ""])
def test_sign_up_rejects_unknown_gender(client, gender):
    assert client.post(REGISTER, json=_body(gender=gender)).status_code == 422


@pytest.mark.parametrize("date_of_birth", ["2999-01-01", "1800-01-01", "not-a-date"])
def test_sign_up_rejects_impossible_birth_dates(client, date_of_birth):
    assert client.post(REGISTER, json=_body(date_of_birth=date_of_birth)).status_code == 422


@pytest.mark.parametrize("role", ["doctor", "physiotherapist"])
@pytest.mark.parametrize("field", [{"gender": "male"}, {"date_of_birth": "1970-01-01"}])
def test_professional_sign_up_refuses_patient_details(client, role, field):
    response = client.post(REGISTER, json=_body(role=role, syndicate_number="12345", **field))

    assert response.status_code == 422


def test_older_account_is_asked_once_at_sign_in(client, create_user, db_session):
    session = create_user(email="older@example.test")
    _forget_consent(db_session, session.user.id)

    login = client.post(LOGIN, json={"email": "older@example.test", "password": PASSWORD})
    assert login.json()["user"]["consent_needed"] is True

    agreed = client.post(
        CONSENT,
        json={"health_data_consent": True, "consent_version": CONSENT_VERSION},
        headers=auth_header(login.json()["access_token"]),
    )

    assert agreed.status_code == 200
    assert agreed.json()["consent_needed"] is False
    user = db_session.get(User, session.user.id)
    assert user.health_data_consent_version == CONSENT_VERSION
    events = audit_events(db_session, resource_id=user.id, action="account.health_data_consent")
    # One from sign-up (before the reset above), one from agreeing at sign-in.
    assert len(events) == 2
    again = client.post(LOGIN, json={"email": "older@example.test", "password": PASSWORD})
    assert again.json()["user"]["consent_needed"] is False


def test_agreeing_again_changes_nothing(client, create_user, db_session):
    session = create_user()
    before = db_session.get(User, session.user.id).health_data_consent_at

    response = client.post(
        CONSENT,
        json={"health_data_consent": True, "consent_version": CONSENT_VERSION},
        headers=auth_header(session.access_token),
    )

    assert response.status_code == 200
    db_session.expire_all()
    assert db_session.get(User, session.user.id).health_data_consent_at == before
    events = audit_events(
        db_session, resource_id=session.user.id, action="account.health_data_consent"
    )
    assert len(events) == 1


@pytest.mark.parametrize(
    "body",
    [
        {"health_data_consent": False, "consent_version": CONSENT_VERSION},
        {"health_data_consent": True, "consent_version": "2020-01-01"},
        {"health_data_consent": True},
        {},
    ],
)
def test_consent_endpoint_needs_the_ticked_box_and_current_text(
    client, create_user, db_session, body
):
    session = create_user()
    _forget_consent(db_session, session.user.id)

    response = client.post(CONSENT, json=body, headers=auth_header(session.access_token))

    assert response.status_code == 422
    assert db_session.get(User, session.user.id).health_data_consent_at is None
