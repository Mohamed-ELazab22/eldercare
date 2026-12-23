"""M6 referrals and rehabilitation: the whole loop and its rules (FR-047–FR-056a, AC-06,
ADR-030). Permissions per endpoint are in test_rehab_permissions.py."""

import itertools
from datetime import timedelta

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError

from app.modules.rehab.models import (
    ExerciseVersion,
    Referral,
    ReferralDocumentShare,
    ReferralStatus,
)
from app.modules.rehab.transitions import TRANSITIONS, is_allowed
from app.modules.scheduling.models import ScheduleVersion
from tests.conftest import PASSWORD, audit_events, denials
from tests.rehab_setup import EXERCISE, FIRST, NOW, build, days, set_clock

R = "/api/v1/referrals"


@pytest.fixture
def env(client, create_user, create_doctor, make_relationship, db_session, monkeypatch):
    return build(client, create_user, create_doctor, make_relationship, db_session, monkeypatch)


def status_of(db_session, rid) -> Referral:
    db_session.expire_all()
    return db_session.get(Referral, rid)


# --- the whole loop (plan demo) ------------------------------------------------------------


def test_whole_rehabilitation_loop(env, db_session):
    call, patient, doctor, physio = env.call, env.patient, env.doctor, env.physio

    created = env.create([env.doc_id])
    assert created.status_code == 201, created.text
    rid = created.json()["id"]
    assert created.json()["status"] == "awaiting_patient_consent"

    # Hidden from the physiotherapist until the patient consents (FR-048).
    assert call(physio, "GET", R).json()["items"] == []
    assert call(physio, "GET", f"{R}/{rid}").status_code == 403

    consented = call(patient, "POST", f"{R}/{rid}/consent", json={"document_ids": [env.doc_id]})
    assert consented.json()["status"] == "pending"

    # Preview only, and no document yet (FR-049).
    preview = call(physio, "GET", f"{R}/{rid}").json()
    assert preview["view"] == "preview"
    assert "patient" not in preview and "documents" not in preview
    download = f"{R}/{rid}/documents/{env.doc_id}/download"
    assert call(physio, "GET", download).status_code == 403

    accepted = call(physio, "POST", f"{R}/{rid}/accept").json()
    assert accepted["view"] == "full"
    assert accepted["patient"]["full_name"] == "Patient Rehab"
    assert [d["status"] for d in accepted["documents"]] == ["active"]
    file = call(physio, "GET", download)
    assert file.status_code == 200 and file.content.startswith(b"%PDF")

    plan = {"title": "Knee plan", "goals": "Walk", "exercises": [EXERCISE, EXERCISE]}
    created_plan = call(physio, "POST", f"{R}/{rid}/plan", json=plan)
    assert created_plan.status_code == 201, created_plan.text
    first_exercise = created_plan.json()["exercises"][0]["id"]

    done = env.answer(first_exercise, pain_level=6, difficulty="hard")
    assert done.status_code == 201, done.text

    occurrences = call(physio, "GET", f"{R}/{rid}/plan/occurrences").json()
    assert occurrences["counts"] == {"completed": 1, "skipped": 0, "due": 1, "not_recorded": 0}
    answered = [o for o in occurrences["items"] if o["status"] == "completed"]
    assert answered[0]["pain_level"] == 6 and answered[0]["difficulty"] == "hard"

    report = call(physio, "POST", f"{R}/{rid}/reports", json={"summary": "Good start"})
    assert report.status_code == 201, report.text
    report_id = report.json()["id"]
    comment = call(doctor, "POST", f"{R}/{rid}/reports/{report_id}/comments", json={"body": "OK"})
    assert comment.status_code == 201, comment.text
    reports = call(patient, "GET", f"{R}/{rid}/reports").json()["items"]
    assert reports[0]["comments"][0]["body"] == "OK"

    completed = call(physio, "POST", f"{R}/{rid}/plan/complete", json={})
    assert completed.json()["status"] == "completed"
    assert status_of(db_session, rid).status == ReferralStatus.COMPLETED
    # Completion revokes the shares (FR-056); the physiotherapist keeps plan and reports.
    assert call(physio, "GET", download).status_code == 403
    after = call(physio, "GET", f"{R}/{rid}").json()
    assert after["view"] == "plan_and_reports" and after["patient"] is None
    assert after["documents"] is None
    assert call(physio, "GET", f"{R}/{rid}/plan").status_code == 200
    assert call(physio, "GET", f"{R}/{rid}/reports").status_code == 200
    # Closed: no edits, no answers.
    assert call(physio, "PATCH", f"{R}/{rid}/plan", json={"title": "x"}).status_code == 409
    assert env.answer(first_exercise, FIRST).status_code == 409


def test_preview_has_exactly_the_limited_fields(env):
    rid = env.referral("pending")
    preview = env.call(env.physio, "GET", f"{R}/{rid}").json()
    assert set(preview) == {
        "view", "id", "status", "reason", "goals", "precautions", "rejection_reason",
        "created_at",
    }  # fmt: skip
    listed = env.call(env.physio, "GET", R).json()["items"]
    assert set(listed[0]) == set(preview)


# --- the transition table --------------------------------------------------------------------

STATUSES = list(ReferralStatus)
ACTORS = ["patient", "doctor", "physiotherapist", "system"]


@pytest.mark.parametrize(
    ("current", "target", "actor"), list(itertools.product(STATUSES, STATUSES, ACTORS))
)
def test_transition_table_allows_only_listed_moves(current, target, actor):
    expected = actor in TRANSITIONS.get((current, target), set())
    assert is_allowed(current, target, actor) is expected


def test_final_statuses_have_no_way_out():
    finals = {ReferralStatus.REJECTED, ReferralStatus.CANCELLED, ReferralStatus.COMPLETED}
    assert not [move for move in TRANSITIONS if move[0] in finals]


@pytest.mark.parametrize(
    ("state", "who", "action", "body"),
    [
        ("pending", "patient", "consent", {"document_ids": []}),
        ("pending", "patient", "decline", None),
        ("pending", "patient", "end", None),
        ("awaiting_patient_consent", "patient", "end", None),
        ("accepted", "patient", "decline", None),
        ("accepted", "physio", "accept", None),
        ("accepted", "physio", "reject", {"reason": "x"}),
        ("accepted", "doctor", "cancel", None),
        ("rejected", "physio", "accept", None),
        ("rejected", "doctor", "cancel", None),
        ("completed", "patient", "end", None),
        ("completed", "doctor", "cancel", None),
    ],
)
def test_invalid_transitions_are_409(env, state, who, action, body):
    rid = env.referral(state)
    response = env.call(getattr(env, who), "POST", f"{R}/{rid}/{action}", json=body)
    assert response.status_code == 409, response.text
    assert response.json()["error"]["code"] == "invalid_transition"


def test_reject_needs_a_reason_and_leaves_a_preview(env, db_session):
    rid = env.referral("pending")
    assert env.call(env.physio, "POST", f"{R}/{rid}/reject", json={}).status_code == 422
    rejected = env.call(env.physio, "POST", f"{R}/{rid}/reject", json={"reason": "No slots"})
    assert rejected.json() == {**rejected.json(), "view": "preview", "status": "rejected"}
    assert rejected.json()["rejection_reason"] == "No slots"
    # FR-051: the doctor may refer again (new consent), even to the same physiotherapist.
    assert env.create([]).status_code == 201


def test_only_one_open_referral_per_patient_and_physiotherapist(env):
    env.referral("pending")
    again = env.create([])
    assert again.status_code == 409
    assert again.json()["error"]["code"] == "referral_already_open"
    assert env.create([], physio_session=env.other_physio).status_code == 201


def test_doctor_cancels_before_acceptance(env, db_session):
    rid = env.referral("pending")
    cancelled = env.call(env.doctor, "POST", f"{R}/{rid}/cancel")
    assert cancelled.json()["cancel_reason"] == "doctor_cancelled"
    shares = db_session.scalars(
        select(ReferralDocumentShare).where(ReferralDocumentShare.referral_id == rid)
    ).all()
    assert {s.status for s in shares} == {"revoked"}


def test_patient_declines_while_awaiting_consent(env):
    rid = env.referral("awaiting_patient_consent")
    declined = env.call(env.patient, "POST", f"{R}/{rid}/decline")
    assert declined.json()["status"] == "cancelled"
    assert declined.json()["cancel_reason"] == "patient_declined"


# --- documents (point B) ---------------------------------------------------------------------


def test_proposing_documents_needs_the_documents_scope(env, make_relationship):
    # A doctor with rehabilitation but without documents.
    from app.core.scopes import Scope

    env.call(
        env.patient,
        "PUT",
        f"/api/v1/relationships/{env.relationship.id}/consents",
        json={"scopes": [s for s in Scope if s != Scope.DOCUMENTS]},
    )
    response = env.create([env.doc_id])
    assert response.status_code == 403
    assert env.create([]).status_code == 201


def test_only_the_patients_documents_can_be_proposed(env):
    response = env.create([env.other_doc_id])
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "unknown_document"


def test_patient_can_untick_but_not_add_documents(env, db_session, client):
    second = env.call(
        env.patient,
        "POST",
        f"/api/v1/patients/{env.patient.user.id}/documents",
        data={"title": "Second"},
        files={"file": ("y.pdf", b"%PDF-1.4\n%%EOF\n")},
    ).json()["id"]
    rid = env.create([env.doc_id]).json()["id"]
    added = env.call(env.patient, "POST", f"{R}/{rid}/consent", json={"document_ids": [second]})
    assert added.status_code == 422
    assert added.json()["error"]["code"] == "document_not_proposed"

    kept_none = env.call(env.patient, "POST", f"{R}/{rid}/consent", json={"document_ids": []})
    assert kept_none.status_code == 200
    env.call(env.physio, "POST", f"{R}/{rid}/accept")
    full = env.call(env.physio, "GET", f"{R}/{rid}").json()
    assert full["documents"] == []
    download = f"{R}/{rid}/documents/{env.doc_id}/download"
    assert env.call(env.physio, "GET", download).status_code == 403


# --- the gap check: cutting the physiotherapist off (point G) --------------------------------


def set_scopes(env, scopes):
    response = env.call(
        env.patient,
        "PUT",
        f"/api/v1/relationships/{env.relationship.id}/consents",
        json={"scopes": [str(s) for s in scopes]},
    )
    assert response.status_code == 200, response.text


def assert_cut_off(env, rid):
    """The physiotherapist keeps only the reports (REPORTS_ONLY)."""
    call, physio = env.call, env.physio
    seen = call(physio, "GET", f"{R}/{rid}").json()
    assert seen == {**seen, "view": "reports_only", "status": "cancelled"}
    assert set(seen) == {"view", "id", "status", "closed_at"}
    assert call(physio, "GET", f"{R}/{rid}/plan").status_code == 403
    assert call(physio, "GET", f"{R}/{rid}/plan/occurrences").status_code == 403
    assert call(physio, "GET", f"{R}/{rid}/documents/{env.doc_id}/download").status_code == 403
    assert call(physio, "GET", f"{R}/{rid}/reports").status_code == 200


def test_revoking_rehabilitation_scope_cuts_physiotherapist_off(env, db_session):
    from app.core.scopes import Scope

    rid = env.referral("accepted")
    env.call(env.physio, "POST", f"{R}/{rid}/reports", json={"summary": "Week 1"})
    set_scopes(env, [s for s in Scope if s != Scope.REHABILITATION])

    referral = status_of(db_session, rid)
    assert (referral.status, referral.cancel_reason) == ("cancelled", "consent_revoked")
    assert_cut_off(env, rid)
    events = audit_events(db_session, resource_id=referral.id, action="referral.cancelled")
    assert events[-1].details["reason"] == "consent_revoked"

    # Granting the scope again restores nothing: a new referral is needed.
    set_scopes(env, list(Scope))
    assert status_of(db_session, rid).status == "cancelled"
    assert_cut_off(env, rid)


def test_ending_the_relationship_cuts_physiotherapist_off(env, db_session):
    rid = env.referral("accepted")
    ended = env.call(env.doctor, "POST", f"/api/v1/relationships/{env.relationship.id}/terminate")
    assert ended.status_code == 200, ended.text
    assert status_of(db_session, rid).cancel_reason == "relationship_ended"
    assert_cut_off(env, rid)


def test_patient_ends_rehabilitation_without_touching_scopes(env, db_session):
    rid = env.referral("accepted")
    ended = env.call(env.patient, "POST", f"{R}/{rid}/end")
    assert ended.json()["cancel_reason"] == "patient_ended"
    assert_cut_off(env, rid)
    items = env.call(env.patient, "GET", "/api/v1/relationships").json()["items"]
    referrer = next(i for i in items if i["id"] == str(env.relationship.id))
    assert len(referrer["scopes"]) == 4


def test_revoking_another_scope_does_not_end_the_referral(env, db_session):
    from app.core.scopes import Scope

    rid = env.referral("accepted")
    set_scopes(env, [Scope.REHABILITATION])
    assert status_of(db_session, rid).status == "accepted"


def test_revoking_another_doctors_scope_does_not_end_the_referral(env, db_session):
    rid = env.referral("accepted")
    other = env.call(env.patient, "GET", "/api/v1/relationships").json()["items"]
    other_id = next(i["id"] for i in other if i["counterpart"]["full_name"] == "Dr. Reader")
    env.call(env.patient, "PUT", f"/api/v1/relationships/{other_id}/consents", json={"scopes": []})
    assert status_of(db_session, rid).status == "accepted"


def test_physiotherapist_deactivation_cancels_only_unaccepted(env, db_session):
    pending = env.create([], physio_session=env.physio).json()["id"]
    env.call(env.patient, "POST", f"{R}/{pending}/consent", json={"document_ids": []})
    env.call(env.physio, "POST", f"{R}/{pending}/accept")
    waiting = env.create([], physio_session=env.other_physio).json()["id"]
    env.call(env.patient, "POST", f"{R}/{waiting}/consent", json={"document_ids": []})

    env.call(env.other_physio, "POST", "/api/v1/account/deactivate", json={"password": PASSWORD})
    env.call(env.physio, "POST", "/api/v1/account/deactivate", json={"password": PASSWORD})

    assert status_of(db_session, waiting).cancel_reason == "account_deactivated"
    assert status_of(db_session, pending).status == "accepted"  # FR-009: only unaccepted


def test_patient_deactivation_cancels_accepted_referrals(env, db_session):
    rid = env.referral("accepted")
    env.call(env.patient, "POST", "/api/v1/account/deactivate", json={"password": PASSWORD})
    referral = status_of(db_session, rid)
    assert (referral.status, referral.cancel_reason) == ("cancelled", "account_deactivated")


# --- plan and exercise versions (point D) ----------------------------------------------------


def test_plan_needs_an_accepted_referral(env):
    pending = env.referral("pending")
    plan = {"title": "P", "exercises": []}
    early = env.call(env.physio, "POST", f"{R}/{pending}/plan", json=plan)
    assert early.json()["error"]["code"] == "referral_not_accepted"


def test_second_plan_is_refused(env):
    env.referral("pending")  # occupies physio; use the other physiotherapist
    rid = env.create([], physio_session=env.other_physio).json()["id"]
    env.call(env.patient, "POST", f"{R}/{rid}/consent", json={"document_ids": []})
    env.call(env.other_physio, "POST", f"{R}/{rid}/accept")
    plan = {"title": "P", "exercises": [EXERCISE]}
    assert env.call(env.other_physio, "POST", f"{R}/{rid}/plan", json=plan).status_code == 201
    again = env.call(env.other_physio, "POST", f"{R}/{rid}/plan", json=plan)
    assert again.json()["error"]["code"] == "plan_exists"


def test_exercise_edit_keeps_past_answers_and_versions_in_step(env, db_session, monkeypatch):
    rid = env.referral("accepted")
    [exercise_id] = env.exercise_ids(rid)
    assert env.answer(exercise_id, FIRST).status_code == 201

    set_clock(monkeypatch, NOW + days(1))  # 07:00 Cairo on 2 March
    url = f"{R}/{rid}/plan/exercises/{exercise_id}"
    edited = env.call(env.physio, "PATCH", url, json={"repetitions": 15, "notes": "Slowly"})
    assert edited.json()["version"] == 2

    items = env.call(env.patient, "GET", f"{R}/{rid}/plan/occurrences?days=2").json()["items"]
    by_day = {item["scheduled_at"][:10]: item for item in items}
    old, new = by_day["2027-03-01"], by_day["2027-03-02"]
    assert (old["repetitions"], old["status"], old["schedule_version"]) == (10, "completed", 1)
    assert (new["repetitions"], new["notes"], new["schedule_version"]) == (15, "Slowly", 2)

    contents = db_session.scalars(
        select(ExerciseVersion).where(ExerciseVersion.exercise_id == exercise_id)
    ).all()
    schedules = db_session.scalars(
        select(ScheduleVersion).where(ScheduleVersion.source_id == exercise_id)
    ).all()
    pairs = sorted((c.version, c.effective_from, c.effective_to) for c in contents)
    assert pairs == sorted((s.version, s.effective_from, s.effective_to) for s in schedules)


def test_unchanged_edit_creates_no_version(env):
    rid = env.referral("accepted")
    [exercise_id] = env.exercise_ids(rid)
    url = f"{R}/{rid}/plan/exercises/{exercise_id}"
    same = env.call(env.physio, "PATCH", url, json={"repetitions": 10})
    assert same.json()["version"] == 1


def test_ended_exercise_has_no_future_occurrences(env, monkeypatch):
    rid = env.referral("accepted")
    [exercise_id] = env.exercise_ids(rid)
    ended = env.call(env.physio, "POST", f"{R}/{rid}/plan/exercises/{exercise_id}/end")
    assert ended.json()["is_active"] is False
    set_clock(monkeypatch, NOW + days(2))
    items = env.call(env.patient, "GET", f"{R}/{rid}/plan/occurrences?days=3").json()["items"]
    assert items == []
    again = env.call(env.physio, "PATCH", f"{R}/{rid}/plan/exercises/{exercise_id}", json={})
    assert again.json()["error"]["code"] == "exercise_ended"


def test_timezone_change_starts_new_exercise_versions(env, db_session):
    rid = env.referral("accepted")
    [exercise_id] = env.exercise_ids(rid)
    changed = env.call(
        env.patient, "PATCH", "/api/v1/profiles/me/patient", json={"timezone": "Europe/London"}
    )
    assert changed.status_code == 200, changed.text
    plan = env.call(env.patient, "GET", f"{R}/{rid}/plan").json()
    assert plan["exercises"][0]["version"] == 2
    latest = db_session.scalar(
        select(ScheduleVersion)
        .where(ScheduleVersion.source_id == exercise_id)
        .order_by(ScheduleVersion.version.desc())
    )
    assert latest.timezone == "Europe/London"


# --- answers (point E) ------------------------------------------------------------------------


def test_ratings_only_with_done(env):
    rid = env.referral("accepted")
    [exercise_id] = env.exercise_ids(rid)
    response = env.answer(exercise_id, response="skipped", pain_level=3)
    assert response.json()["error"]["code"] == "ratings_only_when_done"
    assert env.answer(exercise_id, response="skipped").status_code == 201


def test_answer_replay_and_final(env):
    rid = env.referral("accepted")
    [exercise_id] = env.exercise_ids(rid)
    body = {
        "exercise_id": exercise_id,
        "scheduled_at": FIRST.isoformat(),
        "response": "completed",
        "pain_level": 2,
        "client_operation_id": "11111111-1111-4111-8111-111111111111",
    }
    url = "/api/v1/adherence/exercises"
    assert env.call(env.patient, "POST", url, json=body).status_code == 201
    assert env.call(env.patient, "POST", url, json=body).status_code == 200
    changed = {**body, "pain_level": 3}
    assert env.call(env.patient, "POST", url, json=changed).json()["error"]["code"] == (
        "operation_id_reused"
    )
    second = env.answer(exercise_id, FIRST, response="skipped")
    assert second.json()["error"]["code"] == "already_answered"


def test_answer_window_and_occurrence_checks(env, monkeypatch):
    rid = env.referral("accepted")
    [exercise_id] = env.exercise_ids(rid)
    off_schedule = env.answer(exercise_id, FIRST + timedelta(minutes=30))
    assert off_schedule.json()["error"]["code"] == "not_an_occurrence"
    set_clock(monkeypatch, NOW + days(3))
    late = env.answer(exercise_id, FIRST)
    assert late.json()["error"]["code"] == "outside_answer_window"


def test_other_patient_cannot_answer(env):
    rid = env.referral("accepted")
    [exercise_id] = env.exercise_ids(rid)
    body = {
        "exercise_id": exercise_id,
        "scheduled_at": FIRST.isoformat(),
        "response": "completed",
        "client_operation_id": "22222222-2222-4222-8222-222222222222",
    }
    response = env.call(env.other_patient, "POST", "/api/v1/adherence/exercises", json=body)
    assert response.status_code == 404


def test_high_pain_is_flagged(env):
    rid = env.referral("accepted")
    [exercise_id] = env.exercise_ids(rid)
    env.answer(exercise_id, pain_level=7)
    item = env.call(env.physio, "GET", f"{R}/{rid}/plan/occurrences").json()["items"][0]
    assert item["high_pain"] is True


# --- reports (point F) ------------------------------------------------------------------------


def test_report_versions_and_comments_are_append_only(env, db_session):
    rid = env.referral("accepted")
    report = env.call(env.physio, "POST", f"{R}/{rid}/reports", json={"summary": "v1"}).json()
    url = f"{R}/{rid}/reports/{report['id']}"
    env.call(env.doctor, "POST", f"{url}/comments", json={"body": "Seen"})
    second = env.call(env.physio, "POST", f"{url}/versions", json={"summary": "v2"}).json()
    assert second["version_count"] == 2 and second["latest"]["summary"] == "v2"
    history = env.call(env.doctor, "GET", f"{url}/versions").json()["versions"]
    assert [v["summary"] for v in history] == ["v1", "v2"]

    for statement in (
        "UPDATE progress_report_versions SET summary = 'changed'",
        "DELETE FROM progress_report_versions",
        "UPDATE report_comments SET body = 'changed'",
        "DELETE FROM report_comments",
    ):
        with pytest.raises(DBAPIError, match="append-only"), db_session.begin_nested():
            db_session.execute(text(statement))


def test_only_the_referring_doctor_comments(env, audit_session):
    rid = env.referral("accepted")
    report = env.call(env.physio, "POST", f"{R}/{rid}/reports", json={"summary": "v1"}).json()
    url = f"{R}/{rid}/reports/{report['id']}/comments"
    refused = env.call(env.other_doctor, "POST", url, json={"body": "Hi"})
    assert refused.status_code == 403
    assert len(denials(audit_session, env.other_doctor.user.id)) == 1
    # The other doctor still reads (rehabilitation scope).
    assert env.call(env.other_doctor, "GET", f"{R}/{rid}/reports").status_code == 200


def test_final_report_while_completing(env):
    rid = env.referral("accepted")
    body = {"final_report": {"summary": "Goals met", "observations": "Walks 300 m"}}
    assert env.call(env.physio, "POST", f"{R}/{rid}/plan/complete", json=body).status_code == 200
    items = env.call(env.doctor, "GET", f"{R}/{rid}/reports").json()["items"]
    assert items[0]["report_type"] == "final_report"
    late = env.call(env.physio, "POST", f"{R}/{rid}/reports", json={"summary": "late"})
    assert late.json()["error"]["code"] == "plan_closed"


# --- reading is audited for providers ----------------------------------------------------------


def test_provider_reads_are_audited(env, db_session):
    rid = env.referral("accepted")
    env.call(env.doctor, "GET", f"{R}/{rid}/plan")
    env.call(env.physio, "GET", f"{R}/{rid}/plan")
    env.call(env.patient, "GET", f"{R}/{rid}/plan")
    actors = {e.actor_id for e in audit_events(db_session, resource_id=rid, action="record.viewed")}
    assert actors == {env.doctor.user.id, env.physio.user.id}
