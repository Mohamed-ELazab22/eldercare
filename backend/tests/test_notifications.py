"""M8 in-app notifications (FR-069, FR-070, AC-08): which events notify whom, the rules
for whose name is shown, read / unread, and the permission matrix of the endpoints."""

import json
import uuid
from datetime import timedelta

import pytest

from app.core.scopes import ALL_SCOPES, Scope
from tests.conftest import auth_header, denials
from tests.rehab_setup import NOW, build, set_clock

N = "/api/v1/notifications"
R = "/api/v1/referrals"


@pytest.fixture
def env(client, create_user, create_doctor, make_relationship, db_session, monkeypatch):
    return build(client, create_user, create_doctor, make_relationship, db_session, monkeypatch)


def mine(client, session, **params) -> dict:
    response = client.get(N, headers=auth_header(session.access_token), params=params)
    assert response.status_code == 200, response.text
    return response.json()


def kinds(client, session) -> list[tuple[str, str | None]]:
    """(type, actor_name) of the caller's notifications, sorted: the test clock stands
    still, so several notifications share one created_at and their order is not fixed."""
    return sorted(
        ((n["type"], n["actor_name"]) for n in mine(client, session)["items"]),
        key=lambda pair: (pair[0], pair[1] or ""),
    )


# --- care relationships ----------------------------------------------------------------------


def test_accepted_invitation_notifies_whoever_created_it(client, create_user, create_doctor):
    patient = create_user(role="patient", full_name="Amal Patient")
    doctor = create_doctor(full_name="Dr. Hany")
    invitation = client.post(
        "/api/v1/invitations", json={}, headers=auth_header(doctor.access_token)
    ).json()
    accepted = client.post(
        "/api/v1/invitations/accept",
        json={"code": invitation["code"], "scopes": ["medications"]},
        headers=auth_header(patient.access_token),
    )
    assert accepted.status_code == 201, accepted.text

    items = mine(client, doctor)["items"]
    assert [(n["type"], n["actor_name"], n["reference_type"]) for n in items] == [
        ("invitation_accepted", "Amal Patient", "relationship")
    ]
    assert items[0]["reference_id"] == accepted.json()["id"]
    assert mine(client, patient)["items"] == []  # not told about their own action


def test_changed_sharing_notifies_the_doctor_and_ending_notifies_the_other_side(
    client, create_user, create_doctor, make_relationship
):
    patient = create_user(role="patient", full_name="Amal Patient")
    doctor = create_doctor(full_name="Dr. Hany")
    relationship = make_relationship(patient.user.id, doctor.user.id, [Scope.MEDICATIONS])
    url = f"/api/v1/relationships/{relationship.id}"
    headers = auth_header(patient.access_token)

    same = client.put(f"{url}/consents", json={"scopes": ["medications"]}, headers=headers)
    assert same.status_code == 200
    assert mine(client, doctor)["items"] == []  # nothing changed, nothing to tell

    client.put(f"{url}/consents", json={"scopes": ["documents"]}, headers=headers)
    assert kinds(client, doctor) == [("consent_changed", "Amal Patient")]

    ended = client.post(f"{url}/terminate", headers=auth_header(doctor.access_token))
    assert ended.status_code == 200
    assert kinds(client, patient) == [("relationship_ended", "Dr. Hany")]
    assert kinds(client, doctor) == [("consent_changed", "Amal Patient")]


# --- referrals, reports, instructions ---------------------------------------------------------


def test_the_rehabilitation_loop_notifies_each_side(env, client):
    call, patient, doctor, physio = env.call, env.patient, env.doctor, env.physio
    rid = env.referral("awaiting_patient_consent")
    assert kinds(client, patient) == [("referral_awaiting_consent", "Dr. Referrer")]
    assert mine(client, physio)["items"] == []  # hidden until the patient consents

    call(patient, "POST", f"{R}/{rid}/consent", json={"document_ids": []})
    received = mine(client, physio)["items"]
    assert [(n["type"], n["actor_name"]) for n in received] == [
        ("referral_received", "Dr. Referrer")  # the doctor's name, never the patient's
    ]
    assert received[0]["reference_id"] == rid

    call(physio, "POST", f"{R}/{rid}/accept")
    call(physio, "POST", f"{R}/{rid}/plan", json={"title": "Knee plan", "exercises": []})
    call(physio, "POST", f"{R}/{rid}/reports", json={"summary": "Good start"})
    call(physio, "POST", f"{R}/{rid}/plan/complete", json={})

    expected = [
        ("referral_accepted", "PT Chosen"),
        ("referral_completed", "PT Chosen"),
        ("report_created", "PT Chosen"),
    ]
    assert kinds(client, doctor) == expected
    assert kinds(client, patient) == sorted(
        [("referral_awaiting_consent", "Dr. Referrer"), *expected]
    )
    assert kinds(client, physio) == [("referral_received", "Dr. Referrer")]
    # The other related doctor is not part of this referral.
    assert mine(client, env.other_doctor)["items"] == []


def test_rejection_notifies_doctor_and_patient(env, client):
    rid = env.referral("rejected")
    assert ("referral_rejected", "PT Chosen") in kinds(client, env.doctor)
    assert ("referral_rejected", "PT Chosen") in kinds(client, env.patient)
    assert all(n["reference_id"] == rid for n in mine(client, env.doctor)["items"])


def test_physiotherapist_never_learns_the_patient_before_acceptance(env, client):
    """The patient revokes the rehabilitation scope while the referral is pending: it is
    cancelled, and the physiotherapist is told without the patient's name (FR-049)."""
    env.referral("pending")
    client.put(
        f"/api/v1/relationships/{env.relationship.id}/consents",
        json={"scopes": [s for s in ALL_SCOPES if s != Scope.REHABILITATION]},
        headers=auth_header(env.patient.access_token),
    )
    assert kinds(client, env.physio) == [
        ("referral_cancelled", None),
        ("referral_received", "Dr. Referrer"),
    ]
    assert ("referral_cancelled", "Patient Rehab") in kinds(client, env.doctor)


def test_after_acceptance_the_patient_ending_is_named(env, client):
    rid = env.referral("accepted", exercises=0)
    env.call(env.patient, "POST", f"{R}/{rid}/end")
    assert ("referral_cancelled", "Patient Rehab") in kinds(client, env.physio)
    assert ("referral_cancelled", "Patient Rehab") in kinds(client, env.doctor)


def test_cancelled_before_consent_does_not_reach_the_physiotherapist(env, client):
    rid = env.referral("awaiting_patient_consent")
    env.call(env.doctor, "POST", f"{R}/{rid}/cancel")
    assert mine(client, env.physio)["items"] == []
    assert ("referral_cancelled", "Dr. Referrer") in kinds(client, env.patient)


def test_delivered_and_revised_instructions_notify_the_recipient(env, client):
    rid = env.referral("accepted", exercises=0)
    base = f"/api/v1/patients/{env.patient.user.id}/instructions"
    to_patient = env.call(
        env.doctor,
        "POST",
        base,
        json={"recipient": "patient", "content": {"patient_instructions": "Walk daily"}},
    )
    assert to_patient.status_code == 201, to_patient.text
    iid = to_patient.json()["id"]
    to_physio = env.call(
        env.doctor,
        "POST",
        base,
        json={
            "recipient": "physiotherapist",
            "referral_id": rid,
            "content": {"rehab_instructions": "Gentle knee work"},
        },
    )
    assert to_physio.status_code == 201, to_physio.text
    revised = env.call(
        env.doctor,
        "POST",
        f"/api/v1/instructions/{iid}/versions",
        json={"content": {"patient_instructions": "Walk twice daily"}},
    )
    assert revised.status_code == 201, revised.text

    patient_items = mine(client, env.patient)["items"]
    instruction_rows = [n for n in patient_items if n["reference_type"] == "instruction"]
    assert sorted((n["type"], n["reference_id"]) for n in instruction_rows) == [
        ("instruction_delivered", iid),
        ("instruction_updated", iid),
    ]
    physio_rows = [
        (n["reference_type"], n["reference_id"], n["actor_name"])
        for n in mine(client, env.physio)["items"]
        if n["type"] == "instruction_delivered"
    ]
    assert physio_rows == [("referral", rid, "Dr. Referrer")]


def test_notifications_hold_no_medical_text(env, client):
    """FR-069: no diagnosis, medication, exercise, report or instruction text reaches a
    notification, for anyone."""
    rid = env.referral("accepted")
    env.call(env.physio, "POST", f"{R}/{rid}/reports", json={"summary": "Pain in left knee"})
    env.call(
        env.doctor,
        "POST",
        f"/api/v1/patients/{env.patient.user.id}/instructions",
        json={"recipient": "patient", "content": {"precautions": "Avoid warfarin with aspirin"}},
    )
    secrets_ = [
        "Knee replacement",
        "strength work",
        "Walk 200 m",
        "No deep squats",
        "Sit to stand",
        "Knee plan",
        "Pain in left knee",
        "warfarin",
        "aspirin",
    ]
    for who in (env.patient, env.doctor, env.physio):
        body = json.dumps(mine(client, who))
        assert body != json.dumps({"items": [], "unread_count": 0})
        for text in secrets_:
            assert text not in body


# --- reading and marking ----------------------------------------------------------------------


def test_list_unread_count_and_marking(env, client, monkeypatch):
    rid = env.referral("accepted", exercises=0)
    set_clock(monkeypatch, NOW + timedelta(minutes=5))  # so the order is fixed
    env.call(env.physio, "POST", f"{R}/{rid}/plan", json={"title": "Plan", "exercises": []})
    env.call(env.physio, "POST", f"{R}/{rid}/plan/complete", json={})
    headers = auth_header(env.doctor.access_token)
    listed = mine(client, env.doctor)
    assert listed["unread_count"] == 2
    newest, older = listed["items"]
    assert newest["type"] == "referral_completed" and older["type"] == "referral_accepted"

    read = client.post(f"{N}/{older['id']}/read", headers=headers)
    assert read.status_code == 200
    assert read.json()["is_read"] is True and read.json()["read_at"] is not None
    assert client.get(f"{N}/unread-count", headers=headers).json() == {"unread_count": 1}
    unread_only = mine(client, env.doctor, unread_only="true")["items"]
    assert [n["id"] for n in unread_only] == [newest["id"]]

    unread = client.post(f"{N}/{older['id']}/unread", headers=headers).json()
    assert unread["is_read"] is False and unread["read_at"] is None

    assert client.post(f"{N}/read-all", headers=headers).json() == {"unread_count": 0}
    assert mine(client, env.doctor)["unread_count"] == 0
    assert mine(client, env.patient)["unread_count"] > 0  # only the caller's own


# --- permission matrix ----------------------------------------------------------------------


@pytest.mark.parametrize("action", ["read", "unread"])
@pytest.mark.parametrize("caller", ["patient", "other_doctor", "physio", "other_patient"])
def test_only_the_recipient_marks_a_notification(env, client, audit_session, action, caller):
    env.referral("accepted", exercises=0)
    target = mine(client, env.doctor)["items"][0]
    who = getattr(env, caller)
    response = client.post(f"{N}/{target['id']}/{action}", headers=auth_header(who.access_token))
    assert response.status_code == 403
    rows = denials(audit_session, who.user.id)
    assert len(rows) == 1
    assert rows[0].details["reason"] == "not_own_notification"
    assert rows[0].resource_id is not None


def test_unknown_notification_is_refused_like_another_users(env, client, audit_session):
    response = client.post(f"{N}/{uuid.uuid4()}/read", headers=auth_header(env.doctor.access_token))
    assert response.status_code == 403
    assert len(denials(audit_session, env.doctor.user.id)) == 1


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", ""),
        ("GET", "/unread-count"),
        ("POST", "/read-all"),
        ("POST", "/00000000-0000-0000-0000-000000000000/read"),
        ("POST", "/00000000-0000-0000-0000-000000000000/unread"),
    ],
)
def test_every_endpoint_needs_a_signed_in_user(client, method, path):
    assert client.request(method, f"{N}{path}").status_code == 401


@pytest.mark.parametrize("role", ["patient", "doctor", "physiotherapist"])
def test_every_role_reads_its_own_list(client, create_user, role):
    session = create_user(role=role)
    assert mine(client, session) == {"items": [], "unread_count": 0}
    headers = auth_header(session.access_token)
    assert client.post(f"{N}/read-all", headers=headers).status_code == 200
