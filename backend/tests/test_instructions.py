"""Doctor instructions, plain text (M7 PR 1; FR-057, FR-062, FR-063, FR-050).

Uses the M6 set-up (tests/rehab_setup.py): one patient, the referring doctor (all
scopes), another related doctor, a related doctor without the rehabilitation scope,
the referral's physiotherapist, another physiotherapist and another patient.
"""

import pytest
import sqlalchemy as sa
from sqlalchemy.exc import DBAPIError

from app.modules.instructions.models import InstructionVersion
from tests.conftest import denials
from tests.rehab_setup import build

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
TO_PATIENT = {"recipient": "patient", "content": {"patient_instructions": "Walk 20 minutes daily"}}


def to_physio(rid):
    return {
        "recipient": "physiotherapist",
        "referral_id": str(rid),
        "content": {"rehab_instructions": "Avoid deep knee bends for two weeks"},
    }


@pytest.fixture
def world(client, create_user, create_doctor, make_relationship, db_session, monkeypatch):
    env = build(client, create_user, create_doctor, make_relationship, db_session, monkeypatch)
    env.rid = env.referral("accepted")
    env.base = f"/api/v1/patients/{env.patient.user.id}/instructions"
    r = env.call(env.doctor, "POST", env.base, json=TO_PATIENT)
    assert r.status_code == 201, r.text
    env.ip = r.json()["id"]
    r = env.call(env.doctor, "POST", env.base, json=to_physio(env.rid))
    assert r.status_code == 201, r.text
    env.iph = r.json()["id"]
    return env


# --- the flow --------------------------------------------------------------------------------


def test_plain_text_is_delivered_at_once_and_seen_by_the_patient(world):
    env = world
    mine = env.call(env.patient, "GET", env.base).json()["items"]
    assert [i["id"] for i in mine] == [env.ip]  # not the physiotherapist's one
    item = mine[0]
    assert item["status"] == "approved"
    assert item["origin"] == "plain_text"
    assert item["current"]["content"]["patient_instructions"] == "Walk 20 minutes daily"
    assert item["current"]["is_approved"] is True
    assert item["history"] is None  # recipients see only the current version
    assert item["doctor"]["full_name"] == "Dr. Referrer"


def test_revision_replaces_for_the_recipient_and_keeps_history(world):
    env = world
    r = env.call(
        env.doctor,
        "POST",
        f"/api/v1/instructions/{env.ip}/versions",
        json={"content": {"patient_instructions": "Walk 30 minutes daily"}},
    )
    assert r.status_code == 201, r.text
    assert r.json()["current"]["version_number"] == 2
    assert [v["version_number"] for v in r.json()["history"]] == [2, 1]
    seen = env.call(env.patient, "GET", f"/api/v1/instructions/{env.ip}").json()
    assert seen["current"]["content"]["patient_instructions"] == "Walk 30 minutes daily"
    assert seen["history"] is None


def test_approved_versions_are_immutable_in_the_database(world, db_session):
    version = db_session.scalar(
        sa.select(InstructionVersion).where(InstructionVersion.instruction_id == world.ip)
    )
    with pytest.raises(DBAPIError, match="immutable"):
        db_session.execute(
            sa.update(InstructionVersion)
            .where(InstructionVersion.id == version.id)
            .values(content={"goals": "changed"})
        )
        db_session.flush()
    db_session.rollback()
    with pytest.raises(DBAPIError, match="immutable"):
        db_session.execute(sa.delete(InstructionVersion).where(InstructionVersion.id == version.id))
        db_session.flush()


def test_physiotherapist_sees_instructions_for_the_referral_only_while_it_lasts(world):
    env = world
    url = f"/api/v1/referrals/{env.rid}/instructions"
    items = env.call(env.physio, "GET", url).json()["items"]
    assert [i["id"] for i in items] == [env.iph]
    assert items[0]["current"]["content"]["rehab_instructions"].startswith("Avoid")
    # The patient ends rehabilitation: the physiotherapist loses the instructions.
    assert env.call(env.patient, "POST", f"/api/v1/referrals/{env.rid}/end").status_code == 200
    assert env.call(env.physio, "GET", url).status_code == 403
    assert env.call(env.physio, "GET", f"/api/v1/instructions/{env.iph}").status_code == 403
    # ... and the doctor can no longer revise it (state, not access).
    r = env.call(
        env.doctor,
        "POST",
        f"/api/v1/instructions/{env.iph}/versions",
        json={"content": {"rehab_instructions": "x"}},
    )
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "referral_not_accepted"


def test_physio_instruction_needs_an_accepted_referral_of_this_patient(world):
    env = world
    pending = env.create(physio_session=env.other_physio)
    assert pending.status_code == 201, pending.text
    r = env.call(env.doctor, "POST", env.base, json=to_physio(pending.json()["id"]))
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "referral_not_accepted"
    other = f"/api/v1/patients/{env.other_patient.user.id}/instructions"
    r = env.call(env.doctor, "POST", other, json=to_physio(env.rid))
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "referral_not_for_patient"


def test_patient_keeps_delivered_instructions_after_the_relationship_ends(world):
    env = world
    rel = env.relationship.id
    r = env.call(env.patient, "POST", f"/api/v1/relationships/{rel}/terminate")
    assert r.status_code == 200, r.text
    assert env.call(env.patient, "GET", f"/api/v1/instructions/{env.ip}").status_code == 200
    # The doctor's access ends with the relationship.
    assert env.call(env.doctor, "GET", f"/api/v1/instructions/{env.ip}").status_code == 403
    assert env.call(env.doctor, "GET", env.base).status_code == 403


@pytest.mark.parametrize(
    "content",
    [{}, {"goals": "   "}, {"goals": "x" * 4001}, {"goals": "a\x00b"}, {"unknown": "x"}],
)
def test_content_is_validated(world, content):
    env = world
    r = env.call(env.doctor, "POST", env.base, json={"recipient": "patient", "content": content})
    assert r.status_code == 422, r.text


def test_referral_id_only_for_the_physiotherapist(world):
    env = world
    body = {**TO_PATIENT, "referral_id": str(env.rid)}
    assert env.call(env.doctor, "POST", env.base, json=body).status_code == 422
    body = {"recipient": "physiotherapist", "content": {"goals": "x"}}
    assert env.call(env.doctor, "POST", env.base, json=body).status_code == 422


def test_writing_is_audited_without_content(world, db_session):
    from app.core import audit

    rows = db_session.scalars(
        sa.select(audit.AuditLog).where(audit.AuditLog.resource_id.in_([world.ip, world.iph]))
    ).all()
    assert {r.action for r in rows} == {"instruction.delivered"}
    assert {r.details["recipient"] for r in rows} == {"patient", "physiotherapist"}
    assert all("Walk" not in str(r.details) for r in rows)  # no content in the log


# --- permission matrix ---------------------------------------------------------------------------

#   anon pat  doc  oth  nosc phys ophy opat
MATRIX = [
    ("POST", "{base}", "to_patient", (401, 403, 201, 201, 201, 403, 403, 403)),
    ("POST", "{base}", "to_physio", (401, 403, 201, 403, 403, 403, 403, 403)),
    ("GET", "{base}", None, (401, 200, 200, 200, 200, 403, 403, 403)),
    ("GET", "/api/v1/referrals/{rid}/instructions", None, (401, 403, 200, 403, 403, 200, 403, 403)),
    ("GET", "/api/v1/instructions/{ip}", None, (401, 200, 200, 403, 403, 403, 403, 403)),
    ("GET", "/api/v1/instructions/{iph}", None, (401, 403, 200, 403, 403, 200, 403, 403)),
    (
        "POST",
        "/api/v1/instructions/{ip}/versions",
        "revise",
        (401, 403, 201, 403, 403, 403, 403, 403),
    ),
    (
        "POST",
        "/api/v1/instructions/{iph}/versions",
        "revise",
        (401, 403, 201, 403, 403, 403, 403, 403),
    ),
]
CASES = [
    pytest.param(method, path, body, caller, expected[i], id=f"{method} {path} as {caller}")
    for method, path, body, expected in MATRIX
    for i, caller in enumerate(CALLERS)
]


@pytest.mark.parametrize(("method", "path", "body", "caller", "expected"), CASES)
def test_instruction_permission_matrix(world, audit_session, method, path, body, caller, expected):
    env = world
    bodies = {
        "to_patient": TO_PATIENT,
        "to_physio": to_physio(env.rid),
        "revise": {"content": {"goals": "Updated goal"}},
    }
    who = None if caller == "anonymous" else getattr(env, caller)
    url = path.format(base=env.base, rid=env.rid, ip=env.ip, iph=env.iph)
    response = env.call(who, method, url, json=bodies.get(body))
    assert response.status_code == expected, response.text
    if who is not None:
        assert len(denials(audit_session, who.user.id)) == (1 if expected == 403 else 0)


# --- clinicians pending approval (ADR-042, FR-007a) ----------------------------------------------


PENDING_CASES = [
    pytest.param(
        method, path, body, caller, expected[CALLERS.index(caller)], id=f"{method} {path} {caller}"
    )
    for method, path, body, expected in MATRIX
    for caller in ("doctor", "physio")
]


@pytest.mark.parametrize(("method", "path", "body", "caller", "approved_status"), PENDING_CASES)
def test_pending_clinician_is_refused_on_instructions(
    world, db_session, audit_session, method, path, body, caller, approved_status
):
    from app.modules.profiles.models import ProviderProfile
    from tests.conftest import denials

    env = world
    who = getattr(env, caller)
    db_session.get(ProviderProfile, who.user.id).verification_status = "pending"
    db_session.flush()
    bodies = {
        "to_patient": TO_PATIENT,
        "to_physio": to_physio(env.rid),
        "revise": {"content": {"goals": "Updated goal"}},
    }
    url = path.format(base=env.base, rid=env.rid, ip=env.ip, iph=env.iph)

    response = env.call(who, method, url, json=bodies.get(body))

    assert response.status_code == 403, response.text
    # Where the approved clinician would get in, the reason is the pending account. Where
    # they are refused anyway, either refusal may come first (role check or pending).
    allowed_codes = (
        {"forbidden", "clinician_pending"} if approved_status == 403 else {"clinician_pending"}
    )
    assert response.json()["error"]["code"] in allowed_codes
    assert len(denials(audit_session, who.user.id)) == 1
