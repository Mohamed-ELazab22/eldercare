"""The DDInter 2.0 page fetch (ADR-035) on a fake transport: pacing, caching, paging,
stopping on the first error. No test reaches the network."""

import json

import pytest

from app.modules.safety import ddinter_pages as pages
from app.modules.safety.ddinter_pages import FetchError, Pacer, fetch_drugs, write_manifest

PAGE = b"<script>data: {csrfmiddlewaretoken: 'tok123',}</script>"


class FakeTransport:
    def __init__(self, totals=None, fail_on=None, bad_on=None):
        self.calls: list[tuple[str, str, dict | None]] = []
        self.totals = totals or {}  # endpoint -> recordsTotal
        self.fail_on, self.bad_on = fail_on, bad_on

    def get(self, url):
        self.calls.append(("GET", url, None))
        return PAGE

    def post(self, url, form, referer):
        self.calls.append(("POST", url, form))
        if self.fail_on and self.fail_on in url:
            raise FetchError(f"HTTP 429 for {url}")
        if self.bad_on and self.bad_on in url:
            return b"<html>busy</html>"
        endpoint = url.split("/server/")[1].split("/")[0]
        total = self.totals.get(endpoint, 1)
        start = form["start"]
        rows = [{"n": i} for i in range(start, min(start + form["length"], total))]
        body = {"draw": form["draw"], "recordsTotal": total, "recordsFiltered": total}
        return json.dumps({**body, "data": rows}).encode()


class FakeClock:
    def __init__(self):
        self.now, self.sleeps = 0.0, []

    def clock(self):
        return self.now

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.now += seconds


def pacer(clock: FakeClock) -> Pacer:
    return Pacer(gap=10.0, clock=clock.clock, sleep=clock.sleep)


def run(tmp_path, transport, ids=("DDInter1",), clock=None):
    return fetch_drugs(
        list(ids), tmp_path, transport, pacer(clock or FakeClock()), log=lambda _: None
    )


def test_each_drug_needs_its_page_and_four_tables(tmp_path):
    transport = FakeTransport()
    report = run(tmp_path, transport)
    assert report.requests == 5
    assert [c[0] for c in transport.calls] == ["GET", "POST", "POST", "POST", "POST"]
    endpoints = [c[1].split("/server/")[1] for c in transport.calls]
    assert endpoints == [
        "drug-detail/DDInter1/",
        "interact-with/DDInter1/",
        "interact-with-food/DDInter1/",
        "interact-with-dis/DDInter1/",
        "interact-with-multi/DDInter1/",
    ]
    # the page's form token is sent with every table request
    assert all(c[2]["csrfmiddlewaretoken"] == "tok123" for c in transport.calls[1:])
    assert (tmp_path / "DDInter1" / "drug_drug_p0.json").is_file()
    assert (tmp_path / "DDInter1" / "page.html").read_bytes() == PAGE


def test_requests_are_at_least_ten_seconds_apart(tmp_path):
    clock = FakeClock()
    run(tmp_path, FakeTransport(), ids=("DDInter1", "DDInter2"), clock=clock)
    # 10 requests: no wait before the first, a full 10 s gap before each of the others
    assert clock.sleeps == [10.0] * 9


def test_a_cached_answer_is_never_fetched_again(tmp_path):
    run(tmp_path, FakeTransport())
    again = FakeTransport()
    report = run(tmp_path, again)
    assert again.calls == []
    assert (report.requests, report.from_cache) == (0, 5)


def test_long_tables_are_fetched_in_pages_of_1000(tmp_path):
    transport = FakeTransport(totals={"interact-with": 2345})
    report = run(tmp_path, transport)
    starts = [c[2]["start"] for c in transport.calls if "interact-with/" in c[1]]
    assert starts == [0, 1000, 2000]
    assert report.requests == 7
    assert (tmp_path / "DDInter1" / "drug_drug_p2.json").is_file()


def test_the_first_error_stops_the_run_without_retrying(tmp_path):
    transport = FakeTransport(fail_on="interact-with-food")
    with pytest.raises(FetchError, match="HTTP 429"):
        run(tmp_path, transport, ids=("DDInter1", "DDInter2"))
    food_calls = [c for c in transport.calls if "interact-with-food" in c[1]]
    assert len(food_calls) == 1  # asked once, not retried
    assert not any("DDInter2" in c[1] for c in transport.calls)  # nothing after the stop
    # what came before the error is kept, so a later run carries on from there
    assert (tmp_path / "DDInter1" / "drug_drug_p0.json").is_file()
    assert not (tmp_path / "DDInter1" / "food_p0.json").exists()


def test_an_unexpected_answer_stops_the_run_and_is_not_cached(tmp_path):
    with pytest.raises(FetchError, match="not JSON"):
        run(tmp_path, FakeTransport(bad_on="interact-with-dis"))
    assert not (tmp_path / "DDInter1" / "disease_p0.json").exists()
    assert not list(tmp_path.rglob("*.part"))


def test_only_ddinter_ids_are_fetched(tmp_path):
    transport = FakeTransport()
    with pytest.raises(FetchError, match="Not a DDInter id"):
        run(tmp_path, transport, ids=("DDInter1", "../etc"))
    assert transport.calls == []


def test_a_page_without_a_form_token_stops_the_run(tmp_path):
    transport = FakeTransport()
    transport.get = lambda url: b"<html>changed</html>"
    with pytest.raises(FetchError, match="no form token"):
        run(tmp_path, transport)


def test_the_user_agent_names_the_project_and_no_person():
    assert "non-commercial academic project" in pages.USER_AGENT
    assert "github.com/Mohamed-ELazab22/eldercare" in pages.USER_AGENT
    assert "@" not in pages.USER_AGENT
    assert pages.REQUEST_GAP_SECONDS >= 10


def test_the_manifest_lists_every_file_with_a_checksum(tmp_path):
    run(tmp_path, FakeTransport())
    manifest = json.loads(write_manifest(tmp_path, ["DDInter1"], "2026-12-28").read_text())
    assert manifest["fetched_on"] == "2026-12-28"
    assert manifest["user_agent"] == pages.USER_AGENT
    assert sorted(manifest["files"]) == [
        "DDInter1/disease_p0.json",
        "DDInter1/drug_drug_p0.json",
        "DDInter1/duplication_p0.json",
        "DDInter1/food_p0.json",
        "DDInter1/page.html",
    ]
    assert all(len(v) == 64 for v in manifest["files"].values())
