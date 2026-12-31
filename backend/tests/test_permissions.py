"""Permission matrix for every protected endpoint (AGENTS.md rule 2). Each new endpoint
adds a row here.

Each row: endpoint, then the expected status for each caller. Every request carries a
valid body, so the status shows only the access decision. 401 = not logged in;
403 = logged in but not allowed; every 403 must also leave exactly one access.denied
audit row, and nothing else may leave one.

- MATRIX: endpoints that need no existing data. Doctors here have a completed profile.
- RESOURCE_MATRIX: endpoints about one patient, relationship or invitation. Each case
  sets up a patient with a related doctor (all four scopes) and an open invitation,
  then calls as each kind of caller.
The rules behind relationship and scope decisions are tested in test_access_policy.py.
"""

import uuid
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from app.modules.auth.models import CONSENT_VERSION
from app.modules.safety.models import CatalogProduct
from tests.conftest import PASSWORD, auth_header, cairo_today, denials, prescribe

CALLERS = ("anonymous", "patient", "doctor", "physiotherapist")
NO_CODE = {"code": "ABCD-EFGH"}  # well-formed but unknown: 404 for allowed callers

MATRIX = [
    # (method, path, json body, {caller: expected status})
    (
        "GET",
        "/api/v1/profiles/me",
        None,
        {"anonymous": 401, "patient": 200, "doctor": 200, "physiotherapist": 200},
    ),
    (
        "PATCH",
        "/api/v1/profiles/me/patient",
        {"gender": "female"},
        {"anonymous": 401, "patient": 200, "doctor": 403, "physiotherapist": 403},
    ),
    (
        "PATCH",
        "/api/v1/profiles/me/provider",
        {"demo_institution": "Demo Hospital"},
        {"anonymous": 401, "patient": 403, "doctor": 200, "physiotherapist": 200},
    ),
    (
        "GET",
        "/api/v1/physiotherapists",
        None,
        {"anonymous": 401, "patient": 403, "doctor": 200, "physiotherapist": 403},
    ),
    (
        "POST",
        "/api/v1/auth/change-password",
        {"current_password": PASSWORD, "new_password": "another-password"},
        {"anonymous": 401, "patient": 200, "doctor": 200, "physiotherapist": 200},
    ),
    (
        "POST",
        "/api/v1/auth/consent",
        {"health_data_consent": True, "consent_version": CONSENT_VERSION},
        {"anonymous": 401, "patient": 200, "doctor": 200, "physiotherapist": 200},
    ),
    (
        "POST",
        "/api/v1/account/deactivate",
        {"password": PASSWORD},
        {"anonymous": 401, "patient": 204, "doctor": 204, "physiotherapist": 204},
    ),
    # M2
    (
        "POST",
        "/api/v1/invitations",
        {},
        {"anonymous": 401, "patient": 201, "doctor": 201, "physiotherapist": 403},
    ),
    (
        "GET",
        "/api/v1/invitations",
        None,
        {"anonymous": 401, "patient": 200, "doctor": 200, "physiotherapist": 403},
    ),
    *(
        (
            "POST",
            f"/api/v1/invitations/{action}",
            NO_CODE,
            {"anonymous": 401, "patient": 404, "doctor": 404, "physiotherapist": 403},
        )
        for action in ("preview", "accept", "reject")
    ),
    (
        "GET",
        "/api/v1/relationships",
        None,
        {"anonymous": 401, "patient": 200, "doctor": 200, "physiotherapist": 403},
    ),
]

CASES = [
    pytest.param(method, path, body, caller, expected[caller], id=f"{method} {path} as {caller}")
    for method, path, body, expected in MATRIX
    for caller in CALLERS
]


@pytest.mark.parametrize(("method", "path", "body", "caller", "expected"), CASES)
def test_permission_matrix(
    client, create_user, create_doctor, audit_session, method, path, body, caller, expected
):
    headers, user = {}, None
    if caller != "anonymous":
        session = create_doctor() if caller == "doctor" else create_user(role=caller)
        headers, user = auth_header(session.access_token), session.user

    response = client.request(method, path, json=body, headers=headers)

    assert response.status_code == expected, response.text
    if expected in (401, 403):
        assert response.json()["error"]["code"] in {"not_authenticated", "forbidden"}
    # Every 403 writes exactly one access.denied audit row (NFR-004); 401s write none.
    if user is not None:
        rows = denials(audit_session, user.id)
        if expected == 403:
            assert len(rows) == 1
            assert rows[0].details["method"] == method
            assert rows[0].details["route"] == path  # the route template, no real ids
        else:
            assert rows == []


@pytest.mark.parametrize("role", ["patient", "doctor", "physiotherapist"])
@pytest.mark.parametrize(("method", "path", "body"), [row[:3] for row in MATRIX])
def test_deactivated_user_is_refused_everywhere(client, create_user, role, method, path, body):
    session = create_user(role=role)
    headers = auth_header(session.access_token)
    client.post("/api/v1/account/deactivate", json={"password": PASSWORD}, headers=headers)

    response = client.request(method, path, json=body, headers=headers)

    assert response.status_code == 401


# --- endpoints about one patient, relationship or invitation ------------------------

RESOURCE_CALLERS = (
    "anonymous",
    "patient",  # the patient the data belongs to
    "related_doctor",  # active relationship, all four scopes
    "unrelated_doctor",
    "other_patient",
    "physiotherapist",
)

RESOURCE_MATRIX = [
    # (method, path template, body, {caller: expected status})
    (
        "GET",
        "/api/v1/patients/{patient_id}/profile",
        None,
        dict(zip(RESOURCE_CALLERS, (401, 200, 200, 403, 403, 403), strict=True)),
    ),
    (
        "PUT",
        "/api/v1/relationships/{relationship_id}/consents",
        {"scopes": ["documents"]},
        dict(zip(RESOURCE_CALLERS, (401, 200, 403, 403, 403, 403), strict=True)),
    ),
    (
        "POST",
        "/api/v1/relationships/{relationship_id}/terminate",
        None,
        dict(zip(RESOURCE_CALLERS, (401, 200, 200, 403, 403, 403), strict=True)),
    ),
    (
        # Someone else's invitation looks like a missing one (404), not a 403.
        "POST",
        "/api/v1/invitations/{invitation_id}/cancel",
        None,
        dict(zip(RESOURCE_CALLERS, (401, 200, 404, 404, 404, 403), strict=True)),
    ),
]

# --- M3: medical records and documents ----------------------------------------------
# Each case also has entries recorded by the patient (history, vital, document) and by the
# related doctor (diagnosis, allergy, vital, document). Only the recorder edits or deletes
# (BR-013, BR-014), so the expected status depends on whose entry the path names.


class Upload:
    """A multipart body (FR-024) instead of JSON."""

    def kwargs(self) -> dict:
        return {"data": {"title": "Synthetic"}, "files": {"file": ("x.pdf", b"%PDF-1.4 x")}}


class Answer:
    """An answer to the next dose of the related doctor's medication (made in the fixture,
    so its time is known only then)."""

    def kwargs(self, ids) -> dict:
        return {"json": ids["answer"]}


class FromIds:
    """A JSON body made in the fixture (it needs ids that exist only then), e.g. a
    medication with its safety check."""

    def __init__(self, key: str):
        self.key = key

    def kwargs(self, ids) -> dict:
        return {"json": ids[self.key]}


def _request_kwargs(body, ids) -> dict:
    if isinstance(body, Upload):
        return body.kwargs()
    if isinstance(body, Answer | FromIds):
        return body.kwargs(ids)
    return {"json": body}


def _row(method, path, body, *statuses):
    return (method, path, body, dict(zip(RESOURCE_CALLERS, statuses, strict=True)))


BP = {"systolic": 130, "diastolic": 85}
VITAL = {
    "vital_type": "blood_pressure",
    "value": BP,
    "measured_at": (datetime.now(UTC) - timedelta(hours=1)).isoformat(),
}
P = "/api/v1/patients/{patient_id}"
#                   anonymous, patient, related doctor, unrelated doctor, other patient, physio
READ = (401, 200, 200, 403, 403, 403)
CREATE_BY_BOTH = (401, 201, 201, 403, 403, 403)
CREATE_BY_DOCTOR = (401, 403, 201, 403, 403, 403)
PATIENTS_OWN = (401, 200, 403, 403, 403, 403)
DOCTORS_OWN = (401, 403, 200, 403, 403, 403)
DELETE_PATIENTS_OWN = (401, 204, 403, 403, 403, 403)

RESOURCE_MATRIX += [
    *(
        _row("GET", f"{P}/{section}", None, *READ)
        for section in ("history", "diagnoses", "allergies", "vitals", "documents")
    ),
    _row("POST", f"{P}/history", {"category": "surgery", "description": "x"}, *CREATE_BY_BOTH),
    _row("PATCH", P + "/history/{patient_history_id}", {"description": "y"}, *PATIENTS_OWN),
    _row("POST", f"{P}/diagnoses", {"title": "x", "diagnosed_on": "2024-01-01"}, *CREATE_BY_DOCTOR),
    _row("PATCH", P + "/diagnoses/{doctor_diagnosis_id}", {"title": "y"}, *DOCTORS_OWN),
    _row(
        "POST",
        f"{P}/allergies",
        {"allergen": "x", "reaction": "x", "severity": "mild"},
        *CREATE_BY_DOCTOR,
    ),
    _row("PATCH", P + "/allergies/{doctor_allergy_id}", {"severity": "severe"}, *DOCTORS_OWN),
    _row("POST", f"{P}/vitals", VITAL, *CREATE_BY_BOTH),
    _row("PATCH", P + "/vitals/{patient_vital_id}", {"value": BP}, *PATIENTS_OWN),
    _row("PATCH", P + "/vitals/{doctor_vital_id}", {"value": BP}, *DOCTORS_OWN),
    _row("DELETE", P + "/vitals/{patient_vital_id}", None, *DELETE_PATIENTS_OWN),
    # Doctors never delete vital signs, not even their own (BR-014).
    _row("DELETE", P + "/vitals/{doctor_vital_id}", None, 401, 403, 403, 403, 403, 403),
    _row("POST", f"{P}/documents", Upload(), *CREATE_BY_BOTH),
    _row("GET", "/api/v1/documents/{patient_document_id}/download", None, *READ),
    _row("DELETE", "/api/v1/documents/{patient_document_id}", None, *DELETE_PATIENTS_OWN),
    _row("DELETE", "/api/v1/documents/{doctor_document_id}", None, 401, 403, 204, 403, 403, 403),
]

# --- M4: medications, personal reminders, occurrences, adherence ------------------------
# The related doctor prescribed one medication and the patient has one personal reminder.
# Personal-reminder routes and /me and /adherence use the caller's own data, so another
# patient gets 200 or 201 with their own (empty) data, and 404 for this patient's reminder.

R = "/api/v1/personal-reminders"


def m4_schedule(**changes) -> dict:
    """08:00 from the patient's today, built when the test runs (see cairo_today)."""
    start = cairo_today().isoformat()
    return {"kind": "fixed_times", "times": ["08:00"], "start_date": start, **changes}


def m4_medication(**changes) -> dict:
    return {"entered_name": "Synthetic", "dosage": "1", "schedule": m4_schedule(), **changes}


def m4_reminder() -> dict:
    return {"medication_name": "Synthetic", "schedule": m4_schedule()}


OCCURRENCES = "/api/v1/me/occurrences?from=2027-01-01T00:00:00Z&to=2027-01-08T00:00:00Z"
OWN_DATA = (401, 200, 403, 403, 200, 403)

RESOURCE_MATRIX += [
    _row("GET", f"{P}/medications", None, *READ),
    # From M5 a new medication needs a safety check of the same doctor (made in the fixture).
    _row("POST", f"{P}/medications", FromIds("medication_with_check"), *CREATE_BY_DOCTOR),
    _row("PATCH", P + "/medications/{doctor_medication_id}", {"dosage": "2"}, *DOCTORS_OWN),
    _row("POST", P + "/medications/{doctor_medication_id}/stop", {}, *DOCTORS_OWN),
    # The doctor's view of shared reminders; the patient has their own list.
    _row("GET", f"{P}/personal-reminders", None, 401, 403, 200, 403, 403, 403),
    _row("GET", f"{P}/adherence", None, *READ),
    _row("GET", R, None, *OWN_DATA),
    _row("POST", R, FromIds("new_reminder"), 401, 201, 403, 403, 201, 403),
    _row("PATCH", R + "/{patient_reminder_id}", {"dosage_note": "x"}, 401, 200, 403, 403, 404, 403),
    _row("DELETE", R + "/{patient_reminder_id}", None, 401, 204, 403, 403, 404, 403),
    _row("GET", OCCURRENCES, None, *OWN_DATA),
    _row("POST", "/api/v1/adherence/medications", Answer(), 401, 201, 403, 403, 404, 403),
]

# --- M5: catalog and safety checks ----------------------------------------------------
# The catalog holds no patient data: doctors and patients search it, physiotherapists not.

# The related doctor has a pending check, and a decided check for linking the unmapped
# medication to a catalog product. Checks are the doctor's own: others get 403 from the
# policy, or 404 for the related doctor's check when they are a doctor without access.

RESOURCE_MATRIX += [
    _row("GET", "/api/v1/catalog/search?q=synthetic", None, 401, 200, 200, 200, 200, 403),
    _row("POST", "/api/v1/catalog/suggest", {"query": "synthetic"}, 401, 403, 200, 200, 403, 403),
    # M10-E (ADR-036): the ingredient list and its AI suggestion are for doctors only.
    _row("GET", "/api/v1/catalog/ingredients?q=synthetic", None, 401, 403, 200, 200, 403, 403),
    _row(
        "POST",
        "/api/v1/catalog/ingredient-suggestions",
        {"query": "synthetic"},
        *(401, 403, 200, 200, 403, 403),
    ),
    _row("POST", f"{P}/safety-checks", {"entered_name": "Synthetic"}, *CREATE_BY_DOCTOR),
    _row("GET", P + "/safety-checks/{pending_check_id}", None, *DOCTORS_OWN),
    _row(
        "POST",
        P + "/safety-checks/{pending_check_id}/decision",
        {"decision": "cancelled"},
        *DOCTORS_OWN,
    ),
    _row(
        "POST",
        P + "/medications/{doctor_medication_id}/link-product",
        FromIds("link"),
        *DOCTORS_OWN,
    ),
]

# --- M11: food check-in (ADR-037) --------------------------------------------------------
# /me routes are the caller's own data (another patient gets 200 with their own). The food
# log is for the patient's doctors with the medications scope only: never the patient, so
# no level ever reaches the patient's app.

RESOURCE_MATRIX += [
    _row("GET", "/api/v1/food/chips", None, 401, 200, 200, 200, 200, 200),
    _row("GET", "/api/v1/me/food-checkin", None, *OWN_DATA),
    _row("PUT", "/api/v1/me/food-checkin", {"none_of_these": True}, *OWN_DATA),
    _row("GET", "/api/v1/me/food-settings", None, *OWN_DATA),
    _row("PUT", "/api/v1/me/food-settings", {"alcohol": "prefer_not"}, *OWN_DATA),
    _row("GET", f"{P}/food-log", None, 401, 403, 200, 403, 403, 403),
]

# --- M13: daily mind exercises (ADR-039) ------------------------------------------------
# The patient's own results only. The doctor's trend is a part of /progress
# (medical_records scope), tested in test_mind_exercises.py and test_progress.py.

RESOURCE_MATRIX += [
    _row("GET", "/api/v1/me/mind-exercises", None, *OWN_DATA),
    _row("POST", "/api/v1/me/mind-exercises", {"game": "pairs"}, 401, 201, 403, 403, 201, 403),
]

# --- M14: adherence follow-up suggestion (ADR-040) ---------------------------------------
# Doctors only; each doctor gets their own patients who share medications (an unrelated
# doctor gets an empty list). Never the patient or the physiotherapist.

RESOURCE_MATRIX += [
    _row("GET", "/api/v1/dashboard/doctor/follow-up", None, 401, 403, 200, 200, 403, 403),
]

RESOURCE_CASES = [
    pytest.param(method, path, body, caller, expected[caller], id=f"{method} {path} as {caller}")
    for method, path, body, expected in RESOURCE_MATRIX
    for caller in RESOURCE_CALLERS
]


@pytest.fixture
def resources(client, create_user, create_doctor, make_relationship, db_session):
    from app.core.scopes import ALL_SCOPES

    patient = create_user(role="patient")
    related = create_doctor()
    relationship = make_relationship(patient.user.id, related.user.id, ALL_SCOPES)
    invitation = client.post(
        "/api/v1/invitations", json={}, headers=auth_header(patient.access_token)
    ).json()
    callers = {
        "patient": patient,
        "related_doctor": related,
        "unrelated_doctor": create_doctor(),
        "other_patient": create_user(role="patient"),
        "physiotherapist": create_user(role="physiotherapist"),
    }
    ids = {
        "patient_id": patient.user.id,
        "relationship_id": relationship.id,
        "invitation_id": invitation["id"],
    }

    def created(who, path, **kwargs) -> str:
        url = f"/api/v1/patients/{patient.user.id}/{path}"
        response = client.post(url, headers=auth_header(who.access_token), **kwargs)
        assert response.status_code == 201, response.text
        return response.json()["id"]

    ids.update(
        patient_history_id=created(
            patient, "history", json={"category": "surgery", "description": "x"}
        ),
        doctor_diagnosis_id=created(
            related, "diagnoses", json={"title": "x", "diagnosed_on": "2024-01-01"}
        ),
        doctor_allergy_id=created(
            related, "allergies", json={"allergen": "x", "reaction": "x", "severity": "mild"}
        ),
        patient_vital_id=created(patient, "vitals", json=VITAL),
        doctor_vital_id=created(related, "vitals", json=VITAL),
        patient_document_id=created(patient, "documents", **Upload().kwargs()),
        doctor_document_id=created(related, "documents", **Upload().kwargs()),
    )
    ids["doctor_medication_id"] = prescribe(
        client, related, patient.user.id, next_dose_medication()
    ).json()["id"]

    # M5: checks of the related doctor, and one catalog product (no ingredients needed).
    def check(body, decide=True) -> str:
        url = f"/api/v1/patients/{patient.user.id}/safety-checks"
        headers = auth_header(related.access_token)
        check_id = client.post(url, json=body, headers=headers).json()["id"]
        if decide:
            client.post(
                f"{url}/{check_id}/decision", json={"decision": "proceeded"}, headers=headers
            )
        return check_id

    product = CatalogProduct(
        product_code="DDI-MATRIX", kind="generic", source_reference="DDInter", list_version="t"
    )
    db_session.add(product)
    db_session.flush()
    ids["pending_check_id"] = check({"entered_name": "Synthetic"}, decide=False)
    ids["medication_with_check"] = m4_medication(
        safety_check_id=check({"entered_name": m4_medication()["entered_name"]})
    )
    ids["new_reminder"] = m4_reminder()
    ids["link"] = {
        "catalog_product_id": str(product.id),
        "safety_check_id": check(
            {"catalog_product_id": str(product.id), "medication_id": ids["doctor_medication_id"]}
        ),
    }
    ids["patient_reminder_id"] = client.post(
        "/api/v1/personal-reminders", json=m4_reminder(), headers=auth_header(patient.access_token)
    ).json()["id"]
    ids["answer"] = {
        "source_type": "doctor_medication",
        "source_id": ids["doctor_medication_id"],
        "scheduled_at": next_dose_time().isoformat(),
        "response": "taken",
        "client_operation_id": str(uuid.uuid4()),
    }
    return callers, ids


def next_dose_time() -> datetime:
    """30 minutes from now, to the minute: inside the answer window (from 1 hour before)."""
    return (datetime.now(UTC) + timedelta(minutes=30)).replace(second=0, microsecond=0)


def next_dose_medication() -> dict:
    local = next_dose_time().astimezone(ZoneInfo("Africa/Cairo"))
    return m4_medication(schedule=m4_schedule(times=[local.strftime("%H:%M")]))


@pytest.mark.parametrize(("method", "path", "body", "caller", "expected"), RESOURCE_CASES)
def test_resource_permission_matrix(
    client, resources, audit_session, method, path, body, caller, expected
):
    callers, ids = resources
    headers, user = {}, None
    if caller != "anonymous":
        headers, user = auth_header(callers[caller].access_token), callers[caller].user

    response = client.request(
        method, path.format(**ids), headers=headers, **_request_kwargs(body, ids)
    )

    assert response.status_code == expected, response.text
    if user is not None:
        assert len(denials(audit_session, user.id)) == (1 if expected == 403 else 0)


@pytest.mark.parametrize(("method", "path", "body"), [row[:3] for row in RESOURCE_MATRIX])
def test_deactivated_user_is_refused_on_resource_endpoints(client, resources, method, path, body):
    callers, ids = resources
    patient = callers["patient"]
    client.post(
        "/api/v1/account/deactivate",
        json={"password": PASSWORD},
        headers=auth_header(patient.access_token),
    )

    response = client.request(
        method,
        path.format(**ids),
        headers=auth_header(patient.access_token),
        **_request_kwargs(body, ids),
    )
    assert response.status_code == 401


# --- clinicians pending approval (ADR-042, FR-007a) --------------------------------------
# A pending doctor or physiotherapist may use only their own account; every other endpoint
# answers 403 (one access.denied row). Where the role itself is refused the reason stays
# role_not_allowed; everywhere else it is clinician_pending.

OWN_ACCOUNT = {
    ("GET", "/api/v1/profiles/me"),
    ("PATCH", "/api/v1/profiles/me/provider"),
    ("POST", "/api/v1/auth/change-password"),
    ("POST", "/api/v1/auth/consent"),
    ("POST", "/api/v1/account/deactivate"),
}
# Endpoints outside MATRIX that a pending clinician reaches from the app: the Home
# dashboards and referral list are refused; their own notifications are not.
PENDING_EXTRA = [
    ("GET", "/api/v1/dashboard/doctor", None, {"doctor": 200, "physiotherapist": 403}),
    ("GET", "/api/v1/dashboard/doctor/follow-up", None, {"doctor": 200, "physiotherapist": 403}),
    ("GET", "/api/v1/dashboard/physiotherapist", None, {"doctor": 403, "physiotherapist": 200}),
    ("GET", "/api/v1/referrals", None, {"doctor": 403, "physiotherapist": 200}),
    ("GET", "/api/v1/notifications", None, {"doctor": 200, "physiotherapist": 200}),
    ("GET", "/api/v1/notifications/unread-count", None, {"doctor": 200, "physiotherapist": 200}),
]
OWN_ACCOUNT |= {("GET", "/api/v1/notifications"), ("GET", "/api/v1/notifications/unread-count")}

PENDING_CASES = [
    pytest.param(method, path, body, role, expected[role], id=f"{method} {path} as pending {role}")
    for method, path, body, expected in MATRIX + PENDING_EXTRA
    for role in ("doctor", "physiotherapist")
]


def _complete_profile(db_session, user_id, role) -> None:
    """Name, specialty and institution filled in, so only the approval is missing."""
    from app.modules.profiles.models import ProviderProfile

    profile = db_session.get(ProviderProfile, user_id)
    profile.specialty = "cardiology" if role == "doctor" else "geriatric"
    profile.demo_institution = "Demo Hospital"
    profile.profile_completed = True
    db_session.flush()


@pytest.mark.parametrize(("method", "path", "body", "role", "approved_status"), PENDING_CASES)
def test_pending_clinician_matrix(
    client, create_user, db_session, audit_session, method, path, body, role, approved_status
):
    session = create_user(role=role, approved=False)
    _complete_profile(db_session, session.user.id, role)

    response = client.request(method, path, json=body, headers=auth_header(session.access_token))

    rows = denials(audit_session, session.user.id)
    if (method, path) in OWN_ACCOUNT:
        assert response.status_code == approved_status, response.text
        assert rows == []
        return
    assert response.status_code == 403, response.text
    assert len(rows) == 1
    if approved_status == 403:
        assert rows[0].details["reason"] == "role_not_allowed"
    else:
        assert rows[0].details["reason"] == "clinician_pending"
        assert response.json()["error"]["code"] == "clinician_pending"


@pytest.mark.parametrize(("method", "path", "body"), [row[:3] for row in RESOURCE_MATRIX])
def test_pending_doctor_is_refused_even_with_a_relationship(
    client, resources, db_session, audit_session, method, path, body
):
    """The app never lets a pending doctor link with a patient; this sets the status on a
    related doctor with all four scopes, to show the status alone is enough to refuse."""
    from app.modules.profiles.models import ProviderProfile

    callers, ids = resources
    doctor = callers["related_doctor"]
    db_session.get(ProviderProfile, doctor.user.id).verification_status = "pending"
    db_session.flush()

    response = client.request(
        method,
        path.format(**ids),
        headers=auth_header(doctor.access_token),
        **_request_kwargs(body, ids),
    )

    if (method, path) == ("GET", "/api/v1/food/chips"):  # the fixed chip list, no patient data
        assert response.status_code == 200
        return
    assert response.status_code == 403, response.text
    assert len(denials(audit_session, doctor.user.id)) == 1
