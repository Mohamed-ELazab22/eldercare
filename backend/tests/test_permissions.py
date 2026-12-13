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

import pytest

from tests.conftest import PASSWORD, auth_header, denials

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

RESOURCE_CASES = [
    pytest.param(method, path, body, caller, expected[caller], id=f"{method} {path} as {caller}")
    for method, path, body, expected in RESOURCE_MATRIX
    for caller in RESOURCE_CALLERS
]


@pytest.fixture
def resources(client, create_user, create_doctor, make_relationship):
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
    return callers, ids


@pytest.mark.parametrize(("method", "path", "body", "caller", "expected"), RESOURCE_CASES)
def test_resource_permission_matrix(
    client, resources, audit_session, method, path, body, caller, expected
):
    callers, ids = resources
    headers, user = {}, None
    if caller != "anonymous":
        headers, user = auth_header(callers[caller].access_token), callers[caller].user

    response = client.request(method, path.format(**ids), json=body, headers=headers)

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
        method, path.format(**ids), json=body, headers=auth_header(patient.access_token)
    )
    assert response.status_code == 401
