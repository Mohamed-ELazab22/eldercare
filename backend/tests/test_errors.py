"""Every error must use the standard format { "error": { code, message, details } }."""

from pydantic import BaseModel


def assert_error_shape(body: dict, code: str) -> None:
    assert set(body) == {"error"}
    assert set(body["error"]) == {"code", "message", "details"}
    assert body["error"]["code"] == code
    assert isinstance(body["error"]["message"], str)
    assert isinstance(body["error"]["details"], dict)


def test_unknown_route_returns_standard_404(client):
    response = client.get("/api/v1/does-not-exist")

    assert response.status_code == 404
    assert_error_shape(response.json(), "not_found")


def test_wrong_method_returns_standard_405(client):
    response = client.post("/api/v1/health")

    assert response.status_code == 405
    assert_error_shape(response.json(), "method_not_allowed")


def test_validation_error_does_not_echo_submitted_values(app, client):
    class Payload(BaseModel):
        age: int

    @app.post("/test-validation")
    def _endpoint(payload: Payload) -> dict:
        return {}

    response = client.post("/test-validation", json={"age": "secret-value"})

    assert response.status_code == 422
    body = response.json()
    assert_error_shape(body, "validation_error")
    assert body["error"]["details"]["errors"][0]["loc"] == ["body", "age"]
    assert "secret-value" not in response.text


def test_unhandled_exception_returns_standard_500_without_internal_message(app, client):
    @app.get("/test-crash")
    def _endpoint() -> dict:
        raise RuntimeError("internal detail that must not leak")

    response = client.get("/test-crash")

    assert response.status_code == 500
    assert_error_shape(response.json(), "internal_error")
    assert "internal detail" not in response.text
