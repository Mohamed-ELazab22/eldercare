"""AC-03 over HTTP, the way the M3 demo runs it: the patient records blood pressure, a
doctor with only medical_records sees it for the chart, and the same doctor gets 403 on
a document download."""

from datetime import UTC, datetime, timedelta

from tests.conftest import auth_header, denials


def test_ac03_records_demo(client, create_user, create_doctor, make_relationship, audit_session):
    patient = create_user(role="patient")
    doctor = create_doctor()
    make_relationship(patient.user.id, doctor.user.id, ["medical_records"])
    as_patient = auth_header(patient.access_token)
    as_doctor = auth_header(doctor.access_token)
    base = f"/api/v1/patients/{patient.user.id}"

    # The patient records two blood pressure readings and uploads a document.
    for days, systolic in ((3, 142), (1, 128)):
        reading = {
            "vital_type": "blood_pressure",
            "value": {"systolic": systolic, "diastolic": 84},
            "measured_at": (datetime.now(UTC) - timedelta(days=days)).isoformat(),
        }
        assert client.post(f"{base}/vitals", json=reading, headers=as_patient).status_code == 201
    upload = client.post(
        f"{base}/documents",
        data={"title": "Synthetic lab report"},
        files={"file": ("report.pdf", b"%PDF-1.4 synthetic")},
        headers=as_patient,
    )
    assert upload.status_code == 201

    # The doctor reads the chart data for the last 7 days.
    chart = client.get(
        f"{base}/vitals", params={"vital_type": "blood_pressure", "days": 7}, headers=as_doctor
    )
    assert chart.status_code == 200
    assert [i["value"]["systolic"] for i in chart.json()["items"]] == [128, 142]

    # Documents were not shared: the download is refused and recorded.
    download = client.get(f"/api/v1/documents/{upload.json()['id']}/download", headers=as_doctor)
    assert download.status_code == 403
    [row] = denials(audit_session, doctor.user.id)
    assert (row.details["reason"], row.details["scope"]) == ("scope_not_granted", "documents")

    # A program renamed to .pdf and an implausible value are rejected.
    renamed = client.post(
        f"{base}/documents",
        data={"title": "Not really a PDF"},
        files={"file": ("report.pdf", b"MZ\x90\x00" + b"\x00" * 60, "application/pdf")},
        headers=as_patient,
    )
    assert renamed.status_code == 415
    implausible = {
        "vital_type": "heart_rate",
        "value": {"value": 400},
        "measured_at": datetime.now(UTC).isoformat(),
    }
    assert client.post(f"{base}/vitals", json=implausible, headers=as_patient).status_code == 422
