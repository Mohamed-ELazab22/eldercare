"""Denial audit rows (and other "write, then fail" cases, such as marking an invitation
expired before a 410) are written in their own transaction, independent of the request.

The test with real commits uses the application's real sessions (no test overrides): the
request's session must be rolled back on a denial, while the access.denied row is kept.
The tests with real commits create real users and delete them afterwards. The audit rows cannot be
deleted (the table is append-only); `python -m app.dev_reset` clears them locally.
"""

import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier
from typing import Annotated

import pytest
from fastapi import Depends
from fastapi.testclient import TestClient
from sqlalchemy import select, text, update
from sqlalchemy.orm import Session

from app.adapters.storage import LocalStorage, get_storage
from app.core import audit
from app.core.access import CurrentUser, require_access
from app.core.database import get_db, get_session_factory
from app.core.scopes import Scope
from app.main import create_app
from app.modules.auth import service as auth_service
from app.modules.auth.models import CONSENT_VERSION
from app.modules.auth.schemas import RegisterRequest
from app.modules.care.models import ConnectionInvitation
from app.modules.profiles.models import ProviderProfile
from app.modules.records import documents
from tests.conftest import PASSWORD, auth_header


@pytest.fixture
def real_database(monkeypatch, audit_session):
    """Real sessions and real commits. Yields a function that registers a committed user;
    every user created this way (and what refers to it) is deleted afterwards."""
    # Undo the test redirection from conftest: write denials to the real database.
    monkeypatch.setattr(audit, "independent_session_factory", audit._new_independent_session)
    factory = get_session_factory()
    user_ids: list[uuid.UUID] = []

    def create(role: str, complete_profile: bool = False):
        with factory() as session:
            data = RegisterRequest(
                email=f"m2-real-{uuid.uuid4().hex[:12]}@example.test",
                password=PASSWORD,
                full_name="Real Commit Test",
                role=role,
                health_data_consent=True,
                consent_version=CONSENT_VERSION,
                syndicate_number=None if role == "patient" else "12345",
            )
            response = auth_service.register(session, data)
            user_ids.append(response.user.id)
            if role != "patient":
                # Approved, as in the main create_user fixture (ADR-042).
                session.get(ProviderProfile, response.user.id).verification_status = "approved"
                session.commit()
            if complete_profile:
                profile = session.get(ProviderProfile, response.user.id)
                profile.specialty = "cardiology"
                profile.demo_institution = "Demo Hospital"
                profile.profile_completed = True
                session.commit()
        return response

    yield create

    with factory() as session:
        ids = {"ids": user_ids}
        session.execute(
            text(
                "DELETE FROM consent_records WHERE relationship_id IN (SELECT id FROM"
                " care_relationships WHERE patient_id = ANY(:ids) OR doctor_id = ANY(:ids))"
            ),
            ids,
        )
        for statement in (
            "DELETE FROM medical_documents WHERE patient_id = ANY(:ids)",
            "DELETE FROM care_relationships WHERE patient_id = ANY(:ids) OR doctor_id = ANY(:ids)",
            "DELETE FROM connection_invitations"
            " WHERE initiator_id = ANY(:ids) OR accepted_by_id = ANY(:ids)",
            "DELETE FROM refresh_tokens WHERE user_id = ANY(:ids)",
            "DELETE FROM patient_profiles WHERE user_id = ANY(:ids)",
            "DELETE FROM provider_profiles WHERE user_id = ANY(:ids)",
            "DELETE FROM users WHERE id = ANY(:ids)",
        ):
            session.execute(text(statement), ids)
        session.commit()


def test_denial_is_kept_while_the_pending_change_is_rolled_back(real_database):
    patient = real_database("patient")
    doctor = real_database("doctor")

    app = create_app()

    # Test-only endpoint: changes the doctor's own profile, flushes it (the change is now
    # pending in the request's transaction), then asks for a patient it is not related to.
    @app.post("/test-only/change-then-denied/{patient_id}")
    def change_then_denied(
        patient_id: uuid.UUID, user: CurrentUser, db: Annotated[Session, Depends(get_db)]
    ) -> None:
        db.get(ProviderProfile, user.id).full_name = "Changed Before Denial"
        db.flush()
        require_access(db, user, patient_id, Scope.MEDICAL_RECORDS)

    with TestClient(app) as client:
        response = client.post(
            f"/test-only/change-then-denied/{patient.user.id}",
            headers=auth_header(doctor.access_token),
        )
    assert response.status_code == 403

    # A brand-new session sees only what was really committed.
    with get_session_factory()() as session:
        name = session.scalar(
            select(ProviderProfile.full_name).where(ProviderProfile.user_id == doctor.user.id)
        )
        rows = session.scalars(
            select(audit.AuditLog).where(
                audit.AuditLog.actor_id == doctor.user.id,
                # The sign-up consent event of the fixture is not part of this request.
                audit.AuditLog.action != "account.health_data_consent",
            )
        ).all()

    assert name == "Real Commit Test"  # the pending change was NOT persisted
    assert len(rows) == 1  # the denial WAS persisted
    assert rows[0].action == "access.denied"
    assert rows[0].resource_id == patient.user.id
    assert rows[0].details["reason"] == "no_active_relationship"


def test_expired_status_is_kept_while_the_request_fails_with_410(real_database):
    patient = real_database("patient")
    doctor = real_database("doctor", complete_profile=True)
    factory = get_session_factory()

    with TestClient(create_app()) as client:
        created = client.post(
            "/api/v1/invitations", json={}, headers=auth_header(patient.access_token)
        ).json()
        with factory() as session:
            session.execute(
                update(ConnectionInvitation)
                .where(ConnectionInvitation.id == uuid.UUID(created["id"]))
                .values(expires_at=datetime.now(UTC) - timedelta(minutes=1))
            )
            session.commit()

        response = client.post(
            "/api/v1/invitations/accept",
            json={"code": created["code"]},
            headers=auth_header(doctor.access_token),
        )

    assert response.status_code == 410
    with factory() as session:
        status = session.scalar(
            select(ConnectionInvitation.status).where(
                ConnectionInvitation.id == uuid.UUID(created["id"])
            )
        )
        actions = session.scalars(
            select(audit.AuditLog.action)
            .where(audit.AuditLog.resource_id == uuid.UUID(created["id"]))
            .order_by(audit.AuditLog.created_at)
        ).all()
    assert status == "expired"
    assert actions == ["invitation.created", "invitation.expired"]


def test_two_uploads_at_once_cannot_pass_the_document_limit(real_database, storage, monkeypatch):
    """Real transactions on two connections: the second must wait for the first one's lock
    on the patient's row, then count its document."""
    monkeypatch.setattr(documents, "MAX_DOCUMENTS_PER_PATIENT", 1)
    patient = real_database("patient")
    app = create_app()
    both_ready = Barrier(2)

    class SlowStorage(LocalStorage):
        def save(self, data: bytes) -> str:
            time.sleep(0.5)  # keep the first transaction open while the second one counts
            return super().save(data)

    slow = SlowStorage(storage._root)
    app.dependency_overrides[get_storage] = lambda: slow

    with TestClient(app) as client:

        def upload() -> int:
            both_ready.wait(timeout=10)
            return client.post(
                f"/api/v1/patients/{patient.user.id}/documents",
                data={"title": "Synthetic"},
                files={"file": ("x.pdf", b"%PDF-1.4 synthetic")},
                headers=auth_header(patient.access_token),
            ).status_code

        with ThreadPoolExecutor(2) as pool:
            results = [pool.submit(upload) for _ in range(2)]
            assert sorted(result.result() for result in results) == [201, 409]


def test_independent_session_keeps_nothing_when_its_block_fails(audit_session):
    marker = uuid.uuid4()
    with pytest.raises(RuntimeError), audit.independent_session() as session:
        audit.record(session, actor_id=marker, action="test.event", resource_type="test")
        session.flush()
        raise RuntimeError("fails before the commit")

    assert (
        audit_session.scalars(select(audit.AuditLog).where(audit.AuditLog.actor_id == marker)).all()
        == []
    )


@pytest.mark.parametrize(
    "details",
    [
        {"free_text": "anything"},  # unknown key
        {"reason": "x" * 121},  # too long
        {"reason": 42},  # not text
        {"scopes": ["documents", {"nested": "value"}]},
    ],
)
def test_audit_metadata_is_restricted(db_session, details):
    with pytest.raises(ValueError):
        audit.record(
            db_session, actor_id=None, action="test.event", resource_type="test", details=details
        )
