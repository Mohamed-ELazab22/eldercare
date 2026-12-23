"""Permission matrix for the central access policy, require_access() (AGENTS.md rule 2,
AC-02). Tested directly, without HTTP, so every combination stays fast:
caller (role and relationship state) x consent state x scope x operation.

Every denial must also write exactly one "access.denied" audit row with the reason.
Later milestones add their endpoints to test_permissions.py; the rules themselves are
fixed here.
"""

import pytest

from app.core.access import require_access
from app.core.errors import ApiError
from app.core.scopes import ALL_SCOPES, Scope
from tests.conftest import denials

SCOPES = [Scope(s) for s in ALL_SCOPES]
OPERATIONS = ["read", "write"]


@pytest.fixture
def people(create_user):
    return {
        "patient": create_user(role="patient").user,
        "other_patient": create_user(role="patient").user,
        "doctor": create_user(role="doctor").user,
        "physiotherapist": create_user(role="physiotherapist").user,
    }


def _check(db, audit_session, user, patient_id, scope, operation, expected_reason):
    """expected_reason None means access is allowed."""
    if expected_reason is None:
        require_access(db, user, patient_id, scope, operation)
        assert denials(audit_session, user.id) == []
        return

    with pytest.raises(ApiError) as error:
        require_access(db, user, patient_id, scope, operation)
    assert error.value.status_code == 403

    rows = denials(audit_session, user.id)
    assert len(rows) == 1
    row = rows[0]
    assert (row.outcome, row.resource_type, row.resource_id) == ("denied", "patient", patient_id)
    assert row.details["reason"] == expected_reason
    assert row.details["operation"] == operation
    assert row.details.get("scope") == (scope and str(scope))


@pytest.mark.parametrize("operation", OPERATIONS)
@pytest.mark.parametrize("scope", [None, *SCOPES])
def test_patient_reaches_own_data_only(db_session, audit_session, people, scope, operation):
    patient, other = people["patient"], people["other_patient"]
    _check(db_session, audit_session, patient, patient.id, scope, operation, None)
    _check(db_session, audit_session, other, patient.id, scope, operation, "not_own_record")


@pytest.mark.parametrize("operation", OPERATIONS)
@pytest.mark.parametrize("requested", SCOPES)
@pytest.mark.parametrize("granted", SCOPES)
def test_each_scope_controls_access_independently(
    db_session, audit_session, people, make_relationship, granted, requested, operation
):
    patient, doctor = people["patient"], people["doctor"]
    make_relationship(patient.id, doctor.id, scopes=[granted])

    expected = None if requested == granted else "scope_not_granted"
    _check(db_session, audit_session, doctor, patient.id, requested, operation, expected)


@pytest.mark.parametrize("operation", OPERATIONS)
@pytest.mark.parametrize("scope", [None, *SCOPES])
@pytest.mark.parametrize(
    ("state", "expected_with_scope", "expected_without_scope"),
    [
        # Related, but no consent at all: the relationship alone shows no data (BR-002).
        ("related_no_consent", "scope_not_granted", None),
        # Every scope was granted and then revoked.
        ("related_all_revoked", "scope_not_granted", None),
        ("terminated", "no_active_relationship", "no_active_relationship"),
        ("unrelated", "no_active_relationship", "no_active_relationship"),
    ],
)
def test_doctor_relationship_states(
    db_session,
    audit_session,
    people,
    make_relationship,
    state,
    expected_with_scope,
    expected_without_scope,
    scope,
    operation,
):
    patient, doctor = people["patient"], people["doctor"]
    if state == "related_no_consent":
        make_relationship(patient.id, doctor.id)
    elif state == "related_all_revoked":
        make_relationship(patient.id, doctor.id, revoked_scopes=SCOPES)
    elif state == "terminated":
        make_relationship(patient.id, doctor.id, scopes=SCOPES, status="terminated")

    expected = expected_with_scope if scope is not None else expected_without_scope
    _check(db_session, audit_session, doctor, patient.id, scope, operation, expected)


def test_doctor_relationship_with_another_patient_does_not_count(
    db_session, audit_session, people, make_relationship
):
    patient, other, doctor = people["patient"], people["other_patient"], people["doctor"]
    make_relationship(other.id, doctor.id, scopes=SCOPES)

    _check(
        db_session,
        audit_session,
        doctor,
        patient.id,
        Scope.MEDICAL_RECORDS,
        "read",
        "no_active_relationship",
    )


@pytest.mark.parametrize("operation", OPERATIONS)
@pytest.mark.parametrize("scope", [None, *SCOPES])
def test_physiotherapist_never_passes_patient_wide_access(
    # M6: physiotherapists reach data only through require_referral() (BR-003).
    db_session,
    audit_session,
    people,
    scope,
    operation,
):
    physio, patient = people["physiotherapist"], people["patient"]
    _check(
        db_session,
        audit_session,
        physio,
        patient.id,
        scope,
        operation,
        "physiotherapist_patient_endpoint",
    )


def test_unknown_patient_id_is_denied_like_an_unrelated_one(db_session, audit_session, people):
    import uuid

    doctor = people["doctor"]
    _check(
        db_session,
        audit_session,
        doctor,
        uuid.uuid4(),
        Scope.DOCUMENTS,
        "read",
        "no_active_relationship",
    )
