"""API tests for profiles and the physiotherapist directory (FR-004–FR-007, FR-010)."""

from datetime import UTC, date, datetime, timedelta

import pytest

from app.core.errors import ApiError
from app.modules.auth.models import User
from app.modules.profiles import service as profile_service
from tests.conftest import auth_header

ME = "/api/v1/profiles/me"
PATIENT_PATCH = "/api/v1/profiles/me/patient"
PROVIDER_PATCH = "/api/v1/profiles/me/provider"
DIRECTORY = "/api/v1/physiotherapists"


# --- Reading the own profile ----------------------------------------------------------


def test_new_patient_profile_has_defaults(client, create_user):
    session = create_user(role="patient", full_name="Patient One")

    body = client.get(ME, headers=auth_header(session.access_token)).json()

    assert body["role"] == "patient"
    assert body["full_name"] == "Patient One"
    assert body["preferred_language"] == "ar"
    assert body["timezone"] == "Africa/Cairo"
    assert body["date_of_birth"] is None
    assert body["gender"] is None
    assert body["emergency_contact"] is None


@pytest.mark.parametrize("role", ["doctor", "physiotherapist"])
def test_new_provider_profile_is_demo_and_incomplete(client, create_user, role):
    session = create_user(role=role)

    body = client.get(ME, headers=auth_header(session.access_token)).json()

    assert body["role"] == role
    assert body["is_demo_account"] is True  # FR-007
    assert body["profile_completed"] is False  # FR-006
    assert body["specialty"] is None


# --- Patient profile updates ----------------------------------------------------------


def test_patient_can_update_all_profile_fields(client, create_user):
    session = create_user()
    update = {
        "full_name": "Updated Name",
        "date_of_birth": "1950-04-02",
        "gender": "female",
        "preferred_language": "en",
        "timezone": "Europe/London",
        "emergency_contact": {"name": "Contact Person", "phone": "+20 100 000 0001"},
    }

    response = client.patch(PATIENT_PATCH, json=update, headers=auth_header(session.access_token))

    assert response.status_code == 200
    body = response.json()
    for field in ("full_name", "date_of_birth", "gender", "preferred_language", "timezone"):
        assert body[field] == update[field]
    assert body["emergency_contact"] == {
        "name": "Contact Person",
        "phone": "+20 100 000 0001",
        "relationship": None,
    }
    assert client.get(ME, headers=auth_header(session.access_token)).json() == body


def test_patch_changes_only_the_fields_sent(client, create_user):
    session = create_user(full_name="Keep This Name")
    headers = auth_header(session.access_token)
    client.patch(PATIENT_PATCH, json={"gender": "male"}, headers=headers)

    body = client.patch(PATIENT_PATCH, json={"preferred_language": "en"}, headers=headers).json()

    assert body["full_name"] == "Keep This Name"
    assert body["gender"] == "male"
    assert body["preferred_language"] == "en"


def test_null_clears_optional_fields(client, create_user):
    session = create_user()
    headers = auth_header(session.access_token)
    client.patch(
        PATIENT_PATCH,
        json={
            "gender": "female",
            "emergency_contact": {
                "name": "A Contact",
                "phone": "0100 000 0002",
                "relationship": "son",
            },
        },
        headers=headers,
    )

    body = client.patch(
        PATIENT_PATCH, json={"gender": None, "emergency_contact": None}, headers=headers
    ).json()

    assert body["gender"] is None
    assert body["emergency_contact"] is None


@pytest.mark.parametrize(
    "update",
    [
        pytest.param({"full_name": None}, id="null-full-name"),
        pytest.param({"timezone": None}, id="null-timezone"),
        pytest.param({"preferred_language": None}, id="null-language"),
        pytest.param({"timezone": "Mars/Olympus"}, id="unknown-timezone"),
        pytest.param({"preferred_language": "fr"}, id="unsupported-language"),
        pytest.param({"gender": "other"}, id="gender-not-in-list"),
        pytest.param({"date_of_birth": "1899-12-31"}, id="birth-before-1900"),
        pytest.param({"emergency_contact": {"name": "No Phone"}}, id="contact-without-phone"),
        pytest.param(
            {"emergency_contact": {"name": "Bad Phone", "phone": "call me"}}, id="contact-bad-phone"
        ),
        pytest.param({"role": "doctor"}, id="role-change"),
        pytest.param({"email": "new@example.test"}, id="email-not-editable"),
        pytest.param({"specialty": "cardiology"}, id="provider-field"),
    ],
)
def test_invalid_patient_updates_are_rejected(client, create_user, update):
    session = create_user()

    response = client.patch(PATIENT_PATCH, json=update, headers=auth_header(session.access_token))

    assert response.status_code == 422


def test_birth_date_in_the_future_is_rejected(client, create_user):
    # "Tomorrow" is computed here, when the test runs. In a pytest.param it was computed
    # when the tests were collected, and a run that crossed midnight then sent today.
    session = create_user()
    tomorrow = (date.today() + timedelta(days=1)).isoformat()

    response = client.patch(
        PATIENT_PATCH, json={"date_of_birth": tomorrow}, headers=auth_header(session.access_token)
    )

    assert response.status_code == 422


def test_role_cannot_be_changed(client, create_user, db_session):
    """FR-004: no endpoint accepts a role change; the stored role stays the same."""
    session = create_user(role="patient")
    headers = auth_header(session.access_token)

    responses = [
        client.patch(PATIENT_PATCH, json={"role": "doctor"}, headers=headers),
        client.patch(PROVIDER_PATCH, json={"role": "doctor"}, headers=headers),
    ]

    assert [r.status_code for r in responses] == [422, 403]
    assert db_session.get(User, session.user.id).role == "patient"
    assert client.get(ME, headers=headers).json()["role"] == "patient"


# --- Provider profile updates and completion (FR-006) ---------------------------------


@pytest.mark.parametrize(
    ("role", "specialty"), [("doctor", "geriatrics"), ("physiotherapist", "sports")]
)
def test_provider_profile_becomes_complete(client, create_user, role, specialty):
    session = create_user(role=role)
    headers = auth_header(session.access_token)

    partial = client.patch(PROVIDER_PATCH, json={"specialty": specialty}, headers=headers).json()
    full = client.patch(
        PROVIDER_PATCH, json={"demo_institution": "Demo Hospital"}, headers=headers
    ).json()

    assert partial["profile_completed"] is False
    assert full["profile_completed"] is True
    assert full["specialty"] == specialty


def test_clearing_a_required_provider_field_makes_profile_incomplete(client, create_user):
    session = create_user(role="doctor")
    headers = auth_header(session.access_token)
    client.patch(
        PROVIDER_PATCH,
        json={"specialty": "cardiology", "demo_institution": "Demo Hospital"},
        headers=headers,
    )

    body = client.patch(PROVIDER_PATCH, json={"demo_institution": None}, headers=headers).json()

    assert body["profile_completed"] is False


@pytest.mark.parametrize(
    ("role", "specialty"),
    [
        ("doctor", "sports"),  # a physiotherapist code
        ("physiotherapist", "cardiology"),  # a doctor code
        ("doctor", "astrology"),
    ],
)
def test_specialty_must_match_the_role(client, create_user, role, specialty):
    session = create_user(role=role)

    response = client.patch(
        PROVIDER_PATCH, json={"specialty": specialty}, headers=auth_header(session.access_token)
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_specialty"


@pytest.mark.parametrize(
    "update",
    [
        {"full_name": None},
        {"demo_institution": "X"},
        {"is_demo_account": False},
        {"role": "patient"},
    ],
)
def test_invalid_provider_updates_are_rejected(client, create_user, update):
    session = create_user(role="doctor")

    response = client.patch(PROVIDER_PATCH, json=update, headers=auth_header(session.access_token))

    assert response.status_code == 422


def test_profile_completion_gate(client, create_user, db_session):
    session = create_user(role="doctor")
    user = db_session.get(User, session.user.id)

    with pytest.raises(ApiError) as error:
        profile_service.ensure_provider_profile_completed(db_session, user)
    assert error.value.code == "profile_incomplete"

    client.patch(
        PROVIDER_PATCH,
        json={"specialty": "neurology", "demo_institution": "Demo Hospital"},
        headers=auth_header(session.access_token),
    )
    profile_service.ensure_provider_profile_completed(db_session, user)  # no error now


# --- Physiotherapist directory (FR-010) -----------------------------------------------


# All test physiotherapists share this name prefix, and every query below searches for it,
# so the results do not depend on other data in the database (for example seeded demo users).
TAG = "Zqtest"


@pytest.fixture
def directory(client, create_user, db_session):
    """Two complete physiotherapists, one incomplete, one deactivated; and a doctor."""

    def physio(name, specialty=None, institution=None):
        session = create_user(role="physiotherapist", full_name=f"{TAG} {name}")
        update = {
            k: v for k, v in (("specialty", specialty), ("demo_institution", institution)) if v
        }
        if update:
            client.patch(PROVIDER_PATCH, json=update, headers=auth_header(session.access_token))
        return session

    physio("Nour Adel", "geriatric", "Demo Clinic A")
    physio("Karim 100% Fit", "sports", "Demo Clinic B")
    physio("Incomplete Person", "sports")  # no institution: not listed
    gone = physio("Deactivated Person", "geriatric", "Demo Clinic C")
    user = db_session.get(User, gone.user.id)
    user.account_state = "deactivated"
    user.deactivated_at = datetime.now(UTC)
    db_session.commit()

    return auth_header(create_user(role="doctor").access_token)


def _search(client, headers, **params) -> dict:
    params.setdefault("q", TAG)
    return client.get(DIRECTORY, params=params, headers=headers).json()


def _names(body: dict) -> list[str]:
    return [item["full_name"].removeprefix(f"{TAG} ") for item in body["items"]]


def test_directory_lists_only_active_complete_physiotherapists(client, directory):
    body = _search(client, directory)

    assert body["total"] == 2
    assert _names(body) == ["Karim 100% Fit", "Nour Adel"]
    assert set(body["items"][0]) == {
        "user_id",
        "full_name",
        "specialty",
        "demo_institution",
        "is_demo_account",
    }  # no email: minimum necessary (NFR-009)


def test_directory_search_and_filter(client, directory):
    by_name = _search(client, directory, q=f"{TAG} nour")  # case-insensitive
    by_specialty = _search(client, directory, specialty="sports")
    percent_is_literal = _search(client, directory, q=f"{TAG} Karim 100%")
    percent_not_wildcard = _search(client, directory, q=f"{TAG} %")

    assert _names(by_name) == ["Nour Adel"]
    assert _names(by_specialty) == ["Karim 100% Fit"]
    assert _names(percent_is_literal) == ["Karim 100% Fit"]
    assert percent_not_wildcard["total"] == 0  # "%" is not "match anything"


def test_directory_pagination(client, directory):
    page = _search(client, directory, limit=1, offset=1)

    assert page["total"] == 2
    assert _names(page) == ["Nour Adel"]


@pytest.mark.parametrize(
    "params", [{"specialty": "cardiology"}, {"limit": 0}, {"limit": 51}, {"offset": -1}]
)
def test_directory_rejects_invalid_query(client, directory, params):
    assert client.get(DIRECTORY, params=params, headers=directory).status_code == 422
