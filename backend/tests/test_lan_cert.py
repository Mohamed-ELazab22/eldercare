"""Certificates for HTTPS on the local network (M9): addresses, refusals, and a real
TLS handshake with certificates made by openssl."""

import socket
import ssl
import threading

import pytest

from app import lan_cert
from app.core.config import REPO_ROOT


def test_addresses_keep_order_drop_duplicates_and_always_include_the_emulator():
    assert lan_cert.server_addresses(["192.168.1.20"], ["192.168.1.20", "10.0.0.5"]) == [
        "192.168.1.20",
        "10.0.0.5",
        "127.0.0.1",
        "10.0.2.2",
    ]


def test_a_name_is_not_an_address():
    with pytest.raises(lan_cert.CertError, match="not an IP address"):
        lan_cert.server_addresses(["laptop.local"], [])


def test_extensions_name_every_address_and_are_not_a_ca():
    text = lan_cert.extensions(["192.168.1.20", "127.0.0.1"])
    assert "subjectAltName=IP:192.168.1.20,IP:127.0.0.1,DNS:localhost" in text
    assert "CA:FALSE" in text
    assert "extendedKeyUsage=serverAuth" in text


def test_the_folder_must_be_outside_the_repository():
    with pytest.raises(lan_cert.CertError, match="outside the repository"):
        lan_cert.make_ca(REPO_ROOT / "tls", "openssl")


def test_an_existing_ca_is_never_replaced(tmp_path):
    (tmp_path / "ca.key").write_text("existing")
    with pytest.raises(lan_cert.CertError, match="already exists"):
        lan_cert.make_ca(tmp_path, "openssl")
    assert (tmp_path / "ca.key").read_text() == "existing"


def test_server_needs_the_ca_first(tmp_path):
    with pytest.raises(lan_cert.CertError, match="run the 'ca' command first"):
        lan_cert.make_server(tmp_path, "openssl", ["127.0.0.1"])


def _openssl() -> str | None:
    try:
        return lan_cert.find_openssl(None)
    except lan_cert.CertError:
        return None


@pytest.mark.skipif(_openssl() is None, reason="openssl is not installed")
def test_a_client_trusting_only_the_ca_accepts_the_server_by_ip(tmp_path):
    openssl = _openssl()
    lan_cert.make_ca(tmp_path, openssl)
    lan_cert.make_server(tmp_path, openssl, ["127.0.0.1"])
    assert not (tmp_path / "server.csr").exists()

    server_context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server_context.load_cert_chain(tmp_path / "server.crt", tmp_path / "server.key")
    listener = socket.create_server(("127.0.0.1", 0))
    port = listener.getsockname()[1]

    def serve():
        connection, _ = listener.accept()
        with server_context.wrap_socket(connection, server_side=True) as tls:
            tls.sendall(b"ok")

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    client_context = ssl.create_default_context(cafile=tmp_path / "ca.crt")
    with socket.create_connection(("127.0.0.1", port), timeout=5) as raw:
        with client_context.wrap_socket(raw, server_hostname="127.0.0.1") as tls:
            assert tls.recv(2) == b"ok"
    thread.join(timeout=5)
    listener.close()


@pytest.mark.skipif(_openssl() is None, reason="openssl is not installed")
def test_a_client_refuses_an_address_the_certificate_does_not_name(tmp_path):
    openssl = _openssl()
    lan_cert.make_ca(tmp_path, openssl)
    lan_cert.make_server(tmp_path, openssl, ["127.0.0.1"])
    client_context = ssl.create_default_context(cafile=tmp_path / "ca.crt")
    server_context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server_context.load_cert_chain(tmp_path / "server.crt", tmp_path / "server.key")
    listener = socket.create_server(("127.0.0.1", 0))
    port = listener.getsockname()[1]

    def serve():
        connection, _ = listener.accept()
        try:
            server_context.wrap_socket(connection, server_side=True).close()
        except (ssl.SSLError, OSError):
            pass

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    with socket.create_connection(("127.0.0.1", port), timeout=5) as raw:
        with pytest.raises(ssl.SSLCertVerificationError):
            client_context.wrap_socket(raw, server_hostname="192.168.77.77")
    thread.join(timeout=5)
    listener.close()


def test_openssl_path_must_exist(tmp_path):
    with pytest.raises(lan_cert.CertError, match="not found"):
        lan_cert.find_openssl(str(tmp_path / "missing.exe"))
