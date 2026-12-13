"""Database rules from migration 0003 (NFR-014): care relationships, consents, invitations,
and the append-only audit log."""

import importlib.util
from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError

from app.core.scopes import ALL_SCOPES
from tests.test_schema import _expect_violation, _insert_user

MIGRATION = (
    Path(__file__).parents[1] / "migrations" / "versions" / "0003_care_relationships_and_audit.py"
)


def _pair(db):
    patient = _insert_user(db, email="p@example.test", role="patient")
    doctor = _insert_user(db, email="d@example.test", role="doctor")
    return patient, doctor


def _relationship(db, patient, doctor, status="active") -> str:
    if status == "active":
        sql = (
            "INSERT INTO care_relationships (id, patient_id, doctor_id)"
            " VALUES (gen_random_uuid(), :p, :d) RETURNING id"
        )
    else:
        sql = (
            "INSERT INTO care_relationships"
            " (id, patient_id, doctor_id, status, terminated_at, terminated_by_id)"
            " VALUES (gen_random_uuid(), :p, :d, 'terminated', now(), :p) RETURNING id"
        )
    return db.execute(text(sql), {"p": patient, "d": doctor}).scalar_one()


def test_migration_scope_list_matches_app_constants():
    spec = importlib.util.spec_from_file_location("migration_0003", MIGRATION)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    assert module.SCOPES == ALL_SCOPES


def test_only_one_active_relationship_per_pair(db_session):
    patient, doctor = _pair(db_session)
    _relationship(db_session, patient, doctor, status="terminated")
    _relationship(db_session, patient, doctor)  # an ended one does not block a new one

    _expect_violation(
        db_session,
        "INSERT INTO care_relationships (id, patient_id, doctor_id)"
        " VALUES (gen_random_uuid(), :p, :d)",
        {"p": patient, "d": doctor},
        "uq_care_relationships_active_pair",
    )


def test_terminated_relationship_needs_time_and_actor(db_session):
    patient, doctor = _pair(db_session)
    _expect_violation(
        db_session,
        "INSERT INTO care_relationships (id, patient_id, doctor_id, status)"
        " VALUES (gen_random_uuid(), :p, :d, 'terminated')",
        {"p": patient, "d": doctor},
        "ck_care_relationships_termination_matches_status",
    )


def test_only_one_active_grant_per_scope(db_session):
    patient, doctor = _pair(db_session)
    rel = _relationship(db_session, patient, doctor)
    insert = (
        "INSERT INTO consent_records (id, relationship_id, scope, revoked_at)"
        " VALUES (gen_random_uuid(), :r, 'documents', :revoked)"
    )
    db_session.execute(text(insert), {"r": rel, "revoked": "2099-01-01T00:00:00Z"})
    db_session.execute(text(insert), {"r": rel, "revoked": None})

    _expect_violation(
        db_session, insert, {"r": rel, "revoked": None}, "uq_consent_records_active_scope"
    )


def test_unknown_scope_is_rejected(db_session):
    patient, doctor = _pair(db_session)
    rel = _relationship(db_session, patient, doctor)
    _expect_violation(
        db_session,
        "INSERT INTO consent_records (id, relationship_id, scope)"
        " VALUES (gen_random_uuid(), :r, 'everything')",
        {"r": rel},
        "ck_consent_records_scope",
    )


@pytest.mark.parametrize(
    ("code", "scopes", "constraint"),
    [
        ("ABCD0FGH", None, "ck_connection_invitations_code_format"),  # 0 is not allowed
        ("abcdefgh", None, "ck_connection_invitations_code_format"),
        ("ABCDEFGH", ["documents", "all"], "ck_connection_invitations_proposed_scopes_known"),
    ],
)
def test_invitation_rules(db_session, code, scopes, constraint):
    patient, _ = _pair(db_session)
    _expect_violation(
        db_session,
        "INSERT INTO connection_invitations (id, initiator_id, code, proposed_scopes, expires_at)"
        " VALUES (gen_random_uuid(), :u, :code, :scopes, now() + interval '48 hours')",
        {"u": patient, "code": code, "scopes": scopes},
        constraint,
    )


def test_accepted_invitation_needs_the_accepting_user(db_session):
    patient, _ = _pair(db_session)
    _expect_violation(
        db_session,
        "INSERT INTO connection_invitations (id, initiator_id, code, status, expires_at)"
        " VALUES (gen_random_uuid(), :u, 'ABCDEFGH', 'accepted', now())",
        {"u": patient},
        "ck_connection_invitations_accepted_by_matches_status",
    )


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE audit_logs SET action = 'changed' WHERE id = :id",
        "DELETE FROM audit_logs WHERE id = :id",
    ],
)
def test_audit_log_rejects_update_and_delete(db_session, statement):
    row_id = db_session.execute(
        text(
            "INSERT INTO audit_logs (id, action, resource_type, outcome)"
            " VALUES (gen_random_uuid(), 'test.event', 'test', 'success') RETURNING id"
        )
    ).scalar_one()

    with pytest.raises(DBAPIError) as error, db_session.begin_nested():
        db_session.execute(text(statement), {"id": row_id})
    assert "audit_logs is append-only" in str(error.value)
    assert not isinstance(error.value, IntegrityError)

    # The row is still there and unchanged.
    action = db_session.execute(
        text("SELECT action FROM audit_logs WHERE id = :id"), {"id": row_id}
    ).scalar_one()
    assert action == "test.event"
