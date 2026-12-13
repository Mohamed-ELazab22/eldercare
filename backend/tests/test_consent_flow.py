"""AC-02 end to end over HTTP, following the M2 demo script: a patient links doctor1 with
two scopes; doctor2, not linked, is denied and the denial is audited; changes made by
the patient take effect on the doctor's next request.

(Scope-by-scope access is tested in test_access_policy.py; there are no scoped record
endpoints until M3, so this flow checks relationship access through the basic profile.)
"""

from app.core.access import require_access
from app.core.errors import ApiError
from app.core.scopes import Scope
from tests.conftest import auth_header, denials


def _h(session):
    return auth_header(session.access_token)


def test_demo_flow(client, create_user, create_doctor, db_session, audit_session):
    patient = create_user(role="patient", full_name="Demo Patient")
    doctor1 = create_doctor(full_name="Doctor One")
    doctor2 = create_doctor(full_name="Doctor Two")
    profile_url = f"/api/v1/patients/{patient.user.id}/profile"

    # Before anything: no doctor sees the patient.
    assert client.get(profile_url, headers=_h(doctor1)).status_code == 403

    # 1. The patient invites with two scopes; doctor1 previews and accepts.
    code = client.post(
        "/api/v1/invitations",
        json={"proposed_scopes": ["medical_records", "medications"]},
        headers=_h(patient),
    ).json()["code"]
    preview = client.post("/api/v1/invitations/preview", json={"code": code}, headers=_h(doctor1))
    assert preview.json()["inviter"]["full_name"] == "Demo Patient"
    accepted = client.post("/api/v1/invitations/accept", json={"code": code}, headers=_h(doctor1))
    assert accepted.status_code == 201
    relationship_id = accepted.json()["id"]

    # 2. doctor1 is allowed; doctor2 gets 403 and the denial is in the audit log.
    assert client.get(profile_url, headers=_h(doctor1)).status_code == 200
    assert client.get(profile_url, headers=_h(doctor2)).status_code == 403
    [denial] = denials(audit_session, doctor2.user.id)
    assert denial.details["reason"] == "no_active_relationship"
    assert denial.details["route"] == "/api/v1/patients/{patient_id}/profile"

    # 3. Scopes: what the patient granted, and nothing else.
    def can(scope):
        try:
            require_access(db_session, doctor1.user, patient.user.id, scope)
            return True
        except ApiError:
            return False

    assert [can(s) for s in Scope] == [True, True, False, False]

    # 4. The patient removes medications: effective on the next request.
    client.put(
        f"/api/v1/relationships/{relationship_id}/consents",
        json={"scopes": ["medical_records"]},
        headers=_h(patient),
    )
    assert [can(s) for s in Scope] == [True, False, False, False]

    # 5. The patient ends the relationship: doctor1 loses all access on the next request.
    ended = client.post(f"/api/v1/relationships/{relationship_id}/terminate", headers=_h(patient))
    assert ended.status_code == 200
    assert client.get(profile_url, headers=_h(doctor1)).status_code == 403
    assert [can(s) for s in Scope] == [False, False, False, False]
