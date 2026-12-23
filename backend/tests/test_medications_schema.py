"""Database rules from migration 0005 (NFR-014): medications, personal reminders,
schedule versions and adherence logs."""

import pytest
from sqlalchemy import text

from tests.test_schema import _expect_violation, _insert_user

SCHEDULE = "CAST(:schedule AS jsonb)"  # a bound parameter, so no braces in the SQL


@pytest.fixture
def ids(db_session):
    ids = {
        "schedule": '{"kind": "as_needed"}',
        "p": _insert_user(db_session, email="p@example.test", role="patient"),
        "d": _insert_user(db_session, email="d@example.test", role="doctor"),
    }
    ids["med"] = db_session.execute(text(medication()), ids).scalar_one()
    ids["rem"] = db_session.execute(
        text(REMINDER.format(deleted="false", at="NULL")), ids
    ).scalar_one()
    return ids


MEDICATION = (
    "INSERT INTO doctor_medications"
    " (id, patient_id, doctor_id, entered_name, dosage, schedule, start_date, end_date,"
    " status, stopped_at, mapping_status, version)"
    f" VALUES (gen_random_uuid(), :p, :{{by}}, 'x', 'x', {SCHEDULE}, '2027-01-10',"
    " {end}, '{status}', {stopped_at}, '{mapping}', {version}) RETURNING id"
)
_MED_DEFAULTS = {
    "by": "d",
    "end": "NULL",
    "status": "active",
    "stopped_at": "NULL",
    "mapping": "unmapped",
    "version": 1,
}
REMINDER = (
    "INSERT INTO personal_reminders"
    " (id, patient_id, medication_name, schedule, is_deleted, deleted_at, version)"
    f" VALUES (gen_random_uuid(), :p, 'x', {SCHEDULE}, {{deleted}}, {{at}}, 1) RETURNING id"
)
VERSION = (
    "INSERT INTO schedule_versions"
    " (id, source_type, source_id, version, schedule, timezone, effective_from, effective_to)"
    f" VALUES (gen_random_uuid(), '{{type}}', :med, {{version}}, {SCHEDULE}, 'Africa/Cairo',"
    " '2027-01-10 08:00+00', {to})"
)
LOG = (
    "INSERT INTO medication_adherence_logs"
    " (id, patient_id, doctor_medication_id, personal_reminder_id, scheduled_at, response,"
    " responded_at, client_operation_id, schedule_version)"
    " VALUES (gen_random_uuid(), :p, {med}, {rem}, '{at}', '{response}', now(), {op}, {version})"
)
_LOG_DEFAULTS = {
    "med": ":med",
    "rem": "NULL",
    "at": "2027-01-10 06:00+00",
    "response": "taken",
    "op": "gen_random_uuid()",
    "version": 1,
}


def medication(**changes) -> str:
    return MEDICATION.format(**{**_MED_DEFAULTS, **changes})


def log(**changes) -> str:
    return LOG.format(**{**_LOG_DEFAULTS, **changes})


@pytest.mark.parametrize(
    ("statement", "constraint"),
    [
        (medication(status="completed"), "ck_doctor_medications_status"),
        (medication(mapping="guessed"), "ck_doctor_medications_mapping_status"),
        (medication(by="p"), "ck_doctor_medications_different_users"),
        (medication(end="'2027-01-09'"), "ck_doctor_medications_date_order"),
        # stopped and stopped_at always go together
        (medication(status="stopped"), "ck_doctor_medications_stopped_at_set"),
        (medication(stopped_at="now()"), "ck_doctor_medications_stopped_at_set"),
        (medication(version=0), "ck_doctor_medications_version_positive"),
        (REMINDER.format(deleted="true", at="NULL"), "ck_personal_reminders_deleted_at_set"),
        (REMINDER.format(deleted="false", at="now()"), "ck_personal_reminders_deleted_at_set"),
        (
            VERSION.format(type="voice_note", version=1, to="NULL"),
            "ck_schedule_versions_source_type",
        ),
        (
            VERSION.format(type="doctor_medication", version=0, to="NULL"),
            "ck_schedule_versions_version_positive",
        ),
        (
            VERSION.format(type="doctor_medication", version=1, to="'2027-01-10 07:00+00'"),
            "ck_schedule_versions_interval_order",
        ),
        (log(response="missed"), "ck_medication_adherence_logs_response"),
        # exactly one source: neither, or both, is refused
        (log(med="NULL"), "ck_medication_adherence_logs_one_source"),
        (log(rem=":rem"), "ck_medication_adherence_logs_one_source"),
        (log(version=0), "ck_medication_adherence_logs_schedule_version_positive"),
    ],
)
def test_invalid_rows_are_rejected(db_session, ids, statement, constraint):
    _expect_violation(db_session, statement, ids, constraint)


def test_valid_rows_are_accepted(db_session, ids):
    for statement in (
        medication(status="stopped", stopped_at="now()", end="'2027-01-10'"),
        REMINDER.format(deleted="true", at="now()"),
        VERSION.format(type="doctor_medication", version=1, to="'2027-01-11 08:00+00'"),
        VERSION.format(type="doctor_medication", version=2, to="NULL"),
        log(),
        log(med="NULL", rem=":rem", response="skipped"),
    ):
        db_session.execute(text(statement), ids)


def test_one_response_per_occurrence(db_session, ids):
    db_session.execute(text(log()), ids)
    _expect_violation(
        db_session, log(), ids, "uq_medication_adherence_logs_doctor_medication_occurrence"
    )

    db_session.execute(text(log(med="NULL", rem=":rem")), ids)
    _expect_violation(
        db_session,
        log(med="NULL", rem=":rem"),
        ids,
        "uq_medication_adherence_logs_personal_reminder_occurrence",
    )


def test_client_operation_id_is_unique(db_session, ids):
    op = "'00000000-0000-4000-8000-000000000001'"
    db_session.execute(text(log(op=op)), ids)
    _expect_violation(
        db_session,
        log(op=op, at="2027-01-10 18:00+00"),
        ids,
        "uq_medication_adherence_logs_client_operation_id",
    )


def test_versions_are_unique_and_only_one_is_open(db_session, ids):
    closed = VERSION.format(type="doctor_medication", version=1, to="'2027-01-11 08:00+00'")
    db_session.execute(text(closed), ids)
    _expect_violation(db_session, closed, ids, "uq_schedule_versions_source")

    db_session.execute(text(VERSION.format(type="doctor_medication", version=2, to="NULL")), ids)
    _expect_violation(
        db_session,
        VERSION.format(type="doctor_medication", version=3, to="NULL"),
        ids,
        "uq_schedule_versions_one_open",
    )
