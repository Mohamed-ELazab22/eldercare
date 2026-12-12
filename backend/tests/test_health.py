from sqlalchemy.exc import OperationalError

from app import __version__
from app.core.database import get_db


def test_health_ok_with_real_database(client):
    # Uses the real PostgreSQL database from DATABASE_URL.
    response = client.get("/api/v1/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok", "version": __version__}


def test_health_returns_503_when_database_unreachable(app, client):
    class BrokenSession:
        def execute(self, *args, **kwargs):
            raise OperationalError("SELECT 1", {}, Exception("connection refused"))

    app.dependency_overrides[get_db] = lambda: BrokenSession()

    response = client.get("/api/v1/health")

    assert response.status_code == 503
    assert response.json() == {
        "error": {
            "code": "service_unavailable",
            "message": "The database is not reachable.",
            "details": {"database": "unavailable"},
        }
    }
