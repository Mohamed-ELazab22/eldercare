"""Permission matrix for every protected M1 endpoint (AGENTS.md rule 2).

Each row: endpoint, then the expected status for each caller. Every request carries a
valid body, so the status shows only the access decision. 401 = not logged in;
403 = logged in, but the role is not allowed; every 403 must also leave one access.denied
audit row. Relationship and consent rules are tested in test_access_policy.py.
"""

import pytest

from tests.conftest import PASSWORD, auth_header, denials

CALLERS = ("anonymous", "patient", "doctor", "physiotherapist")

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
]

CASES = [
    pytest.param(method, path, body, caller, expected[caller], id=f"{method} {path} as {caller}")
    for method, path, body, expected in MATRIX
    for caller in CALLERS
]


@pytest.mark.parametrize(("method", "path", "body", "caller", "expected"), CASES)
def test_permission_matrix(
    client, create_user, audit_session, method, path, body, caller, expected
):
    headers, user = {}, None
    if caller != "anonymous":
        session = create_user(role=caller)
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
