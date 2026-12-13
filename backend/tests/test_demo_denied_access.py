"""python -m app.demo_denied_access: the M2 demo of a denied request.

The tests send the requests to the in-process app (TestClient) instead of a running
server, so nothing outside the test transaction is touched."""

from contextlib import nullcontext
from types import SimpleNamespace

import pytest
from pydantic import SecretStr

from app import demo_denied_access as demo
from tests.conftest import PASSWORD, denials


@pytest.fixture
def send(client):
    """The same contract as demo.http_sender, through the TestClient."""

    def _send(method, path, body, token):
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        response = client.request(method, "/api/v1" + path, json=body, headers=headers)
        return response.status_code, response.json()

    return _send


@pytest.mark.parametrize(
    ("environment", "url", "password", "refused_because"),
    [
        ("production", demo.DEFAULT_BASE_URL, "pw", "production"),
        ("development", "http://api.example.com:8000/api/v1", "pw", "api.example.com"),
        ("development", demo.DEFAULT_BASE_URL, "", "SEED_DEMO_PASSWORD"),
    ],
)
def test_refuses_unless_local_non_production_with_password(
    environment, url, password, refused_because
):
    assert refused_because in demo.refusal_reason(environment, url, password)


@pytest.mark.parametrize("host", ["localhost", "127.0.0.1"])
def test_allowed_against_a_local_server(host):
    url = f"http://{host}:8000/api/v1"
    assert demo.refusal_reason("development", url, "pw") is None


def test_unrelated_doctor_is_denied_and_audited(send, create_user, create_doctor, audit_session):
    patient = create_user(role="patient")
    doctor = create_doctor()

    outcome = demo.run(send, patient.user.email, doctor.user.email, PASSWORD)

    assert outcome.status == 403
    assert outcome.error_code == "forbidden"
    assert outcome.patient_id == str(patient.user.id)
    [row] = denials(audit_session, doctor.user.id)
    assert row.details["reason"] == "no_active_relationship"
    assert "access.denied" in demo.audit_tail.latest_lines(audit_session, 1)[0]


def test_related_doctor_gets_the_profile(send, create_user, create_doctor, make_relationship):
    patient = create_user(role="patient")
    doctor = create_doctor()
    make_relationship(patient.user.id, doctor.user.id)

    outcome = demo.run(send, patient.user.email, doctor.user.email, PASSWORD)

    assert (outcome.status, outcome.error_code) == (200, None)


def test_failed_login_stops_the_demo(send, create_user, create_doctor):
    patient = create_user(role="patient")
    with pytest.raises(demo.DemoError, match="Login as"):
        demo.run(send, patient.user.email, create_doctor().user.email, "wrong-password-1")


def test_unreachable_server_gives_a_clear_message():
    send = demo.http_sender("http://127.0.0.1:9/api/v1")  # nothing listens on port 9
    with pytest.raises(demo.DemoError, match="Start the server"):
        send("POST", "/auth/login", {"email": "x@example.test", "password": "x"}, None)


def _settings(environment="development"):
    return SimpleNamespace(environment=environment, seed_demo_password=SecretStr(PASSWORD))


def test_command_prints_status_and_audit_but_never_the_password(
    monkeypatch, capsys, send, create_user, create_doctor, audit_session
):
    patient = create_user(role="patient")
    doctor = create_doctor()
    monkeypatch.setattr(demo, "get_settings", _settings)
    monkeypatch.setattr(demo, "http_sender", lambda base_url: send)
    monkeypatch.setattr(demo, "get_session_factory", lambda: lambda: nullcontext(audit_session))

    demo.main(["--patient", patient.user.email, "--doctor", doctor.user.email, "-n", "3"])

    out = capsys.readouterr().out
    assert "Status: 403   Error code: forbidden" in out
    assert "access.denied" in out
    assert PASSWORD not in out


def test_command_refuses_in_production(monkeypatch):
    monkeypatch.setattr(demo, "get_settings", lambda: _settings("production"))
    with pytest.raises(SystemExit) as exit_info:
        demo.main([])
    assert "production" in str(exit_info.value.code)
