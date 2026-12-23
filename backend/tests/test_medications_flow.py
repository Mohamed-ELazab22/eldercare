"""AC-04 over HTTP, the way the M4 demo runs it (the backend parts; the reminder firing on
a phone is checked by hand and recorded in the milestone record):

a doctor prescribes 08:00 and 20:00; the patient also keeps a personal reminder, and the
two stay distinct; the patient cannot change the prescription; occurrences follow the
schedule in Cairo time; the patient taps Taken, and a repeated request creates no second
answer; a dose without an answer shows as Not Recorded in the doctor's 7-day summary; a
schedule change moves only future doses.
"""

import uuid
from datetime import UTC, datetime

from sqlalchemy import func, select

from app.core import clock
from app.modules.medications.models import MedicationAdherenceLog
from tests.conftest import auth_header, denials, prescribe


def utc(*args) -> datetime:
    return datetime(*args, tzinfo=UTC)


def test_ac04_medications_demo(
    client, create_user, create_doctor, make_relationship, monkeypatch, audit_session, db_session
):
    moment = {"now": utc(2027, 3, 1, 4)}  # 06:00 in Cairo on 1 March
    monkeypatch.setattr(clock, "now", lambda: moment["now"])
    patient = create_user(role="patient")
    doctor = create_doctor()
    make_relationship(patient.user.id, doctor.user.id, ["medications"])
    as_patient = auth_header(patient.access_token)
    as_doctor = auth_header(doctor.access_token)
    base = f"/api/v1/patients/{patient.user.id}"
    schedule = {"kind": "fixed_times", "times": ["08:00", "20:00"], "start_date": "2027-03-01"}

    # The doctor prescribes; the patient adds a personal reminder of their own.
    # From M5 the doctor runs the safety check first (FR-039).
    medication = prescribe(
        client,
        doctor,
        patient.user.id,
        {"entered_name": "Synthetic Drug A", "dosage": "5 mg", "schedule": schedule},
    ).json()
    reminder = client.post(
        "/api/v1/personal-reminders",
        json={"medication_name": "Synthetic Vitamin", "schedule": {**schedule, "times": ["13:00"]}},
        headers=as_patient,
    ).json()

    # Two separate lists and record types: a reminder is never shown as a prescription.
    prescribed = client.get(f"{base}/medications", headers=as_patient).json()["items"]
    own = client.get("/api/v1/personal-reminders", headers=as_patient).json()["items"]
    assert [(m["id"], m["record_type"]) for m in prescribed] == [
        (medication["id"], "doctor_medication")
    ]
    assert [(r["id"], r["record_type"], r["verification"]) for r in own] == [
        (reminder["id"], "personal_reminder", "patient_reported_unverified")
    ]

    # The patient cannot change any doctor-entered field (BR-005).
    refused = client.patch(
        f"{base}/medications/{medication['id']}", json={"dosage": "10 mg"}, headers=as_patient
    )
    assert refused.status_code == 403
    assert len(denials(audit_session, patient.user.id)) == 1

    # Occurrences follow the schedule in the patient's time zone (Cairo, UTC+2 in March).
    occurrences = client.get(
        "/api/v1/me/occurrences",
        params={"from": "2027-03-01T00:00:00Z", "to": "2027-03-02T00:00:00Z"},
        headers=as_patient,
    ).json()["items"]
    assert [(o["scheduled_at"], o["source_type"]) for o in occurrences] == [
        ("2027-03-01T06:00:00Z", "doctor_medication"),
        ("2027-03-01T11:00:00Z", "personal_reminder"),
        ("2027-03-01T18:00:00Z", "doctor_medication"),
    ]

    # 08:05 in Cairo: the patient taps Taken; the app's retry sends the same request again.
    moment["now"] = utc(2027, 3, 1, 6, 5)
    answer = {
        "source_type": "doctor_medication",
        "source_id": medication["id"],
        "scheduled_at": "2027-03-01T06:00:00Z",
        "response": "taken",
        "client_operation_id": str(uuid.uuid4()),
    }
    first = client.post("/api/v1/adherence/medications", json=answer, headers=as_patient)
    retry = client.post("/api/v1/adherence/medications", json=answer, headers=as_patient)
    assert (first.status_code, retry.status_code) == (201, 200)
    saved = db_session.scalar(
        select(func.count())
        .select_from(MedicationAdherenceLog)
        .where(MedicationAdherenceLog.patient_id == patient.user.id)
    )
    assert saved == 1

    # Two days later the doctor opens the 7-day summary. The 20:00 dose of 1 March has no
    # answer: Not Recorded, counted apart from Taken and Skipped, never "missed".
    moment["now"] = utc(2027, 3, 3, 4)  # 06:00 in Cairo on 3 March
    summary = client.get(f"{base}/adherence", params={"days": 7}, headers=as_doctor).json()
    assert summary["totals"] == {"taken": 1, "skipped": 0, "not_recorded": 1, "due": 2}
    # (1 Mar 20:00 is 34 hours old: not recorded. 2 Mar 08:00 and 20:00 are less than
    # 24 hours old: still due, and still answerable.)
    # The private reminder is not part of the doctor's view.
    assert {s["source_type"] for s in summary["by_source"]} == {"doctor_medication"}
    statuses = {o["scheduled_at"]: o["status"] for o in summary["items"]}
    assert statuses["2027-03-01T06:00:00Z"] == "taken"
    assert statuses["2027-03-01T18:00:00Z"] == "not_recorded"

    # The doctor moves the evening dose to 21:00: the past stays as it was.
    client.patch(
        f"{base}/medications/{medication['id']}",
        json={"schedule": {**schedule, "times": ["08:00", "21:00"]}},
        headers=as_doctor,
    )
    after = client.get(f"{base}/adherence", params={"days": 7}, headers=as_doctor).json()
    assert {o["scheduled_at"]: o["status"] for o in after["items"]} == statuses
    upcoming = client.get(
        "/api/v1/me/occurrences",
        params={"from": "2027-03-03T00:00:00Z", "to": "2027-03-04T00:00:00Z"},
        headers=as_patient,
    ).json()["items"]
    evening = [o for o in upcoming if o["source_type"] == "doctor_medication"][-1]
    assert (evening["scheduled_at"], evening["schedule_version"]) == ("2027-03-03T19:00:00Z", 2)
