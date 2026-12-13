"""Database rules from migration 0002 (NFR-014: constraints protect the data even if
application code has a bug)."""

import importlib.util
from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.modules.profiles.specialties import ALL_SPECIALTIES

MIGRATION = Path(__file__).parents[1] / "migrations" / "versions" / "0002_identity_and_profiles.py"


def _insert_user(db, email="schema@example.test", role="patient", **extra) -> str:
    columns = {"email": email, "password_hash": "x", "role": role, **extra}
    names = ", ".join(["id", *columns])
    values = ", ".join(["gen_random_uuid()", *(f":{name}" for name in columns)])
    return db.execute(
        text(f"INSERT INTO users ({names}) VALUES ({values}) RETURNING id"), columns
    ).scalar_one()


def _expect_violation(db, statement: str, params: dict, constraint: str) -> None:
    # The savepoint (begin_nested) is rolled back when the error passes through it, so the
    # outer test transaction stays usable. pytest.raises must be outside to allow that.
    with pytest.raises(IntegrityError) as error, db.begin_nested():
        db.execute(text(statement), params)
    assert constraint in str(error.value)


def test_migration_specialty_list_matches_app_constants():
    spec = importlib.util.spec_from_file_location("migration_0002", MIGRATION)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    assert set(module.SPECIALTIES) == set(ALL_SPECIALTIES)


def test_unknown_role_is_rejected(db_session):
    _expect_violation(
        db_session,
        "INSERT INTO users (id, email, password_hash, role)"
        " VALUES (gen_random_uuid(), 'a@example.test', 'x', 'admin')",
        {},
        "ck_users_role",
    )


def test_email_must_be_lowercase_and_unique(db_session):
    _insert_user(db_session, email="taken@example.test")

    _expect_violation(
        db_session,
        "INSERT INTO users (id, email, password_hash, role)"
        " VALUES (gen_random_uuid(), 'Upper@example.test', 'x', 'patient')",
        {},
        "ck_users_email_lowercase",
    )
    _expect_violation(
        db_session,
        "INSERT INTO users (id, email, password_hash, role)"
        " VALUES (gen_random_uuid(), 'taken@example.test', 'x', 'patient')",
        {},
        "uq_users_email",
    )


def test_deactivated_state_requires_deactivated_at(db_session):
    _expect_violation(
        db_session,
        "INSERT INTO users (id, email, password_hash, role, account_state)"
        " VALUES (gen_random_uuid(), 'd@example.test', 'x', 'patient', 'deactivated')",
        {},
        "ck_users_deactivated_at_matches_state",
    )


def test_emergency_contact_needs_name_and_phone(db_session):
    user_id = _insert_user(db_session)

    _expect_violation(
        db_session,
        "INSERT INTO patient_profiles (user_id, full_name, emergency_contact_name)"
        " VALUES (:id, 'Test Patient', 'Contact Without Phone')",
        {"id": user_id},
        "ck_patient_profiles_emergency_contact_complete",
    )


def test_provider_profile_completed_flag_cannot_lie(db_session):
    user_id = _insert_user(db_session, role="doctor")

    _expect_violation(
        db_session,
        "INSERT INTO provider_profiles (user_id, full_name, profile_completed)"
        " VALUES (:id, 'Test Doctor', true)",
        {"id": user_id},
        "ck_provider_profiles_profile_completed_matches_fields",
    )


def test_unknown_specialty_is_rejected(db_session):
    user_id = _insert_user(db_session, role="doctor")

    _expect_violation(
        db_session,
        "INSERT INTO provider_profiles (user_id, full_name, specialty)"
        " VALUES (:id, 'Test Doctor', 'astrology')",
        {"id": user_id},
        "ck_provider_profiles_specialty",
    )
