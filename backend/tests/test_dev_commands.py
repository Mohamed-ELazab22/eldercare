"""Developer commands: python -m app.audit_tail and python -m app.dev_reset.

The reset is only tested inside the rolled-back test transaction; nothing is deleted
for real."""

import pytest
from sqlalchemy import func, select, text

from app import audit_tail, dev_reset
from app.core import audit
from app.modules.care.models import CareRelationship

LOCAL = "postgresql+psycopg://eldercare:x@localhost:5432/eldercare"


# --- dev_reset ----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("environment", "url", "confirmed", "refused_because"),
    [
        ("production", LOCAL, True, "production"),
        ("development", LOCAL.replace("localhost", "db.example.com"), True, "db.example.com"),
        ("development", LOCAL, False, dev_reset.CONFIRM_FLAG),
        ("test", LOCAL.replace("localhost", "127.0.0.1"), False, dev_reset.CONFIRM_FLAG),
    ],
)
def test_reset_refuses_unless_local_non_production_and_confirmed(
    environment, url, confirmed, refused_because
):
    assert refused_because in dev_reset.refusal_reason(environment, url, confirmed)


@pytest.mark.parametrize("host", ["localhost", "127.0.0.1"])
def test_reset_allowed_locally_with_confirmation(host):
    url = LOCAL.replace("localhost", host)
    assert dev_reset.refusal_reason("development", url, confirmed=True) is None


def test_reset_command_without_the_flag_exits_without_deleting():
    with pytest.raises(SystemExit) as exit_info:
        dev_reset.main([])
    assert dev_reset.CONFIRM_FLAG in str(exit_info.value.code)


def test_reset_empties_activity_tables_and_keeps_users(
    db_session, create_user, create_doctor, make_relationship
):
    from app.modules.auth.models import User

    patient = create_user(role="patient")
    make_relationship(patient.user.id, create_doctor().user.id, ["documents"])
    audit.record(db_session, actor_id=patient.user.id, action="test.event", resource_type="test")
    db_session.flush()
    # Fail fast instead of waiting if another connection holds a lock on these tables.
    db_session.execute(text("SET LOCAL lock_timeout = '5s'"))

    dev_reset.reset(db_session)

    for table in dev_reset.TABLES:
        assert db_session.execute(text(f"SELECT count(*) FROM {table}")).scalar_one() == 0
    assert db_session.get(User, patient.user.id) is not None
    assert db_session.scalar(select(func.count()).select_from(CareRelationship)) == 0


# --- audit_tail ---------------------------------------------------------------------


def test_audit_tail_prints_role_email_action_and_metadata(db_session, create_user):
    patient = create_user(role="patient", email="tail-test@example.test")
    audit.record(
        db_session,
        actor_id=patient.user.id,
        action="access.denied",
        resource_type="patient",
        resource_id=patient.user.id,
        outcome="denied",
        details={"reason": "not_own_record", "operation": "read"},
    )
    db_session.flush()

    lines = audit_tail.latest_lines(db_session, 5)

    [line] = [line for line in lines if "tail-test@example.test" in line]
    assert "denied" in line
    assert "access.denied" in line
    assert "patient tail-test@example.test" in line
    assert "operation=read reason=not_own_record" in line


def test_audit_tail_marks_unknown_actors(db_session):
    import uuid

    ghost = uuid.uuid4()
    audit.record(db_session, actor_id=ghost, action="test.event", resource_type="test")
    db_session.flush()

    lines = audit_tail.latest_lines(db_session, 20)

    assert any(f"unknown user {ghost}" in line for line in lines)


def test_audit_tail_rejects_bad_count():
    with pytest.raises(SystemExit):
        audit_tail.main(["-n", "0"])
