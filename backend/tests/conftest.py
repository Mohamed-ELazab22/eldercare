"""Shared test fixtures.

Tests use the real PostgreSQL database from DATABASE_URL (with all migrations applied),
but every test runs inside one outer transaction that is rolled back at the end. The code
under test may call session.commit(): in "create_savepoint" mode that only releases a
savepoint inside the outer transaction, so nothing a test writes is ever kept.
"""

import itertools
from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from pwdlib import PasswordHash
from pwdlib.hashers.argon2 import Argon2Hasher
from sqlalchemy import delete, func, select, text, update
from sqlalchemy.orm import Session

import app.models  # noqa: F401  (registers every table)
from app.adapters.llm import NoLlm, get_llm
from app.adapters.storage import LocalStorage, get_storage
from app.core import audit, security
from app.core.database import get_db, get_engine
from app.core.rate_limit import limiter
from app.core.scopes import ALL_SCOPES
from app.main import create_app
from app.modules.auth import service as auth_service
from app.modules.auth.models import CONSENT_VERSION, RefreshToken, User
from app.modules.auth.schemas import RegisterRequest
from app.modules.care.models import CareRelationship, ConnectionInvitation, ConsentRecord
from app.modules.medications.models import (
    DoctorMedication,
    MedicationAdherenceLog,
    PersonalReminder,
)
from app.modules.profiles.models import PatientProfile, ProviderProfile
from app.modules.records.models import (
    Allergy,
    Diagnosis,
    MedicalDocument,
    MedicalHistoryEntry,
    VitalSign,
)
from app.modules.safety.models import SafetyCheck, SafetyCheckFinding
from app.modules.scheduling.models import ScheduleVersion
from app.seed_demo import DEMO_EMAIL_DOMAIN

PASSWORD = "test-password-1"
_email_numbers = itertools.count(1)


# The application's real hasher (Argon2 defaults: t=3, m=64 MiB, p=4), kept so that
# test_security.py can check the production setting is unchanged.
APP_PASSWORD_HASH = security._password_hash


@pytest.fixture(scope="session", autouse=True)
def fast_password_hashing():
    """Use a cheap Argon2 setting while tests run (tests only, never the app).

    Every test user gets a hashed password, and the real setting is slow on purpose
    (about 0.1 s and 64 MiB per hash). The cheap one is still Argon2id, so hashing and
    verification behave the same; only the cost is lower.
    """
    security._password_hash = PasswordHash(
        (Argon2Hasher(time_cost=1, memory_cost=1024, parallelism=1),)
    )
    yield
    security._password_hash = APP_PASSWORD_HASH


@pytest.fixture
def db_session():
    connection = get_engine().connect()
    transaction = connection.begin()
    session = Session(
        bind=connection,
        join_transaction_mode="create_savepoint",
        autoflush=False,
        expire_on_commit=False,
    )
    try:
        yield session
    finally:
        session.close()
        transaction.rollback()
        connection.close()


@pytest.fixture(autouse=True)
def audit_session(monkeypatch):
    """Where independently committed writes go during tests (access denials and other
    "write, then fail" cases; see audit.independent_session).

    The app writes them in their own transaction, separate from the request's session.
    In tests that separate transaction runs on a second connection, which is rolled back
    after the test, so the development database keeps no test audit rows. Returns a
    session on that connection for reading what was written. Rows the request wrote are
    not visible here (different connection), and these rows are not visible to db_session.
    """
    connection = get_engine().connect()
    transaction = connection.begin()

    def new_session() -> Session:
        return Session(
            bind=connection,
            join_transaction_mode="create_savepoint",
            autoflush=False,
            expire_on_commit=False,
        )

    monkeypatch.setattr(audit, "independent_session_factory", new_session)
    reader = new_session()
    try:
        yield reader
    finally:
        reader.close()
        transaction.rollback()
        connection.close()


def denials(audit_session, actor_id) -> list[audit.AuditLog]:
    """The access.denied rows written for one user during the current test."""
    return list(
        audit_session.scalars(
            select(audit.AuditLog)
            .where(audit.AuditLog.actor_id == actor_id, audit.AuditLog.action == "access.denied")
            .order_by(audit.AuditLog.created_at)
        )
    )


@pytest.fixture
def storage_root(tmp_path):
    return tmp_path / "files"


@pytest.fixture
def storage(storage_root):
    """Uploaded files go to a temporary folder, never to the developer's STORAGE_DIR."""
    return LocalStorage(storage_root)


@pytest.fixture
def app(db_session, storage):
    application = create_app()
    application.dependency_overrides[get_db] = lambda: db_session
    application.dependency_overrides[get_storage] = lambda: storage
    # No test reaches a real AI provider; tests that need answers use FakeLlm.
    application.dependency_overrides[get_llm] = NoLlm
    return application


@pytest.fixture
def client(app):
    # raise_server_exceptions=False lets us test the 500 error response.
    with TestClient(app, raise_server_exceptions=False) as c:
        yield c


@pytest.fixture(autouse=True)
def reset_rate_limits():
    # Limits are counted in memory per IP; start every test from zero.
    limiter.reset()


@pytest.fixture
def create_user(db_session):
    """Create a user through the service (not HTTP, so rate limits do not interfere).
    Returns the AuthResponse: .user, .access_token, .refresh_token.

    A doctor or physiotherapist is approved (ADR-042) unless approved=False, so tests
    that are not about approval behave as before; the approval tests ask for pending."""

    def _create(
        role: str = "patient",
        email: str | None = None,
        full_name: str = "Test User",
        approved: bool = True,
    ):
        email = email or f"user{next(_email_numbers)}@example.test"
        data = RegisterRequest(
            email=email,
            password=PASSWORD,
            full_name=full_name,
            role=role,
            health_data_consent=True,
            consent_version=CONSENT_VERSION,
            # Required for clinicians at sign-up (ADR-042); a made-up number.
            syndicate_number=None if role == "patient" else "12345",
        )
        session = auth_service.register(db_session, data)
        if role != "patient":
            # Set either way, so AUTO_APPROVE_CLINICIANS in a developer's .env cannot
            # change what a test sees.
            from app.modules.profiles.models import ProviderProfile, VerificationStatus

            profile = db_session.get(ProviderProfile, session.user.id)
            profile.verification_status = (
                VerificationStatus.APPROVED if approved else VerificationStatus.PENDING
            )
            db_session.flush()
        return session

    return _create


def cairo_today() -> date:
    """The patient's today (Cairo), not the machine's: CI runs in UTC.

    Call it inside a test, never in a module-level constant or a `pytest.param`: those
    run when pytest collects the tests, so after midnight they would hold yesterday's
    date (a whole run takes about 20 minutes)."""
    return datetime.now(ZoneInfo("Africa/Cairo")).date()


def auth_header(access_token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {access_token}"}


@pytest.fixture
def make_relationship(db_session):
    """Create a care relationship directly in the database (no invitation), with active
    consents for the given scopes. status="terminated" also revokes those consents, as
    termination does. Later milestones use this to set up access cases."""
    from app.modules.care.models import CareRelationship, ConsentRecord

    def _make(patient_id, doctor_id, scopes=(), status="active", revoked_scopes=()):
        relationship = CareRelationship(patient_id=patient_id, doctor_id=doctor_id)
        if status == "terminated":
            relationship.status = "terminated"
            relationship.terminated_at = func.now()
            relationship.terminated_by_id = patient_id
        db_session.add(relationship)
        db_session.flush()
        for scope in scopes:
            revoked = func.now() if status == "terminated" else None
            db_session.add(
                ConsentRecord(relationship_id=relationship.id, scope=scope, revoked_at=revoked)
            )
        for scope in revoked_scopes:
            db_session.add(
                ConsentRecord(relationship_id=relationship.id, scope=scope, revoked_at=func.now())
            )
        db_session.flush()
        return relationship

    return _make


@pytest.fixture
def create_doctor(create_user, db_session):
    """A doctor whose profile is complete (FR-006), so relationships are allowed."""
    from app.modules.profiles.models import ProviderProfile

    def _create(full_name: str = "Dr. Test", specialty: str = "cardiology"):
        session = create_user(role="doctor", full_name=full_name)
        profile = db_session.get(ProviderProfile, session.user.id)
        profile.specialty = specialty
        profile.demo_institution = "Demo Hospital"
        profile.profile_completed = True
        db_session.flush()
        return session

    return _create


def audit_events(db_session, resource_id=None, action=None, actor_id=None):
    """Audit rows written by the request itself (successful events, same transaction).

    Always filter by something this test created: the table also holds committed rows
    from earlier runs of the real-commit tests (it is append-only)."""
    query = select(audit.AuditLog).order_by(audit.AuditLog.created_at)
    if actor_id is not None:
        query = query.where(audit.AuditLog.actor_id == actor_id)
    if resource_id is not None:
        query = query.where(audit.AuditLog.resource_id == resource_id)
    if action is not None:
        query = query.where(audit.AuditLog.action == action)
    return list(db_session.scalars(query))


@pytest.fixture
def care(client, create_user, create_doctor, make_relationship):
    """One patient and two related doctors, each with all four scopes (M3 tests).

    .patient, .doctor, .other_doctor; .relationship (patient and .doctor); and
    .call(who, method, path, **kwargs), where path is relative to the patient's URL
    unless it starts with /api."""
    patient = create_user(role="patient", full_name="Patient One")
    doctor = create_doctor(full_name="Dr. One")
    other_doctor = create_doctor(full_name="Dr. Two")
    relationship = make_relationship(patient.user.id, doctor.user.id, ALL_SCOPES)
    make_relationship(patient.user.id, other_doctor.user.id, ALL_SCOPES)

    def call(who, method, path, **kwargs):
        url = path if path.startswith("/api") else f"/api/v1/patients/{patient.user.id}{path}"
        return client.request(method, url, headers=auth_header(who.access_token), **kwargs)

    def prescribe_as(who, json):
        return prescribe(client, who, patient.user.id, json)

    return SimpleNamespace(
        patient=patient,
        doctor=doctor,
        other_doctor=other_doctor,
        relationship=relationship,
        call=call,
        prescribe=prescribe_as,
    )


def prescribe(client, doctor, patient_id, body: dict, reason: str = "Reviewed for the test"):
    """Save a doctor medication the M5 way (FR-039): run a safety check for the same
    product or free-text name, decide "proceeded" (with a reason if a Major finding needs
    one), then POST the medication with the check. Returns the last response."""
    base = f"/api/v1/patients/{patient_id}"
    headers = auth_header(doctor.access_token)
    if body.get("catalog_product_id"):
        proposed = {"catalog_product_id": str(body["catalog_product_id"])}
    else:
        proposed = {"entered_name": body.get("entered_name")}
        if body.get("ingredient_ids"):  # ADR-036: confirmed ingredients
            proposed["ingredient_ids"] = body["ingredient_ids"]
            proposed["ingredients_origin"] = "doctor_selected"
    check = client.post(f"{base}/safety-checks", json=proposed, headers=headers)
    if check.status_code != 201:
        return check
    check_id = check.json()["id"]
    decision = {"decision": "proceeded"}
    if check.json()["reason_required"]:
        decision["reason"] = reason
    decided = client.post(
        f"{base}/safety-checks/{check_id}/decision", json=decision, headers=headers
    )
    assert decided.status_code == 200, decided.text
    return client.post(
        f"{base}/medications", json={**body, "safety_check_id": check_id}, headers=headers
    )


DEMO_EMAILS = User.email.like(f"%@{DEMO_EMAIL_DOMAIN}")


@pytest.fixture
def empty_demo(db_session):
    """Remove demo users that may already be seeded in the local database. This happens
    inside the test transaction, so it is rolled back: the real demo users stay.
    After a live demo the local database also holds invitations and relationships of
    these users (M2), their medical records (M3), their medications (M4) and safety
    checks (M5), and after `seed_rehab` referrals, plans and reports (M6) and, later,
    instructions (M7) and notifications (M8); they are removed first because they
    reference the users. Stored files are not touched (rows only, rolled back).

    The M6, M7, M8 and M11 (food) tables are emptied with one TRUNCATE (as dev_reset
    does), because the report tables refuse DELETE (append-only triggers). Inside the
    test transaction this is rolled back too."""
    db_session.execute(delete(ScheduleVersion).where(ScheduleVersion.source_type == "exercise"))
    db_session.execute(
        text(
            "TRUNCATE mind_exercise_results, food_checkin_items, food_checkins, food_settings, "
            "notifications, ai_draft_runs, transcripts, voice_recordings, "
            "instruction_versions, instructions, report_comments, "
            "progress_report_versions, progress_reports, exercise_adherence_logs, "
            "exercise_versions, exercises, rehab_plans, referral_document_shares, referrals"
        )
    )
    demo_ids = select(User.id).where(DEMO_EMAILS)
    demo_relationships = select(CareRelationship.id).where(
        CareRelationship.patient_id.in_(demo_ids) | CareRelationship.doctor_id.in_(demo_ids)
    )
    demo_sources = select(DoctorMedication.id).where(DoctorMedication.patient_id.in_(demo_ids))
    demo_sources = demo_sources.union(
        select(PersonalReminder.id).where(PersonalReminder.patient_id.in_(demo_ids))
    )
    db_session.execute(delete(ScheduleVersion).where(ScheduleVersion.source_id.in_(demo_sources)))
    # Medications and checks refer to each other: unlink first, then delete the checks.
    demo_checks = select(SafetyCheck.id).where(SafetyCheck.patient_id.in_(demo_ids))
    db_session.execute(
        update(DoctorMedication)
        .where(DoctorMedication.patient_id.in_(demo_ids))
        .values(safety_check_id=None)
    )
    db_session.execute(
        delete(SafetyCheckFinding).where(SafetyCheckFinding.check_id.in_(demo_checks))
    )
    db_session.execute(delete(SafetyCheck).where(SafetyCheck.patient_id.in_(demo_ids)))
    for model in (
        MedicationAdherenceLog,
        DoctorMedication,
        PersonalReminder,
        MedicalDocument,
        VitalSign,
        Allergy,
        Diagnosis,
        MedicalHistoryEntry,
    ):
        db_session.execute(delete(model).where(model.patient_id.in_(demo_ids)))
    db_session.execute(
        delete(ConsentRecord).where(ConsentRecord.relationship_id.in_(demo_relationships))
    )
    db_session.execute(delete(CareRelationship).where(CareRelationship.id.in_(demo_relationships)))
    db_session.execute(
        delete(ConnectionInvitation).where(
            ConnectionInvitation.initiator_id.in_(demo_ids)
            | ConnectionInvitation.accepted_by_id.in_(demo_ids)
        )
    )
    for model in (RefreshToken, PatientProfile, ProviderProfile):
        db_session.execute(delete(model).where(model.user_id.in_(demo_ids)))
    db_session.execute(delete(User).where(DEMO_EMAILS))
    return db_session


# --- M5: synthetic catalog --------------------------------------------------------------

FIXTURES = Path(__file__).parent / "fixtures"
SYNTHETIC_DDINTER = FIXTURES / "ddinter_synthetic"
SYNTHETIC_BRANDS = FIXTURES / "brands_synthetic.csv"


@pytest.fixture
def synthetic_catalog(db_session):
    """Import the synthetic DDInter files and brand list (invented names, tests/fixtures)
    inside the test transaction, so it is rolled back afterwards; a real catalog in the
    local database is untouched. Returns .product[code] and .ingredient[name]."""
    from app.modules.safety.importing import import_catalog, import_ddinter
    from app.modules.safety.models import CatalogProduct, Ingredient

    # Real page partners (channel "pages") in a local database would survive the file
    # import and join the synthetic catalog; treat them like the other real ingredients.
    db_session.execute(update(Ingredient).values(ddinter_channel="files"))
    ddinter = import_ddinter(db_session, SYNTHETIC_DDINTER, date(2026, 12, 18))
    brands = import_catalog(db_session, SYNTHETIC_BRANDS)
    names = ("Alphazol", "Amberin", "Betacoag", "Cardiomab", "Cardiolol", "Neurodine", "Dermacil")
    ingredients = {
        row.name: row
        for row in db_session.scalars(select(Ingredient).where(Ingredient.name.in_(names)))
    }
    products = {row.product_code: row for row in db_session.scalars(select(CatalogProduct))}
    generic = {name: products[f"DDI-{row.ddinter_id}"] for name, row in ingredients.items()}
    return SimpleNamespace(
        ddinter=ddinter, brands=brands, product=products, ingredient=ingredients, generic=generic
    )
