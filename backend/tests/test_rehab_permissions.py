"""Permission matrix for every M6 endpoint (AGENTS.md rule 2; M6 point C).

Callers: anonymous; the patient; the referring doctor; another doctor with the
rehabilitation scope; a related doctor without it; the referral's physiotherapist;
another physiotherapist; another patient.

ACCEPTED: one accepted referral with a plan (one exercise), one report and one shared
document. 401 = not logged in; 403 = not allowed (exactly one access.denied audit row;
nothing else may leave one); 409/404 = allowed to ask, but the state or the id says no.
The rules for the physiotherapist before acceptance are in BEFORE_ACCEPTANCE.
"""

import pytest

from tests.conftest import denials
from tests.rehab_setup import EXERCISE, FIRST, build

CALLERS = (
    "anonymous",
    "patient",
    "doctor",
    "other_doctor",
    "no_scope_doctor",
    "physio",
    "other_physio",
    "other_patient",
)

P = "/api/v1/patients/{patient_id}/referrals"
R = "/api/v1/referrals/{rid}"
ME_EXERCISES = "/api/v1/me/exercise-occurrences?from=2027-03-01T00:00:00Z&to=2027-03-04T00:00:00Z"


def row(method, path, body, *statuses):
    assert len(statuses) == len(CALLERS)
    return method, path, body, dict(zip(CALLERS, statuses, strict=True))


#                     anon pat  doc  oth  nosc phys ophy opat
READ_ALL = (401, 200, 200, 200, 403, 200, 403, 403)
PHYSIO_ONLY = (401, 403, 403, 403, 403, "ok", 403, 403)


def physio(ok):
    return tuple(ok if s == "ok" else s for s in PHYSIO_ONLY)


ACCEPTED = [
    # Creating: any doctor with the rehabilitation scope (to another physiotherapist,
    # since the chosen one already has an open referral for this patient).
    row("POST", P, "create", 401, 403, 201, 201, 403, 403, 403, 403),
    row("GET", P, None, 401, 200, 200, 200, 403, 403, 403, 403),  # BR-003: never patient-wide
    row("GET", "/api/v1/referrals", None, 401, 403, 403, 403, 403, 200, 200, 403),
    row("GET", R, None, *READ_ALL),
    row("POST", R + "/consent", {"document_ids": []}, 401, 409, 403, 403, 403, 403, 403, 403),
    row("POST", R + "/decline", None, 401, 409, 403, 403, 403, 403, 403, 403),
    row("POST", R + "/end", None, 401, 200, 403, 403, 403, 403, 403, 403),
    row("POST", R + "/cancel", None, 401, 403, 409, 403, 403, 403, 403, 403),
    row("POST", R + "/accept", None, *physio(409)),
    row("POST", R + "/reject", {"reason": "x"}, *physio(409)),
    row("GET", R + "/documents/{doc_id}/download", None, *physio(200)),
    row("POST", R + "/plan", {"title": "x"}, *physio(409)),
    row("GET", R + "/plan", None, *READ_ALL),
    row("PATCH", R + "/plan", {"title": "New"}, *physio(200)),
    row("POST", R + "/plan/complete", {}, *physio(200)),
    row("POST", R + "/plan/exercises", EXERCISE, *physio(201)),
    row("PATCH", R + "/plan/exercises/{exercise_id}", {"repetitions": 12}, *physio(200)),
    row("POST", R + "/plan/exercises/{exercise_id}/end", None, *physio(200)),
    row("GET", R + "/plan/occurrences", None, *READ_ALL),
    row("GET", R + "/reports", None, *READ_ALL),
    row("POST", R + "/reports", {"summary": "x"}, *physio(201)),
    row("POST", R + "/reports/{report_id}/versions", {"summary": "y"}, *physio(201)),
    row("GET", R + "/reports/{report_id}/versions", None, *READ_ALL),
    row(
        "POST",
        R + "/reports/{report_id}/comments",
        {"body": "x"},
        401,
        403,
        201,
        403,
        403,
        403,
        403,
        403,
    ),  # noqa: E501
    row("POST", "/api/v1/adherence/exercises", "answer", 401, 201, 403, 403, 403, 403, 403, 404),
    # M12 (ADR-038): the patient's own upcoming exercises; another patient gets their own
    # (empty) list.
    row("GET", ME_EXERCISES, None, 401, 200, 403, 403, 403, 403, 403, 200),
]

CASES = [
    pytest.param(method, path, body, caller, expected[caller], id=f"{method} {path} as {caller}")
    for method, path, body, expected in ACCEPTED
    for caller in CALLERS
]


@pytest.fixture
def world(client, create_user, create_doctor, make_relationship, db_session, monkeypatch):
    env = build(client, create_user, create_doctor, make_relationship, db_session, monkeypatch)
    rid = env.referral("accepted")
    [exercise_id] = env.exercise_ids(rid)
    report = env.call(
        env.physio, "POST", f"/api/v1/referrals/{rid}/reports", json={"summary": "v1"}
    )
    ids = {
        "patient_id": env.patient.user.id,
        "rid": rid,
        "doc_id": env.doc_id,
        "exercise_id": exercise_id,
        "report_id": report.json()["id"],
    }
    bodies = {
        "create": {"physiotherapist_id": str(env.other_physio.user.id), "reason": "Balance"},
        "answer": {
            "exercise_id": exercise_id,
            "scheduled_at": FIRST.isoformat(),
            "response": "completed",
            "client_operation_id": "33333333-3333-4333-8333-333333333333",
        },
    }
    return env, ids, bodies


def _send(env, caller, method, url, body, bodies):
    who = None if caller == "anonymous" else getattr(env, caller)
    json = bodies.get(body, body) if isinstance(body, str) else body
    return who, env.call(who, method, url, json=json)


@pytest.mark.parametrize(("method", "path", "body", "caller", "expected"), CASES)
def test_rehab_permission_matrix(world, audit_session, method, path, body, caller, expected):
    env, ids, bodies = world
    who, response = _send(env, caller, method, path.format(**ids), body, bodies)
    assert response.status_code == expected, response.text
    if who is not None:
        assert len(denials(audit_session, who.user.id)) == (1 if expected == 403 else 0)


# --- the physiotherapist before acceptance (FR-048, FR-049) -----------------------------------

BEFORE_ACCEPTANCE = [
    # (state, method, path, expected for the chosen physiotherapist)
    ("awaiting_patient_consent", "GET", R, 403),
    ("awaiting_patient_consent", "POST", R + "/accept", 403),
    ("pending", "GET", R, 200),
    ("pending", "GET", R + "/plan", 403),
    ("pending", "GET", R + "/plan/occurrences", 403),
    ("pending", "GET", R + "/reports", 403),
    ("pending", "GET", R + "/documents/{doc_id}/download", 403),
    ("pending", "POST", R + "/accept", 200),
    ("rejected", "GET", R, 200),
    ("rejected", "GET", R + "/documents/{doc_id}/download", 403),
]


@pytest.mark.parametrize(
    ("state", "method", "path", "expected"),
    BEFORE_ACCEPTANCE,
    ids=[f"{s} {m} {p}" for s, m, p, _ in BEFORE_ACCEPTANCE],
)
def test_physiotherapist_before_acceptance(
    client, create_user, create_doctor, make_relationship, db_session, monkeypatch,
    audit_session, state, method, path, expected,
):  # fmt: skip
    env = build(client, create_user, create_doctor, make_relationship, db_session, monkeypatch)
    rid = env.referral(state)
    url = path.format(rid=rid, doc_id=env.doc_id)
    response = env.call(env.physio, method, url)
    assert response.status_code == expected, response.text
    assert len(denials(audit_session, env.physio.user.id)) == (1 if expected == 403 else 0)


def test_physiotherapist_never_uses_patient_wide_endpoints(world, audit_session):
    """BR-003: even with an accepted referral, the generic patient endpoints refuse."""
    env, ids, _ = world
    base = f"/api/v1/patients/{ids['patient_id']}"
    for path in ("/profile", "/documents", "/medications", "/vitals"):
        assert env.call(env.physio, "GET", base + path).status_code == 403, path
    generic_download = f"/api/v1/documents/{ids['doc_id']}/download"
    assert env.call(env.physio, "GET", generic_download).status_code == 403


# --- clinicians pending approval (ADR-042, FR-007a) ------------------------------------------


@pytest.mark.parametrize("caller", ["doctor", "physio"])
@pytest.mark.parametrize(
    ("method", "path", "body"), [r[:3] for r in ACCEPTED], ids=[f"{r[0]} {r[1]}" for r in ACCEPTED]
)
def test_pending_clinician_is_refused_on_every_rehab_endpoint(
    world, db_session, audit_session, method, path, body, caller
):
    """The referring doctor and the referral's physiotherapist, with an accepted referral,
    lose all access as soon as their account is pending (one audited 403 each)."""
    from app.modules.profiles.models import ProviderProfile

    env, ids, bodies = world
    who = getattr(env, caller)
    db_session.get(ProviderProfile, who.user.id).verification_status = "pending"
    db_session.flush()

    _, response = _send(env, caller, method, path.format(**ids), body, bodies)

    assert response.status_code == 403, response.text
    assert len(denials(audit_session, who.user.id)) == 1
