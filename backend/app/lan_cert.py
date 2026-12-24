"""Certificates for HTTPS on the local network (M9; ADR-032).

The demo server runs on a laptop and the phone reaches it over Wi-Fi by IP address. A
public certificate authority cannot certify a private IP address, so the project makes
its own small one:

    python -m app.lan_cert ca --dir D:\\ElderCare-Data\\tls
        Once. Makes ca.key (the private key: keep it on this laptop, never share or
        commit it) and ca.crt (public: the release app is built to trust only this).

    python -m app.lan_cert server --dir D:\\ElderCare-Data\\tls
        Makes server.key and server.crt for this laptop's current IP addresses (plus
        127.0.0.1 and 10.0.2.2, the address the Android emulator uses for the laptop),
        signed by ca.key. --ip adds other addresses. When the laptop's address changes,
        run it again and rebuild the app with the new address; the CA stays the same.
        The laptop's own Windows Mobile Hotspot always has the address 192.168.137.1,
        which keeps the address stable on demo day.

uvicorn then serves HTTPS with --ssl-keyfile server.key --ssl-certfile server.crt (see
README). The folder must be outside the repository. The keys are written by `openssl`
(it comes with Git for Windows; give its path with --openssl when it is not on PATH).
"""

import argparse
import ipaddress
import shutil
import socket
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path

from app.core.config import REPO_ROOT

CA_DAYS = 825
SERVER_DAYS = 397  # the longest validity phones accept for a server certificate
ALWAYS = ("127.0.0.1", "10.0.2.2")
GIT_OPENSSL = Path(r"C:\Program Files\Git\mingw64\bin\openssl.exe")


class CertError(Exception):
    pass


def find_openssl(given: str | None) -> str:
    if given:
        if Path(given).exists():
            return given
        raise CertError(f"openssl was not found at {given}.")
    found = shutil.which("openssl")
    if found:
        return found
    if GIT_OPENSSL.exists():
        return str(GIT_OPENSSL)
    raise CertError("openssl is not on PATH; give its path with --openssl.")


def check_folder(folder: Path) -> Path:
    resolved = folder.resolve()
    if resolved.is_relative_to(REPO_ROOT):
        raise CertError("The certificate folder must be outside the repository.")
    return resolved


def local_addresses() -> list[str]:
    """This computer's IPv4 addresses on its networks (no packet is sent)."""
    found: set[str] = set()
    try:
        found.update(socket.gethostbyname_ex(socket.gethostname())[2])
    except OSError:
        pass
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            # connect() on UDP only picks the outgoing interface.
            probe.connect(("192.0.2.1", 9))
            found.add(probe.getsockname()[0])
    except OSError:
        pass
    return sorted(a for a in found if not ipaddress.ip_address(a).is_loopback)


def server_addresses(extra: Sequence[str], detected: Sequence[str]) -> list[str]:
    addresses: list[str] = []
    for address in [*detected, *extra, *ALWAYS]:
        try:
            ipaddress.ip_address(address)
        except ValueError as error:
            raise CertError(f"{address} is not an IP address.") from error
        if address not in addresses:
            addresses.append(address)
    return addresses


def ca_commands(openssl: str, folder: Path) -> list[list[str]]:
    return [
        [openssl, "req", "-x509", "-newkey", "rsa:2048", "-sha256", "-nodes",
         "-days", str(CA_DAYS),
         "-keyout", str(folder / "ca.key"), "-out", str(folder / "ca.crt"),
         "-subj", "/CN=ElderCare demo LAN CA",
         "-addext", "basicConstraints=critical,CA:TRUE,pathlen:0",
         "-addext", "keyUsage=critical,keyCertSign,cRLSign"],
    ]  # fmt: skip


def extensions(addresses: Sequence[str]) -> str:
    names = ",".join([f"IP:{a}" for a in addresses] + ["DNS:localhost"])
    return (
        "basicConstraints=critical,CA:FALSE\n"
        "keyUsage=critical,digitalSignature,keyEncipherment\n"
        "extendedKeyUsage=serverAuth\n"
        f"subjectAltName={names}\n"
    )


def server_commands(openssl: str, folder: Path) -> list[list[str]]:
    return [
        [openssl, "req", "-newkey", "rsa:2048", "-sha256", "-nodes",
         "-keyout", str(folder / "server.key"), "-out", str(folder / "server.csr"),
         "-subj", "/CN=ElderCare demo server"],
        [openssl, "x509", "-req", "-sha256", "-days", str(SERVER_DAYS),
         "-in", str(folder / "server.csr"),
         "-CA", str(folder / "ca.crt"), "-CAkey", str(folder / "ca.key"),
         "-CAcreateserial", "-extfile", str(folder / "server.ext"),
         "-out", str(folder / "server.crt")],
    ]  # fmt: skip


def _run(commands: list[list[str]]) -> None:
    for command in commands:
        result = subprocess.run(command, capture_output=True, text=True)
        if result.returncode != 0:
            raise CertError(f"openssl {command[1]} failed:\n{result.stderr.strip()}")


def make_ca(folder: Path, openssl: str) -> None:
    folder = check_folder(folder)
    if (folder / "ca.key").exists():
        raise CertError(
            f"{folder / 'ca.key'} already exists. A new CA would need a new app build; "
            "delete the folder yourself only if that is what you want."
        )
    folder.mkdir(parents=True, exist_ok=True)
    _run(ca_commands(openssl, folder))


def make_server(folder: Path, openssl: str, addresses: Sequence[str]) -> None:
    folder = check_folder(folder)
    if not (folder / "ca.key").exists():
        raise CertError(f"No CA in {folder}; run the 'ca' command first.")
    (folder / "server.ext").write_text(extensions(addresses), encoding="ascii")
    _run(server_commands(openssl, folder))
    (folder / "server.csr").unlink(missing_ok=True)


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m app.lan_cert", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("ca", "server"):
        command = commands.add_parser(name)
        command.add_argument("--dir", type=Path, required=True)
        command.add_argument("--openssl")
        if name == "server":
            command.add_argument("--ip", action="append", default=[])
    options = parser.parse_args(argv)
    try:
        openssl = find_openssl(options.openssl)
        if options.command == "ca":
            make_ca(options.dir, openssl)
            print(f"CA written to {options.dir.resolve()}: keep ca.key private.")
            return
        addresses = server_addresses(options.ip, local_addresses())
        make_server(options.dir, openssl, addresses)
    except CertError as error:
        sys.exit(str(error))
    print(f"Server certificate written for: {', '.join(addresses)}")
    print("The phone uses https://<one of these addresses>:8443/api/v1")


if __name__ == "__main__":
    main()
