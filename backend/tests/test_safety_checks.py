"""Medication Safety Check through the API (FR-039, FR-041–FR-046; M5 points A, B, I, J).

Uses the synthetic catalog (tests/fixtures): Alphazol + Cardiomab is Major, Amberin +
Cardiolol has no level (Unknown), Cardiomab + Cardiolol is not in the data and neither
side is covered, Alphazol + Amberin is covered by Alphazol's full list (no interaction).
"""

from datetime import timedelta
from types import SimpleNamespace

import pytest

from app.adapters import llm as llm_module
from app.adapters.llm import PROMPT_VERSION, FakeLlm, NoLlm, get_warning_llm
from app.core import clock
from app.modules.safety.models import SafetyCheck
from tests.conftest import audit_events, auth_header, cairo_today, denials


def schedule() -> dict:
    """08:00 from the patient's today, built when the test runs (see cairo_today)."""
    return {"kind": "fixed_times", "times": ["08:00"], "start_date": cairo_today().isoformat()}


CHECKS = "/safety-checks"


@pytest.fixture
def cat(synthetic_catalog):
    return synthetic_catalog


def product_id(cat, code: str) -> str:
    return str(cat.product[code].id)


def generic_id(cat, name: str) -> str:
    return str(cat.generic[name].id)


def medication(product: str | None = None, name: str | None = None) -> dict:
    body = {"dosage": "1 tablet", "schedule": schedule()}
    if product:
        body["catalog_product_id"] = product
    if name:
        body["entered_name"] = name
    return body


def run(care, who, **body):
    return care.call(who, "POST", CHECKS, json=body)


def decide(care, who, check_id, **body):
    return care.call(who, "POST", f"{CHECKS}/{check_id}/decision", json=body)


def proceeded_check(care, who, **body) -> str:
    check = run(care, who, **body)
    assert check.status_code == 201, check.text
    reason = {"reason": "Reviewed"} if check.json()["reason_required"] else {}
    assert decide(care, who, check.json()["id"], decision="proceeded", **reason).status_code == 200
    return check.json()["id"]


def save(care, who, check_id, body):
    return care.call(who, "POST", "/medications", json={**body, "safety_check_id": check_id})


def reminder(care, shared: bool, product: str | None = None, name="Herbal tea"):
    body = {"medication_name": name, "schedule": schedule(), "shared_with_doctors": shared}
    if product:
        body["catalog_product_id"] = product
    response = care.call(care.patient, "POST", "/api/v1/personal-reminders", json=body)
    assert response.status_code == 201, response.text
    return response.json()


# --- findings, gaps and status ----------------------------------------------------------


def test_major_interaction_with_another_doctors_medication_needs_a_reason(care, cat, db_session):
    existing = care.prescribe(care.other_doctor, medication(product_id(cat, "EG-903")))
    assert existing.status_code == 201, existing.text

    check = run(care, care.doctor, catalog_product_id=product_id(cat, "EG-901"))

    assert check.status_code == 201, check.text
    body = check.json()
    assert body["status"] == "findings"
    assert body["reason_required"] is True
    assert body["has_coverage_gaps"] is False
    [finding] = body["findings"]
    assert finding["finding_type"] == "interaction"
    assert finding["severity"] == "major"
    assert (finding["proposed_ingredient"], finding["existing_ingredient"]) == (
        "Alphazol",
        "Cardiomab",
    )
    assert finding["source"] == "ddinter"
    assert finding["existing_medication"]["prescriber"] == "Dr. Two"
    assert finding["source_version"] == body["source_versions"]["ddinter_downloads"]
    assert body["proposed"]["product_code"] == "EG-901"
    assert [m["product_code"] for m in body["compared"]] == ["EG-903"]
    assert body["ai_warnings"] == []

    no_reason = decide(care, care.doctor, body["id"], decision="proceeded")
    assert no_reason.status_code == 422
    assert no_reason.json()["error"]["code"] == "reason_required"
    # Cancelling or modifying never needs a reason.
    decided = decide(care, care.doctor, body["id"], decision="proceeded", reason="Monitor INR")
    assert decided.status_code == 200
    assert decided.json()["decision_reason"] == "Monitor INR"

    saved = save(care, care.doctor, body["id"], medication(product_id(cat, "EG-901")))
    assert saved.status_code == 201, saved.text
    assert saved.json()["safety_check_id"] == body["id"]
    assert saved.json()["catalog_product"]["product_code"] == "EG-901"
    stored = db_session.get(SafetyCheck, body["id"])
    assert stored.used_at is not None


def test_cancel_with_a_major_finding_needs_no_reason(care, cat):
    care.prescribe(care.other_doctor, medication(product_id(cat, "EG-903")))
    check = run(care, care.doctor, catalog_product_id=product_id(cat, "EG-901")).json()
    assert decide(care, care.doctor, check["id"], decision="cancelled").status_code == 200


def test_same_ingredient_is_a_finding_from_the_catalog(care, cat):
    care.prescribe(care.other_doctor, medication(product_id(cat, "EG-901")))

    body = run(care, care.doctor, catalog_product_id=product_id(cat, "EG-905")).json()

    assert body["status"] == "findings"
    [finding] = body["findings"]
    assert finding["finding_type"] == "same_ingredient"
    assert finding["existing_ingredient"] == "Alphazol"
    assert finding["severity"] is None
    assert finding["source"] == "catalog"
    assert body["reason_required"] is False


def test_unknown_level_is_a_finding_without_a_reason(care, cat):
    care.prescribe(care.other_doctor, medication(generic_id(cat, "Amberin")))

    body = run(care, care.doctor, catalog_product_id=product_id(cat, "EG-904")).json()

    assert body["status"] == "findings"
    assert [f["severity"] for f in body["findings"]] == ["unknown"]
    assert body["reason_required"] is False
    assert decide(care, care.doctor, body["id"], decision="proceeded").status_code == 200


def test_uncovered_pair_is_never_no_findings(care, cat):
    care.prescribe(care.other_doctor, medication(product_id(cat, "EG-903")))

    body = run(care, care.doctor, catalog_product_id=product_id(cat, "EG-904")).json()

    assert body["status"] == "incomplete"
    assert body["has_coverage_gaps"] is True
    assert body["findings"] == []
    [gap] = body["coverage_gaps"]
    assert gap["reason"] == "not_covered"
    assert gap["existing"]["product_code"] == "EG-903"


def test_covered_pair_without_interaction_gives_no_findings(care, cat):
    care.prescribe(care.other_doctor, medication(generic_id(cat, "Amberin")))

    body = run(care, care.doctor, catalog_product_id=product_id(cat, "EG-901")).json()

    assert body["status"] == "no_findings"
    assert body["findings"] == [] and body["coverage_gaps"] == []


def test_free_text_and_unmapped_medications_are_gaps(care, cat):
    care.prescribe(care.other_doctor, medication(name="Unknown syrup"))

    typed = run(care, care.doctor, entered_name="Something new").json()
    assert typed["status"] == "incomplete"
    assert typed["proposed"] == {"kind": "free_text", "name": "Something new"}
    assert {g["reason"] for g in typed["coverage_gaps"]} == {"unmapped_medication"}

    mapped = run(care, care.doctor, catalog_product_id=product_id(cat, "EG-901")).json()
    assert mapped["status"] == "incomplete"
    [gap] = mapped["coverage_gaps"]
    assert gap["reason"] == "unmapped_medication"
    assert gap["existing"]["name"] == "Unknown syrup"


def test_findings_come_first_and_gaps_are_still_listed(care, cat):
    care.prescribe(care.other_doctor, medication(product_id(cat, "EG-903")))
    care.prescribe(care.other_doctor, medication(name="Unknown syrup"))

    body = run(care, care.doctor, catalog_product_id=product_id(cat, "EG-901")).json()

    assert body["status"] == "findings"
    assert body["has_coverage_gaps"] is True
    assert [g["reason"] for g in body["coverage_gaps"]] == ["unmapped_medication"]


def test_shared_reminders_are_compared_and_private_ones_are_not(care, cat):
    reminder(care, shared=False, name="Private pill")
    unlinked = reminder(care, shared=True, name="Herbal tea")
    linked = reminder(care, shared=True, product=generic_id(cat, "Cardiomab"), name="Cardio")

    body = run(care, care.doctor, catalog_product_id=product_id(cat, "EG-901")).json()

    names = [m["name"] for m in body["compared"]]
    assert sorted(names) == ["Cardio", "Herbal tea"]
    assert all(m["verification"] == "patient_reported_unverified" for m in body["compared"])
    [finding] = body["findings"]
    assert finding["severity"] == "major"
    assert finding["existing_medication"]["id"] == linked["id"]
    [gap] = body["coverage_gaps"]
    assert gap["reason"] == "unlinked_shared_reminder"
    assert gap["existing"]["id"] == unlinked["id"]


def test_stopped_medications_are_not_compared(care, cat):
    stopped = care.prescribe(care.other_doctor, medication(product_id(cat, "EG-903"))).json()
    path = f"/medications/{stopped['id']}/stop"
    assert care.call(care.other_doctor, "POST", path, json={}).status_code == 200

    body = run(care, care.doctor, catalog_product_id=product_id(cat, "EG-901")).json()

    assert body["compared"] == [] and body["status"] == "no_findings"


def test_invalid_check_requests(care, cat):
    both = run(care, care.doctor, entered_name="X", catalog_product_id=product_id(cat, "EG-901"))
    assert both.status_code == 422
    assert run(care, care.doctor).status_code == 422
    missing = run(care, care.doctor, catalog_product_id="00000000-0000-4000-8000-000000000001")
    assert missing.status_code == 422
    assert missing.json()["error"]["code"] == "product_not_found"
    link_by_name = run(care, care.doctor, entered_name="X", medication_id=str(care.patient.user.id))
    assert link_by_name.status_code == 422


# --- reading and deciding ---------------------------------------------------------------


def test_a_check_is_read_and_decided_only_by_its_doctor(care, cat):
    check = run(care, care.doctor, catalog_product_id=product_id(cat, "EG-901")).json()
    path = f"{CHECKS}/{check['id']}"

    assert care.call(care.doctor, "GET", path).json()["id"] == check["id"]
    other = care.call(care.other_doctor, "GET", path)
    assert other.status_code == 404
    assert other.json()["error"]["code"] == "safety_check_not_found"
    assert decide(care, care.other_doctor, check["id"], decision="cancelled").status_code == 404


def test_a_decision_is_final(care, cat):
    check = run(care, care.doctor, catalog_product_id=product_id(cat, "EG-901")).json()
    assert decide(care, care.doctor, check["id"], decision="modified").status_code == 200

    again = decide(care, care.doctor, check["id"], decision="proceeded")

    assert again.status_code == 409
    assert again.json()["error"]["code"] == "safety_check_decided"


def test_checks_are_audited(care, cat, db_session):
    check = run(care, care.doctor, catalog_product_id=product_id(cat, "EG-901")).json()
    decide(care, care.doctor, check["id"], decision="cancelled")

    events = audit_events(db_session, resource_id=check["id"])

    assert [e.action for e in events] == ["safety_check.run", "safety_check.decided"]
    assert all(e.actor_id == care.doctor.user.id for e in events)
    assert events[0].details == {"patient_id": str(care.patient.user.id)}


# --- using a check (point I) ------------------------------------------------------------


def _stale(response):
    assert response.status_code == 409, response.text
    assert response.json()["error"]["code"] == "safety_check_stale"


def test_a_medication_cannot_be_saved_without_a_proceeded_check(care, cat):
    body = medication(product_id(cat, "EG-901"))
    pending = run(care, care.doctor, catalog_product_id=body["catalog_product_id"]).json()
    _stale(save(care, care.doctor, pending["id"], body))

    decide(care, care.doctor, pending["id"], decision="cancelled")
    _stale(save(care, care.doctor, pending["id"], body))

    missing = save(care, care.doctor, "00000000-0000-4000-8000-000000000002", body)
    assert missing.status_code == 404


def test_a_check_is_for_one_product_or_name(care, cat):
    check_id = proceeded_check(care, care.doctor, catalog_product_id=product_id(cat, "EG-901"))
    _stale(save(care, care.doctor, check_id, medication(product_id(cat, "EG-906"))))
    _stale(save(care, care.doctor, check_id, medication(name="Alphabrand")))

    typed = proceeded_check(care, care.doctor, entered_name="Typed name")
    _stale(save(care, care.doctor, typed, medication(name="Other name")))
    assert save(care, care.doctor, typed, medication(name="Typed name")).status_code == 201


def test_a_check_is_used_once(care, cat):
    body = medication(product_id(cat, "EG-901"))
    check_id = proceeded_check(care, care.doctor, catalog_product_id=body["catalog_product_id"])
    assert save(care, care.doctor, check_id, body).status_code == 201

    _stale(save(care, care.doctor, check_id, body))


def test_a_check_expires(care, cat, db_session):
    body = medication(product_id(cat, "EG-901"))
    check_id = proceeded_check(care, care.doctor, catalog_product_id=body["catalog_product_id"])
    check = db_session.get(SafetyCheck, check_id)
    check.created_at = clock.now() - timedelta(minutes=31)
    db_session.flush()

    _stale(save(care, care.doctor, check_id, body))


def test_a_check_is_stale_when_the_compared_medications_change(care, cat):
    body = medication(product_id(cat, "EG-901"))
    check_id = proceeded_check(care, care.doctor, catalog_product_id=body["catalog_product_id"])
    care.prescribe(care.other_doctor, medication(product_id(cat, "EG-903")))

    _stale(save(care, care.doctor, check_id, body))


def test_a_newly_shared_reminder_makes_the_check_stale(care, cat):
    body = medication(product_id(cat, "EG-901"))
    check_id = proceeded_check(care, care.doctor, catalog_product_id=body["catalog_product_id"])
    reminder(care, shared=False)
    assert save(care, care.doctor, check_id, body).status_code == 201

    other = proceeded_check(care, care.doctor, catalog_product_id=body["catalog_product_id"])
    reminder(care, shared=True)
    _stale(save(care, care.doctor, other, body))


def test_another_doctors_check_cannot_be_used(care, cat):
    body = medication(product_id(cat, "EG-901"))
    check_id = proceeded_check(care, care.doctor, catalog_product_id=body["catalog_product_id"])

    response = save(care, care.other_doctor, check_id, body)

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "safety_check_not_found"


# --- linking an unmapped medication (decision 9) ----------------------------------------


def test_the_prescriber_links_an_unmapped_medication_once(care, cat, db_session):
    entry = care.prescribe(care.doctor, medication(name="Cardio tabs")).json()
    assert entry["catalog_product"] is None
    product = product_id(cat, "EG-903")
    check = run(care, care.doctor, catalog_product_id=product, medication_id=entry["id"]).json()
    assert check["kind"] == "link_product"
    assert check["target_medication_id"] == entry["id"]
    # The medication being linked is not compared with itself.
    assert check["compared"] == []
    # A new-medication check cannot be used for a link.
    new_check = proceeded_check(care, care.doctor, catalog_product_id=product)
    link = f"/medications/{entry['id']}/link-product"
    _stale(
        care.call(
            care.doctor,
            "POST",
            link,
            json={"catalog_product_id": product, "safety_check_id": new_check},
        )
    )

    decide(care, care.doctor, check["id"], decision="proceeded")
    linked = care.call(
        care.doctor,
        "POST",
        link,
        json={"catalog_product_id": product, "safety_check_id": check["id"]},
    )

    assert linked.status_code == 200, linked.text
    assert linked.json()["entered_name"] == "Cardio tabs"
    assert linked.json()["catalog_product"]["product_code"] == "EG-903"
    assert linked.json()["safety_check_id"] == check["id"]
    [event] = audit_events(db_session, resource_id=entry["id"], action="medication.product_linked")
    assert event.actor_id == care.doctor.user.id

    again = run(care, care.doctor, catalog_product_id=product, medication_id=entry["id"])
    assert again.status_code == 409
    assert again.json()["error"]["code"] == "medication_already_linked"
    relink = care.call(
        care.doctor,
        "POST",
        link,
        json={"catalog_product_id": product, "safety_check_id": check["id"]},
    )
    assert relink.status_code == 409


def test_only_the_prescriber_links(care, cat):
    entry = care.prescribe(care.doctor, medication(name="Cardio tabs")).json()

    response = run(
        care,
        care.other_doctor,
        catalog_product_id=product_id(cat, "EG-903"),
        medication_id=entry["id"],
    )

    assert response.status_code in (403, 404)


def test_patient_cannot_run_a_check(care, cat):
    response = care.call(
        care.patient,
        "POST",
        f"/api/v1/patients/{care.patient.user.id}{CHECKS}",
        json={"entered_name": "X"},
    )
    assert response.status_code == 403


def test_a_check_names_the_source_versions(care):
    # No synthetic catalog here; the dev database may hold the real one, so only the
    # shape is checked: both versions are always given ("not imported" if missing), and
    # the DDInter page version only once the pages are imported (ADR-035).
    body = run(care, care.doctor, entered_name="Anything").json()
    keys = set(body["source_versions"])
    assert {"ddinter_downloads", "egypt_brand_list"} <= keys
    assert keys <= {"ddinter_downloads", "egypt_brand_list", "ddinter_pages"}


# --- the optional catalog link on a personal reminder (decision 10) -------------------


def test_patient_links_and_unlinks_a_reminder_product(care, cat, db_session):
    entry = reminder(care, shared=True, product=product_id(cat, "EG-906"), name="Neuro")
    assert entry["catalog_product"]["product_code"] == "EG-906"
    path = f"/api/v1/personal-reminders/{entry['id']}"

    unlinked = care.call(care.patient, "PATCH", path, json={"catalog_product_id": None})

    assert unlinked.status_code == 200, unlinked.text
    assert unlinked.json()["catalog_product"] is None
    actions = [e.action for e in audit_events(db_session, resource_id=entry["id"])]
    assert "personal_reminder.product_linked" in actions
    assert "personal_reminder.product_unlinked" in actions

    missing = care.call(
        care.patient,
        "PATCH",
        path,
        json={"catalog_product_id": "00000000-0000-4000-8000-000000000003"},
    )
    assert missing.status_code == 422
    assert missing.json()["error"]["code"] == "product_not_found"


# --- the "AI warning, unverified" (FR-045a, ADR-027), with the fake adapter ------------


@pytest.fixture
def warning_llm(app):
    adapter = FakeLlm(interactions={frozenset(("cardiolol", "cardiomab"))})
    app.dependency_overrides[get_warning_llm] = lambda: adapter
    return adapter


def test_ai_warning_for_an_uncovered_pair_is_not_a_finding(care, cat, warning_llm, db_session):
    care.prescribe(care.other_doctor, medication(product_id(cat, "EG-903")))
    warning_llm.calls.clear()

    body = run(care, care.doctor, catalog_product_id=product_id(cat, "EG-904")).json()

    # Only the generic ingredient names were sent, in one call for the whole check.
    assert warning_llm.calls == [("possible_interactions", (("Cardiolol", "Cardiomab"),))]
    [warning] = body["ai_warnings"]
    assert warning["label"] == "AI warning, unverified"
    assert warning["text"] == (
        "AI warning, unverified: an AI model suggests a possible interaction between "
        "Cardiolol and Cardiomab. This is not from the data source. Review manually."
    )
    assert (warning["model_id"], warning["prompt_version"]) == ("fake-llm", PROMPT_VERSION)
    assert warning["existing"]["product_code"] == "EG-903"
    # Nothing else changes: same status, the gap stays, no finding, no reason needed.
    assert body["status"] == "incomplete"
    assert [g["reason"] for g in body["coverage_gaps"]] == ["not_covered"]
    assert body["findings"] == []
    assert body["reason_required"] is False
    assert db_session.get(SafetyCheck, body["id"]).ai_warnings == body["ai_warnings"]
    assert decide(care, care.doctor, body["id"], decision="proceeded").status_code == 200


def test_no_ai_warning_when_the_llm_says_no_or_fails(care, cat, warning_llm):
    care.prescribe(care.other_doctor, medication(product_id(cat, "EG-903")))

    warning_llm.interactions.clear()
    said_no = run(care, care.doctor, catalog_product_id=product_id(cat, "EG-904"))
    warning_llm.fail = True
    failed = run(care, care.doctor, catalog_product_id=product_id(cat, "EG-904"))

    for response in (said_no, failed):
        assert response.status_code == 201
        assert response.json()["ai_warnings"] == []
        assert response.json()["coverage_gaps"][0]["reason"] == "not_covered"


def test_llm_is_asked_only_about_uncovered_pairs(care, cat, warning_llm):
    care.prescribe(care.other_doctor, medication(product_id(cat, "EG-903")))
    care.prescribe(care.other_doctor, medication(name="Unknown syrup"))
    warning_llm.calls.clear()

    body = run(care, care.doctor, catalog_product_id=product_id(cat, "EG-901")).json()

    assert body["status"] == "findings"
    assert warning_llm.calls == []
    assert body["ai_warnings"] == []


def test_each_uncovered_pair_is_asked_once_in_one_call(care, cat, warning_llm):
    """Two medications with the same ingredient give two gaps but one question, and the
    whole check costs a single provider call."""
    care.prescribe(care.other_doctor, medication(product_id(cat, "EG-903")))
    care.prescribe(care.doctor, medication(product_id(cat, "EG-903")))
    warning_llm.calls.clear()

    body = run(care, care.doctor, catalog_product_id=product_id(cat, "EG-904")).json()

    assert warning_llm.calls == [("possible_interactions", (("Cardiolol", "Cardiomab"),))]
    assert len(body["ai_warnings"]) == 2 == len(body["coverage_gaps"])


def test_an_answer_of_the_wrong_length_adds_no_warning(care, cat, app, db_session):
    """A provider that answers about a different number of pairs is not trusted at all;
    a wrong mapping could put a warning on the wrong medicine."""

    class Broken(FakeLlm):
        def possible_interactions(self, pairs):
            return [True, True]  # one pair was asked

    app.dependency_overrides[get_warning_llm] = lambda: Broken()
    care.prescribe(care.other_doctor, medication(product_id(cat, "EG-903")))

    body = run(care, care.doctor, catalog_product_id=product_id(cat, "EG-904")).json()

    assert body["ai_warnings"] == []
    assert body["coverage_gaps"][0]["reason"] == "not_covered"


@pytest.mark.parametrize(
    ("enabled", "provider", "expected"),
    [(False, FakeLlm(), False), (True, NoLlm(), False), (True, FakeLlm(), True)],
)
def test_ai_warning_needs_the_switch_and_a_provider(monkeypatch, enabled, provider, expected):
    monkeypatch.setattr(
        llm_module, "get_settings", lambda: SimpleNamespace(ai_warning_enabled=enabled)
    )
    assert (get_warning_llm(provider) is not None) is expected


def test_linked_doctor_without_the_medications_scope_is_refused(
    client, create_user, create_doctor, make_relationship, audit_session
):
    patient = create_user(role="patient")
    doctor = create_doctor()
    make_relationship(patient.user.id, doctor.user.id, ["medical_records"])

    response = client.post(
        f"/api/v1/patients/{patient.user.id}{CHECKS}",
        json={"entered_name": "Synthetic"},
        headers=auth_header(doctor.access_token),
    )

    assert response.status_code == 403
    [row] = denials(audit_session, doctor.user.id)
    assert (row.details["reason"], row.details["scope"]) == ("scope_not_granted", "medications")
