"""Shared test fixtures.

Tests use the real PostgreSQL database from DATABASE_URL (with all migrations applied),
but every test runs inside one outer transaction that is rolled back at the end. The code
under test may call session.commit(): in "create_savepoint" mode that only releases a
savepoint inside the outer transaction, so nothing a test writes is ever kept.
"""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

import app.models  # noqa: F401  (registers every table)
from app.core.database import get_db, get_engine
from app.main import create_app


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
