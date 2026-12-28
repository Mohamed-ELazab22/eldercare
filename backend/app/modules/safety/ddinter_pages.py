"""Fetching DDInter 2.0's drug pages for the catalog's ingredients (M10, ADR-035).

DDInter has no bulk file for drug-food, drug-disease or duplication data, nor for most
cardiovascular and nervous-system drug pairs; each drug's page on the website lists
them. A drug page (`/server/drug-detail/<id>/`) loads four tables from the site with one
POST each (DataTables "server side" requests):

    /server/interact-with/<id>/        drug-drug   (level 0-3 as a number)
    /server/interact-with-food/<id>/   drug-food   (level "0"-"3" as text)
    /server/interact-with-dis/<id>/    drug-disease (level "0"-"3" as text)
    /server/interact-with-multi/<id>/  duplication with combination products (no level)

Each answer is JSON: {"draw", "recordsTotal", "recordsFiltered", "data": [rows]}.

Rules from ADR-035, all enforced here:
- one request at a time, never in parallel, and at least REQUEST_GAP_SECONDS between
  any two requests;
- a user agent that names the project as a non-commercial academic project, with the
  repository as the contact point;
- every answer is saved in the cache folder (outside the repository, never committed)
  and a cached answer is never fetched again;
- the first error (HTTP error, refusal, 429, timeout, unexpected answer) stops the run,
  with no retry loop.
The network is reached only through a `Transport`, so tests use a fake one and CI never
calls DDInter.
"""

import hashlib
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol

BASE_URL = "https://ddinter2.scbdd.com"
USER_AGENT = (
    "ElderCare-academic/1.0 (non-commercial academic project; "
    "contact: https://github.com/Mohamed-ELazab22/eldercare)"
)
REQUEST_GAP_SECONDS = 10.0
TIMEOUT_SECONDS = 30
PAGE_LENGTH = 1000  # rows asked per request; the site answers up to this many at once

# table name in the cache -> endpoint
TABLES = {
    "drug_drug": "interact-with",
    "food": "interact-with-food",
    "disease": "interact-with-dis",
    "duplication": "interact-with-multi",
}
DDINTER_ID = re.compile(r"^DDInter\d{1,6}$")
_TOKEN = re.compile(r"csrfmiddlewaretoken: '([A-Za-z0-9]+)'")


class FetchError(Exception):
    """The run stopped; the message says where. Nothing is retried."""


class Transport(Protocol):
    def get(self, url: str) -> bytes: ...

    def post(self, url: str, form: dict[str, str | int], referer: str) -> bytes: ...


class UrllibTransport:
    """The real network, with the ADR-035 user agent. Any HTTP error raises FetchError."""

    def _open(self, request: urllib.request.Request) -> bytes:
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
                return response.read()
        except urllib.error.HTTPError as error:
            raise FetchError(f"HTTP {error.code} for {request.full_url}") from None
        except (urllib.error.URLError, TimeoutError) as error:
            raise FetchError(f"{request.full_url}: {error}") from None

    def get(self, url: str) -> bytes:
        return self._open(urllib.request.Request(url, headers={"User-Agent": USER_AGENT}))

    def post(self, url: str, form: dict[str, str | int], referer: str) -> bytes:
        headers = {
            "User-Agent": USER_AGENT,
            "Referer": referer,
            "X-Requested-With": "XMLHttpRequest",
        }
        data = urllib.parse.urlencode(form).encode()
        return self._open(urllib.request.Request(url, data=data, headers=headers))


class Pacer:
    """Makes sure at least `gap` seconds pass between two requests."""

    def __init__(
        self,
        gap: float = REQUEST_GAP_SECONDS,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self.gap, self.clock, self.sleep = gap, clock, sleep
        self.last: float | None = None

    def wait(self) -> None:
        if self.last is not None:
            remaining = self.gap - (self.clock() - self.last)
            if remaining > 0:
                self.sleep(remaining)
        self.last = self.clock()


@dataclass
class FetchReport:
    requests: int = 0
    from_cache: int = 0
    drugs_done: list[str] = field(default_factory=list)


def cache_path(folder: Path, drug_id: str, table: str, page: int = 0) -> Path:
    return folder / drug_id / f"{table}_p{page}.json"


def page_path(folder: Path, drug_id: str) -> Path:
    return folder / drug_id / "page.html"


def fetch_drugs(
    drug_ids: list[str],
    folder: Path,
    transport: Transport,
    pacer: Pacer | None = None,
    log: Callable[[str], None] = print,
) -> FetchReport:
    """Fetch the page and four tables of each drug into `folder` (one folder per fetch
    date). Answers already in the folder are not fetched again."""
    pacer = pacer or Pacer()
    report = FetchReport()
    for drug_id in drug_ids:
        if not DDINTER_ID.match(drug_id):
            raise FetchError(f"Not a DDInter id: {drug_id!r}")
    for drug_id in drug_ids:
        page_url = f"{BASE_URL}/server/drug-detail/{drug_id}/"
        page_file = page_path(folder, drug_id)
        if page_file.is_file():
            report.from_cache += 1
        else:
            pacer.wait()
            report.requests += 1
            _save(page_file, transport.get(page_url))
        match = _TOKEN.search(page_file.read_text(encoding="utf-8", errors="replace"))
        if match is None:
            raise FetchError(f"{drug_id}: the drug page has no form token (page changed?)")
        token = match.group(1)

        for table, endpoint in TABLES.items():
            page = 0
            while True:
                target = cache_path(folder, drug_id, table, page)
                where = f"{drug_id} {table} page {page}"
                if target.is_file():
                    report.from_cache += 1
                    answer = _check_answer(target.read_bytes(), where)
                else:
                    pacer.wait()
                    report.requests += 1
                    form = {
                        "draw": page + 1,
                        "start": page * PAGE_LENGTH,
                        "length": PAGE_LENGTH,
                        "severity": "",
                        "mechanism": "",
                        "csrfmiddlewaretoken": token,
                    }
                    body = transport.post(
                        f"{BASE_URL}/server/{endpoint}/{drug_id}/", form, page_url
                    )
                    answer = _check_answer(body, where)  # a bad answer is never cached
                    _save(target, body)
                if (page + 1) * PAGE_LENGTH >= answer["recordsTotal"]:
                    break
                page += 1
        report.drugs_done.append(drug_id)
        log(f"{drug_id}: done ({report.requests} requests so far)")
    return report


def _check_answer(body: bytes, where: str) -> dict:
    try:
        answer = json.loads(body)
    except ValueError:
        raise FetchError(f"{where}: the answer is not JSON") from None
    if not isinstance(answer, dict) or not isinstance(answer.get("data"), list):
        raise FetchError(f"{where}: unexpected answer (no data list)")
    if not isinstance(answer.get("recordsTotal"), int):
        raise FetchError(f"{where}: unexpected answer (no recordsTotal)")
    return answer


def _save(path: Path, body: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".part")
    temporary.write_bytes(body)
    temporary.replace(path)  # a half-written file never looks cached


def write_manifest(folder: Path, drug_ids: list[str], fetched_on: str) -> Path:
    """Record what the cache holds: fetch date, user agent, and a checksum per file."""
    files = sorted(p for p in folder.rglob("*") if p.is_file() and p.name != "MANIFEST.json")
    manifest = {
        "source": "DDInter 2.0 drug pages",
        "base_url": BASE_URL,
        "fetched_on": fetched_on,
        "written_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "user_agent": USER_AGENT,
        "request_gap_seconds": REQUEST_GAP_SECONDS,
        "drugs": drug_ids,
        "files": {
            p.relative_to(folder).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in files
        },
        "licence": "CC BY-NC-SA 4.0; academic, non-commercial use; never committed (ADR-035)",
    }
    path = folder / "MANIFEST.json"
    path.write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    return path
