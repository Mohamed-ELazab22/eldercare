import pytest
from fastapi.testclient import TestClient

from app.main import create_app


@pytest.fixture
def app():
    return create_app()


@pytest.fixture
def client(app):
    # raise_server_exceptions=False lets us test the 500 error response.
    with TestClient(app, raise_server_exceptions=False) as c:
        yield c
