"""Clinician approval before patient access (ADR-042, FR-007a).

Sign-up with both values of AUTO_APPROVE_CLINICIANS, the directory and referral targets,
and the approve command. The pending state on every endpoint is checked in the
permission matrices: test_permissions.py, test_rehab_permissions.py and
test_instructions.py.
"""

import uuid
from contextlib import nullcontext

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app import approve_clinician
from app.core.config import Settings, get_settings
from app.core.scopes import ALL_SCOPES
from app.modules.auth.models import CONSENT_VERSION, AccountState, User
from app.modules.profiles.models import ProviderProfile
from tests.conftest import audit_events, auth_header

REGISTER = "/api/v1/auth/register"
DASHBOARD = "/api/v1/dashboard/doctor"


def _body(role: str, email: str, **overrides) -> dict:
    body = {
        "email": email,
        "password": "a-good-password",
        "full_name": "New Clinician",
        "role": role,
        "health_data_consent": True,
        "consent_version": CONSENT_VERSION,
    }
    if role != "patient":
        body["syndicate_number"] = "12345"
    body.update(overrides)
    return body


def _sign_up(client, role: str, email: str) -> dict:
    response = client.post(REGISTER, json=_body(role, email))
    assert response.status_code == 201, response.text
    return response.json()


def _complete(db_session, user_id, role: str) -> None:
    """Fill in name, specialty and institution (FR-006), so only approval is missing."""
    profile = db_session.get(ProviderProfile, user_id)
    profile.specialty = "cardiology" if role == "doctor" else "geriatric"
    profile.demo_institution = "Demo Hospital"
    profile.profile_completed = True
    db_session.flush()


# --- sign-up and the setting ---------------------------------------------------------------


@pytest.mark.parametrize("role", ["doctor", "physiotherapist"])
def test_clinician_sign_up_is_pending_when_the_setting_is_off(
    client, db_session, monkeypatch, role
):
    monkeypatch.setattr(get_settings(), "auto_approve_clinicians", False)

    auth = _sign_up(client, role, f"new.{role}@example.test")

    me = client.get("/api/v1/profiles/me", headers=auth_header(auth["access_token"]))
    assert me.json()["verification_status"] == "pending"
    assert (
        audit_events(
            db_session, resource_id=uuid.UUID(auth["user"]["id"]), action="clinician.approved"
        )
        == []
    )


@pytest.mark.parametrize("role", ["doctor", "physiotherapist"])
def test_clinician_sign_up_is_approved_when_the_setting_is_on(
    client, db_session, monkeypatch, role
):
    monkeypatch.setattr(get_settings(), "auto_approve_clinicians", True)

    auth = _sign_up(client, role, f"auto.{role}@example.test")

    me = client.get("/api/v1/profiles/me", headers=auth_header(auth["access_token"]))
    assert me.json()["verification_status"] == "approved"
    [row] = audit_events(
        db_session, resource_id=uuid.UUID(auth["user"]["id"]), action="clinician.approved"
    )
    assert row.actor_id is None
    assert str(row.resource_id) == auth["user"]["id"]
    assert row.details == {"via": "auto_approve_setting"}


@pytest.mark.parametrize("value", [True, False])
def test_patient_sign_up_ignores_the_setting(client, db_session, monkeypatch, value):
    monkeypatch.setattr(get_settings(), "auto_approve_clinicians", value)

    auth = _sign_up(client, "patient", "patient.signup@example.test")

    me = client.get("/api/v1/profiles/me", headers=auth_header(auth["access_token"]))
    assert "verification_status" not in me.json()
    assert (
        audit_events(
            db_session, resource_id=uuid.UUID(auth["user"]["id"]), action="clinician.approved"
        )
        == []
    )


def test_setting_is_off_unless_the_environment_turns_it_on(monkeypatch):
    assert Settings.model_fields["auto_approve_clinicians"].default is False
    monkeypatch.setenv("AUTO_APPROVE_CLINICIANS", "true")
    assert Settings().auto_approve_clinicians is True
    monkeypatch.setenv("AUTO_APPROVE_CLINICIANS", "false")
    assert Settings().auto_approve_clinicians is False


# --- directory and referral target ---------------------------------------------------------


def test_pending_physiotherapist_is_not_in_the_directory(client, create_user, create_doctor):
    doctor = create_doctor()
    approved = create_user(role="physiotherapist", full_name="PT Approved")
    pending = create_user(role="physiotherapist", full_name="PT Pending", approved=False)
    for session in (approved, pending):
        client.patch(
            "/api/v1/profiles/me/provider",
            json={"specialty": "geriatric", "demo_institution": "Demo Rehab Center"},
            headers=auth_header(session.access_token),
        )

    listed = client.get("/api/v1/physiotherapists", headers=auth_header(doctor.access_token))

    names = [item["full_name"] for item in listed.json()["items"]]
    assert "PT Approved" in names
    assert "PT Pending" not in names


def test_pending_physiotherapist_cannot_receive_a_referral(
    client, create_user, create_doctor, make_relationship, db_session
):
    patient = create_user(role="patient")
    doctor = create_doctor()
    make_relationship(patient.user.id, doctor.user.id, ALL_SCOPES)
    pending = create_user(role="physiotherapist", approved=False)
    _complete(db_session, pending.user.id, "physiotherapist")

    response = client.post(
        f"/api/v1/patients/{patient.user.id}/referrals",
        json={"physiotherapist_id": str(pending.user.id), "reason": "Balance"},
        headers=auth_header(doctor.access_token),
    )

    assert response.status_code == 422, response.text
    assert response.json()["error"]["code"] == "physiotherapist_not_available"


# --- the approve command -------------------------------------------------------------------


def test_approval_lets_the_same_account_work_and_is_audited(client, create_user, db_session):
    doctor = create_user(role="doctor", email="waiting.doctor@example.test", approved=False)
    headers = auth_header(doctor.access_token)
    refused = client.get(DASHBOARD, headers=headers)
    assert refused.status_code == 403
    assert refused.json()["error"]["code"] == "clinician_pending"

    assert approve_clinician.approve(db_session, "Waiting.Doctor@example.test ") == "approved"

    assert client.get(DASHBOARD, headers=headers).status_code == 200  # same token
    [row] = audit_events(db_session, resource_id=doctor.user.id, action="clinician.approved")
    assert row.actor_id is None
    assert row.resource_id == doctor.user.id
    assert row.details == {"via": "approve_clinician_command"}


def test_approving_twice_changes_nothing(create_user, db_session):
    pt = create_user(role="physiotherapist", email="pt.twice@example.test", approved=False)

    assert approve_clinician.approve(db_session, "pt.twice@example.test") == "approved"
    assert approve_clinician.approve(db_session, "pt.twice@example.test") == "already approved"

    assert len(audit_events(db_session, resource_id=pt.user.id, action="clinician.approved")) == 1


def test_approve_refuses_unknown_patient_and_deactivated_accounts(create_user, db_session):
    create_user(role="patient", email="a.patient@example.test")
    gone = create_user(role="doctor", email="gone.doctor@example.test", approved=False)
    gone_user = db_session.get(User, gone.user.id)
    gone_user.account_state = AccountState.DEACTIVATED
    gone_user.deactivated_at = func.now()
    db_session.flush()

    for email, message in [
        ("nobody@example.test", "No account"),
        ("a.patient@example.test", "patient account"),
        ("gone.doctor@example.test", "deactivated"),
    ]:
        with pytest.raises(approve_clinician.ApprovalError, match=message):
            approve_clinician.approve(db_session, email)
    assert audit_events(db_session, resource_id=gone.user.id, action="clinician.approved") == []


def test_list_shows_only_active_pending_clinicians(create_user, db_session):
    create_user(role="doctor", email="listed.doctor@example.test", approved=False)
    create_user(role="doctor", email="approved.doctor@example.test")
    create_user(role="patient", email="listed.patient@example.test")

    emails = [row.email for row in approve_clinician.pending_clinicians(db_session)]

    assert "listed.doctor@example.test" in emails
    assert "approved.doctor@example.test" not in emails
    assert "listed.patient@example.test" not in emails


def test_command_line(create_user, db_session, monkeypatch, capsys):
    monkeypatch.setattr(
        approve_clinician, "get_session_factory", lambda: lambda: nullcontext(db_session)
    )
    doctor = create_user(
        role="doctor", email="cli.doctor@example.test", full_name="د. سامي", approved=False
    )
    db_session.get(ProviderProfile, doctor.user.id).syndicate_number = "4455667"
    create_user(role="patient", email="cli.patient@example.test")

    approve_clinician.main(["--list"])
    [line] = [x for x in capsys.readouterr().out.splitlines() if "cli.doctor" in x]
    assert "د. سامي" in line and "syndicate no. 4455667" in line

    approve_clinician.main(["cli.doctor@example.test"])
    out = capsys.readouterr().out.strip()
    assert out.startswith("approved: cli.doctor@example.test")
    assert "د. سامي" in out and out.endswith("syndicate no. 4455667")

    approve_clinician.main(["cli.doctor@example.test"])
    assert capsys.readouterr().out.startswith("already approved: cli.doctor@example.test")

    with pytest.raises(SystemExit, match="patient account"):
        approve_clinician.main(["cli.patient@example.test"])


def test_clinician_without_a_number_is_listed_as_none_given(create_user, db_session):
    """Accounts made before the number was asked have none; the list still shows them."""
    older = create_user(role="doctor", email="older.doctor@example.test", approved=False)
    db_session.get(ProviderProfile, older.user.id).syndicate_number = None
    db_session.flush()

    [row] = [
        row
        for row in approve_clinician.pending_clinicians(db_session)
        if row.email == "older.doctor@example.test"
    ]

    assert approve_clinician.describe(row).endswith("syndicate no. (none given)")


# --- syndicate number at sign-up -------------------------------------------------------------


@pytest.mark.parametrize("role", ["doctor", "physiotherapist"])
def test_clinician_sign_up_stores_the_syndicate_number(client, db_session, role):
    auth = _sign_up(client, role, f"number.{role}@example.test")

    profile = db_session.get(ProviderProfile, uuid.UUID(auth["user"]["id"]))
    assert profile.syndicate_number == "12345"


def test_arabic_digits_are_stored_as_western_digits(client, db_session):
    response = client.post(
        REGISTER, json=_body("doctor", "arabic.digits@example.test", syndicate_number=" ١٢٣٤٥ ")
    )

    assert response.status_code == 201
    profile = db_session.get(ProviderProfile, uuid.UUID(response.json()["user"]["id"]))
    assert profile.syndicate_number == "12345"


@pytest.mark.parametrize("role", ["doctor", "physiotherapist"])
def test_clinician_sign_up_without_a_number_is_refused(client, db_session, role):
    body = _body(role, f"nonumber.{role}@example.test")
    del body["syndicate_number"]

    response = client.post(REGISTER, json=body)

    assert response.status_code == 422
    assert "syndicate" in response.text
    assert (
        db_session.scalar(select(func.count()).select_from(User).where(User.email == body["email"]))
        == 0
    )


@pytest.mark.parametrize(
    "number", ["", "   ", "12a45", "12-345", "+12345", "1.5", "1" * 21, None, 12345]
)
def test_syndicate_number_must_be_digits_only(client, number):
    body = _body("doctor", "bad.number@example.test", syndicate_number=number)

    assert client.post(REGISTER, json=body).status_code == 422


def test_patient_sign_up_refuses_a_syndicate_number(client):
    body = _body("patient", "patient.number@example.test", syndicate_number="12345")

    assert client.post(REGISTER, json=body).status_code == 422


def test_database_refuses_a_number_that_is_not_digits(create_user, db_session):
    doctor = create_user(role="doctor")
    db_session.get(ProviderProfile, doctor.user.id).syndicate_number = "12a45"

    with pytest.raises(IntegrityError, match="syndicate_number_digits"):
        db_session.flush()
