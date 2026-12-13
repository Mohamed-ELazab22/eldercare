"""Shared test fixtures.

Tests use the real PostgreSQL database from DATABASE_URL (with all migrations applied),
but every test runs inside one outer transaction that is rolled back at the end. The code
under test may call session.commit(): in "create_savepoint" mode that only releases a
savepoint inside the outer transaction, so nothing a test writes is ever kept.
"""

import itertools

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

import app.models  # noqa: F401  (registers every table)
from app.core.database import get_db, get_engine
from app.core.rate_limit import limiter
from app.main import create_app
from app.modules.auth import service as auth_service
from app.modules.auth.schemas import RegisterRequest

PASSWORD = "test-password-1"
_email_numbers = itertools.count(1)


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


@pytest.fixture
def app(db_session):
    application = create_app()
    application.dependency_overrides[get_db] = lambda: db_session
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
    Returns the AuthResponse: .user, .access_token, .refresh_token."""

    def _create(role: str = "patient", email: str | None = None, full_name: str = "Test User"):
        email = email or f"user{next(_email_numbers)}@example.test"
        data = RegisterRequest(email=email, password=PASSWORD, full_name=full_name, role=role)
        return auth_service.register(db_session, data)

    return _create


def auth_header(access_token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {access_token}"}
