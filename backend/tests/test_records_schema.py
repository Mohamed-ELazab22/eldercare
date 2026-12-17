"""Database rules from migration 0004 (NFR-014): medical records and documents."""

import pytest
from sqlalchemy import text

from tests.test_schema import _expect_violation, _insert_user


@pytest.fixture
def ids(db_session):
    return {
        "p": _insert_user(db_session, email="p@example.test", role="patient"),
        "d": _insert_user(db_session, email="d@example.test", role="doctor"),
    }


HISTORY = (
    "INSERT INTO medical_history"
    " (id, patient_id, category, description, recorded_by_id, recorder_role)"
    " VALUES (gen_random_uuid(), :p, '{category}', 'x', :{by}, '{role}')"
)
VITAL = (
    "INSERT INTO vital_signs"
    " (id, patient_id, recorded_by_id, recorder_role, vital_type, value, measured_at)"
    " VALUES (gen_random_uuid(), :p, :{by}, '{role}', '{type}', '{{}}', now())"
)
ALLERGY = (
    "INSERT INTO allergies (id, patient_id, doctor_id, allergen, reaction, severity)"
    " VALUES (gen_random_uuid(), :p, :{by}, 'x', 'x', '{severity}')"
)
DIAGNOSIS = (
    "INSERT INTO diagnoses (id, patient_id, doctor_id, title, diagnosed_on)"
    " VALUES (gen_random_uuid(), :p, :{by}, 'x', '2026-01-01')"
)
DOCUMENT = (
    "INSERT INTO medical_documents"
    " (id, patient_id, uploaded_by_id, title, mime_type, size_bytes, storage_key)"
    " VALUES (gen_random_uuid(), :p, :d, 'x', '{mime}', {size}, '{key}')"
)
KEY = "0123456789abcdef" * 2


@pytest.mark.parametrize(
    ("statement", "constraint"),
    [
        (
            HISTORY.format(category="rumour", by="p", role="patient"),
            "ck_medical_history_category",
        ),
        (
            HISTORY.format(category="surgery", by="d", role="physiotherapist"),
            "ck_medical_history_recorder_role",
        ),
        # A doctor's entry can never be labelled as the patient's own, or the reverse.
        (
            HISTORY.format(category="surgery", by="d", role="patient"),
            "ck_medical_history_recorder_matches_role",
        ),
        (
            HISTORY.format(category="surgery", by="p", role="doctor"),
            "ck_medical_history_recorder_matches_role",
        ),
        (VITAL.format(by="p", role="patient", type="mood"), "ck_vital_signs_vital_type"),
        (
            VITAL.format(by="d", role="patient", type="weight"),
            "ck_vital_signs_recorder_matches_role",
        ),
        (ALLERGY.format(by="d", severity="deadly"), "ck_allergies_severity"),
        (ALLERGY.format(by="p", severity="mild"), "ck_allergies_different_users"),
        (DIAGNOSIS.format(by="p"), "ck_diagnoses_different_users"),
        (
            DOCUMENT.format(mime="text/html", size=1, key=KEY),
            "ck_medical_documents_mime_type",
        ),
        (
            DOCUMENT.format(mime="application/pdf", size=0, key=KEY),
            "ck_medical_documents_size_bytes",
        ),
        (
            DOCUMENT.format(mime="application/pdf", size=10485761, key=KEY),
            "ck_medical_documents_size_bytes",
        ),
        (
            DOCUMENT.format(mime="application/pdf", size=1, key="../secret"),
            "ck_medical_documents_storage_key_format",
        ),
    ],
)
def test_invalid_rows_are_rejected(db_session, ids, statement, constraint):
    _expect_violation(db_session, statement, ids, constraint)


def test_valid_rows_are_accepted_and_storage_keys_are_unique(db_session, ids):
    document = DOCUMENT.format(mime="application/pdf", size=10485760, key=KEY)
    for statement in (
        HISTORY.format(category="surgery", by="p", role="patient"),
        HISTORY.format(category="surgery", by="d", role="doctor"),
        VITAL.format(by="d", role="doctor", type="weight"),
        ALLERGY.format(by="d", severity="mild"),
        DIAGNOSIS.format(by="d"),
        document,
    ):
        db_session.execute(text(statement), ids)

    _expect_violation(db_session, document, ids, "uq_medical_documents_storage_key")
