"""Voice instructions (M7 PR 3; FR-058–FR-064, NFR-010, NFR-011).

Only fake adapters are used (rule 7): FakeAsr for speech recognition and FakeLlm for the
structuring step, so no audio or text leaves the test. The background job runs inside the
request in TestClient, on the test's own database session.

Uses the M6 set-up (tests/rehab_setup.py): the patient is "Patient Rehab", the referring
doctor has all scopes and an accepted referral to the physiotherapist.
"""

from contextlib import nullcontext
from datetime import timedelta

import pytest
import sqlalchemy as sa
from sqlalchemy.exc import DBAPIError

from app.adapters.asr import FakeAsr, NoAsr, get_asr
from app.adapters.llm import FakeLlm, get_llm
from app.core import audit
from app.modules.instructions import voice
from app.modules.instructions.models import (
    AiDraftRun,
    Instruction,
    InstructionVersion,
    Transcript,
    VoiceRecording,
)
from app.modules.instructions.router import get_voice_sessions
from app.modules.safety.models import CatalogProduct
from tests.conftest import denials
from tests.rehab_setup import NOW, build, set_clock

# A few bytes that look like an M4A file (the "ftyp" box); FakeAsr never decodes them.
M4A = b"\x00\x00\x00\x18ftypM4A \x00\x00\x00\x00M4A isom" + b"\x00" * 64
# "كارديو براند" is the synthetic brand Cardiobrand (tests/fixtures), split in two words
# as speech recognition often splits a medicine name.
SPOKEN = "المريض Patient Rehab ياخد كارديو براند عشرين مللي مرة في اليوم بعد الفطار"
DRAFT = {
    "goals": "",
    "patient_instructions": "كونكور ٢.٥ مللي مرة يوميًا بعد الفطار",
    "rehab_instructions": "",
    "precautions": "",
}
CALLERS = (
    "anonymous",
    "patient",
    "doctor",
    "other_doctor",
    "no_scope_doctor",
    "physio",
    "other_physio",
    "other_patient",
)


@pytest.fixture
def env(app, client, create_user, create_doctor, make_relationship, db_session, monkeypatch):
    env = build(client, create_user, create_doctor, make_relationship, db_session, monkeypatch)
    env.rid = env.referral("accepted")
    env.asr = FakeAsr(text=SPOKEN)
    env.llm = FakeLlm(drafts=[DRAFT])
    app.dependency_overrides[get_asr] = lambda: env.asr
    app.dependency_overrides[get_llm] = lambda: env.llm
    app.dependency_overrides[get_voice_sessions] = lambda: lambda: nullcontext(db_session)
    env.app = app
    env.db = db_session
    env.voice_url = f"/api/v1/patients/{env.patient.user.id}/instructions/voice"

    def record(who=None, recipient="patient", referral_id=None, data=M4A, duration=40):
        form = {"recipient": recipient, "duration_seconds": str(duration)}
        if referral_id is not None:
            form["referral_id"] = str(referral_id)
        return env.call(
            who or env.doctor,
            "POST",
            env.voice_url,
            data=form,
            files={"file": ("note.m4a", data, "audio/mp4")},
        )

    def recorded(**kwargs):
        response = record(**kwargs)
        assert response.status_code == 202, response.text
        return response.json()["instruction"]["id"]

    def state(iid):
        response = env.call(env.doctor, "GET", f"/api/v1/instructions/{iid}/voice")
        assert response.status_code == 200, response.text
        return response.json()

    def instruction(iid, who=None):
        return env.call(who or env.doctor, "GET", f"/api/v1/instructions/{iid}")

    def recording(iid):
        return env.db.scalar(sa.select(VoiceRecording).where(VoiceRecording.instruction_id == iid))

    def runs(iid):
        return env.db.scalars(
            sa.select(AiDraftRun)
            .join(VoiceRecording, VoiceRecording.id == AiDraftRun.recording_id)
            .where(VoiceRecording.instruction_id == iid)
            .order_by(AiDraftRun.created_at)
        ).all()

    env.record, env.recorded, env.state, env.runs = record, recorded, state, runs
    env.instruction, env.recording = instruction, recording
    return env


def approve(env, iid, content=None):
    return env.call(
        env.doctor,
        "POST",
        f"/api/v1/instructions/{iid}/approve",
        json={"content": content or {"patient_instructions": "Concor 2.5 mg once daily"}},
    )


# --- the flow ---------------------------------------------------------------------------


def test_recording_becomes_a_draft_only_the_doctor_sees(env):
    response = env.record()
    assert response.status_code == 202, response.text
    body = response.json()
    assert body["voice"]["status"] == "uploaded"  # processing runs after the answer
    iid = body["instruction"]["id"]
    assert body["instruction"]["origin"] == "voice_ai"
    assert body["instruction"]["status"] == "draft"

    state = env.state(iid)
    assert state["status"] == "draft_ready"
    assert state["transcript"] == SPOKEN
    assert state["transcript_edited"] is False
    assert state["asr_model"] == "fake-asr"
    assert state["audio_available"] is True

    mine = env.instruction(iid).json()
    assert mine["status"] == "draft"
    assert mine["current"] is None  # nothing delivered
    assert mine["draft"]["content"]["patient_instructions"] == DRAFT["patient_instructions"]
    assert mine["draft"]["content"]["goals"] is None  # blank fields are stored as null
    assert mine["draft"]["is_approved"] is False

    # FR-063: the recipient never sees a draft.
    assert env.instruction(iid, env.patient).status_code == 403
    items = env.call(env.patient, "GET", f"/api/v1/patients/{env.patient.user.id}/instructions")
    assert iid not in [i["id"] for i in items.json()["items"]]


def test_the_llm_never_receives_the_patient_name_and_gets_catalog_hints(env, synthetic_catalog):
    env.recorded()
    [call] = [c for c in env.llm.calls if c[0] == "structure_instruction"]
    _, text, recipient, hints = call
    assert "Patient" not in text and "Rehab" not in text
    assert text.count("[PATIENT]") == 2
    assert recipient == "patient"
    assert "Cardiobrand (كارديوبراند)" in hints  # the M5 matcher, on the joined words
    assert env.asr.seen == [M4A]  # the audio went to the (local) speech adapter only


def test_a_badly_misheard_name_still_gets_the_whole_catalog_as_hints(env, synthetic_catalog):
    # Phone test: "جلوكوفاج" was transcribed "كلكوفج" (about 71 points against the
    # catalog name, no clear lead), so the old score filter sent no hint at all.
    env.asr.text = "كلكوفج خمسمية مللي قرص مرتين في اليوم بعد الأكل"
    env.recorded()
    [call] = [c for c in env.llm.calls if c[0] == "structure_instruction"]
    hints = call[3]
    every_brand = {
        f"{p.brand_name_en} ({p.brand_name_ar})"
        for p in env.db.scalars(
            sa.select(CatalogProduct).where(
                CatalogProduct.kind == "brand", CatalogProduct.is_active.is_(True)
            )
        )
    }
    assert len(every_brand) == 6  # the synthetic list; its import deactivates the rest
    assert set(hints) == every_brand
    assert list(hints) == sorted(hints)  # a stable order, the same for every transcript


def test_redact_names_handles_case_and_whole_words():
    assert voice.redact_names("mona and MONA, not Monalisa", "Mona Ali") == (
        "[PATIENT] and [PATIENT], not Monalisa"
    )
    redacted = voice.redact_names("نادية حسن تاخد الدوا", "نادية حسن")
    assert redacted == "[PATIENT] [PATIENT] تاخد الدوا"


def _told(env, iid) -> list[str]:
    """Notification types that point to this instruction (M8)."""
    from app.modules.notifications.models import Notification

    rows = env.db.scalars(sa.select(Notification).where(Notification.reference_id == iid))
    return [row.type for row in rows]


def test_approval_delivers_the_final_text_and_freezes_it(env):
    iid = env.recorded()
    assert _told(env, iid) == []  # a draft is not delivered, so nobody is told
    response = approve(env, iid)
    assert _told(env, iid) == ["instruction_delivered"]
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "approved"
    assert body["draft"] is None
    assert body["current"]["content"]["patient_instructions"] == "Concor 2.5 mg once daily"
    assert body["current"]["version_number"] == 1

    seen = env.instruction(iid, env.patient).json()
    assert seen["current"]["content"]["patient_instructions"] == "Concor 2.5 mg once daily"
    assert seen["history"] is None and seen["draft"] is None
    assert env.recording(iid).finalized_at == NOW

    # Approved once: no second approval, no draft edits; changes are new versions.
    assert approve(env, iid).json()["error"]["code"] == "instruction_not_draft"
    revised = env.call(
        env.doctor,
        "POST",
        f"/api/v1/instructions/{iid}/versions",
        json={"content": {"patient_instructions": "Concor 5 mg once daily"}},
    )
    assert revised.status_code == 201
    assert revised.json()["current"]["version_number"] == 2

    version = env.db.scalar(
        sa.select(InstructionVersion).where(InstructionVersion.instruction_id == iid).limit(1)
    )
    with pytest.raises(DBAPIError, match="immutable"):
        env.db.execute(
            sa.update(InstructionVersion)
            .where(InstructionVersion.id == version.id)
            .values(content={"goals": "changed"})
        )
        env.db.flush()


def test_editing_the_draft_keeps_it_a_draft(env):
    iid = env.recorded()
    response = env.call(
        env.doctor,
        "PUT",
        f"/api/v1/instructions/{iid}/draft",
        json={"content": {"patient_instructions": "Edited", "precautions": "Stop if dizzy"}},
    )
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "draft"
    assert response.json()["draft"]["content"]["precautions"] == "Stop if dizzy"
    assert env.instruction(iid, env.patient).status_code == 403


def test_a_dropped_dose_time_is_a_warning_on_the_draft(env):
    # Phone test: "الصبح" was said but not written. The doctor is warned; approving is
    # still allowed (ADR-004).
    env.asr.text = "كونكور خمسة مللي قرص مرة في اليوم الصبح"
    env.llm.drafts = [{**DRAFT, "patient_instructions": "كونكور مرة واحدة في اليوم خمسة ميلي"}]
    iid = env.recorded()
    assert env.state(iid)["missing_terms"] == ["الصبح"]

    # The doctor adds it and saves: the warning follows the saved draft.
    response = env.call(
        env.doctor,
        "PUT",
        f"/api/v1/instructions/{iid}/draft",
        json={"content": {"patient_instructions": "كونكور ٥ مللي مرة في اليوم الصبح"}},
    )
    assert response.status_code == 200, response.text
    assert env.state(iid)["missing_terms"] == []


def test_a_warning_never_blocks_approval(env):
    env.asr.text = "كونكور خمسة مللي الصبح"
    env.llm.drafts = [{**DRAFT, "patient_instructions": "كونكور مللي"}]
    iid = env.recorded()
    assert env.state(iid)["missing_terms"] == ["خمسة", "الصبح"]
    response = approve(env, iid, {"patient_instructions": "كونكور مللي"})
    assert response.status_code == 200, response.text
    assert env.instruction(iid, env.patient).status_code == 200
    assert env.state(iid)["missing_terms"] == []  # no draft any more


def test_a_clean_draft_has_no_warning(env):
    env.asr.text = "كونكور خمسة مللي الصبح"
    env.llm.drafts = [{**DRAFT, "patient_instructions": "كونكور 5 ملجم صباحًا"}]
    iid = env.recorded()
    assert env.state(iid)["missing_terms"] == []


def test_corrected_transcript_makes_the_draft_again(env):
    iid = env.recorded()
    env.llm.drafts = [DRAFT, {**DRAFT, "precautions": "Stop if dizzy"}]
    response = env.call(
        env.doctor,
        "POST",
        f"/api/v1/instructions/{iid}/voice/restructure",
        json={"transcript": "Concor 2.5 mg daily. Stop if dizzy."},
    )
    assert response.status_code == 202, response.text
    state = env.state(iid)
    assert state["status"] == "draft_ready"
    assert state["transcript"] == "Concor 2.5 mg daily. Stop if dizzy."
    assert state["raw_transcript"] == SPOKEN
    assert state["transcript_edited"] is True
    assert env.llm.calls[-1][1] == "Concor 2.5 mg daily. Stop if dizzy."
    draft = env.instruction(iid).json()["draft"]
    assert draft["version_number"] == 1  # the draft is replaced, not stacked
    assert draft["content"]["precautions"] == "Stop if dizzy"
    assert env.asr.calls == 1  # no second transcription


def test_rejecting_discards_the_draft(env):
    iid = env.recorded()
    response = env.call(env.doctor, "POST", f"/api/v1/instructions/{iid}/reject")
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "rejected"
    assert env.instruction(iid, env.patient).status_code == 403
    assert approve(env, iid).json()["error"]["code"] == "instruction_not_draft"
    assert env.recording(iid).finalized_at == NOW
    assert _told(env, iid) == []


def test_physiotherapist_draft_needs_the_referral_to_stay_accepted(env):
    iid = env.recorded(recipient="physiotherapist", referral_id=env.rid)
    assert env.llm.calls[-1][2] == "physiotherapist"
    assert env.instruction(iid, env.physio).status_code == 403  # still a draft
    assert env.call(env.patient, "POST", f"/api/v1/referrals/{env.rid}/end").status_code == 200
    response = approve(env, iid, {"rehab_instructions": "Quadriceps sets"})
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "referral_not_accepted"


# --- failures (FR-064) ------------------------------------------------------------------


def test_speech_failure_can_be_retried(env):
    env.asr.fail = "asr_failed"
    iid = env.recorded()
    state = env.state(iid)
    assert (state["status"], state["error_stage"], state["error_code"]) == (
        "failed",
        "transcription",
        "asr_failed",
    )
    env.asr.fail = None
    response = env.call(env.doctor, "POST", f"/api/v1/instructions/{iid}/voice/retry")
    assert response.status_code == 202, response.text
    assert env.state(iid)["status"] == "draft_ready"
    assert env.asr.calls == 2


def test_silence_is_a_failure(env):
    env.asr.text = "   "
    state = env.state(env.recorded())
    assert (state["status"], state["error_code"]) == ("failed", "no_speech")


def test_invalid_llm_answer_is_asked_once_more_then_fails(env):
    env.llm.drafts = [{"goals": 3}]
    iid = env.recorded()
    state = env.state(iid)
    assert (state["status"], state["error_stage"], state["error_code"]) == (
        "failed",
        "structuring",
        "llm_invalid_output",
    )
    runs = env.runs(iid)
    assert [r.valid for r in runs] == [False, False]
    assert {r.prompt_version for r in runs} == {"m7-2"}

    # Retrying re-runs only the structuring step.
    env.llm.drafts = [DRAFT]
    env.call(env.doctor, "POST", f"/api/v1/instructions/{iid}/voice/retry")
    assert env.state(iid)["status"] == "draft_ready"
    assert env.asr.calls == 1


def test_second_answer_is_used_when_the_first_is_invalid(env):
    env.llm.drafts = [{"wrong": "x"}, DRAFT]
    iid = env.recorded()
    assert env.state(iid)["status"] == "draft_ready"
    runs = env.runs(iid)
    assert sorted(r.valid for r in runs) == [False, True]


def test_an_empty_draft_is_a_failure(env):
    env.llm.drafts = [dict.fromkeys(DRAFT, "")]
    state = env.state(env.recorded())
    assert (state["status"], state["error_code"]) == ("failed", "draft_empty")


def test_llm_error_is_a_failure(env):
    env.llm.fail = True
    state = env.state(env.recorded())
    assert (state["status"], state["error_stage"], state["error_code"]) == (
        "failed",
        "structuring",
        "llm_failed",
    )


def test_a_run_that_stopped_shows_as_interrupted_and_can_be_retried(env, monkeypatch):
    iid = env.recorded()
    rec = env.recording(iid)
    rec.status = "transcribing"
    rec.updated_at = NOW
    env.db.commit()
    # Still recent: processing, and the doctor waits.
    assert env.state(iid)["status"] == "transcribing"
    response = env.call(env.doctor, "POST", f"/api/v1/instructions/{iid}/voice/retry")
    assert response.json()["error"]["code"] == "voice_not_failed"
    assert approve(env, iid).json()["error"]["code"] == "voice_processing"
    # Ten minutes without progress: shown as failed, and retry is allowed.
    set_clock(monkeypatch, NOW + timedelta(minutes=11))
    state = env.state(iid)
    assert (state["status"], state["error_code"]) == ("failed", "interrupted")
    response = env.call(env.doctor, "POST", f"/api/v1/instructions/{iid}/voice/retry")
    assert response.status_code == 202, response.text
    assert env.state(iid)["status"] == "draft_ready"


def test_a_result_is_dropped_when_the_recording_changed_meanwhile(env):
    """The doctor retried (or rejected) while a slow run was still going: the slow run's
    result must not overwrite the newer state."""
    db = env.db

    class SlowAsr(FakeAsr):
        def transcribe(self, audio):
            rec = db.scalar(
                sa.select(VoiceRecording).order_by(VoiceRecording.created_at.desc()).limit(1)
            )
            rec.updated_at = NOW + timedelta(seconds=1)  # what a retry would do
            db.commit()
            return super().transcribe(audio)

    env.asr = SlowAsr(text=SPOKEN)
    iid = env.recorded()
    rec = env.recording(iid)
    assert db.scalar(sa.select(Transcript).where(Transcript.recording_id == rec.id)) is None
    assert env.recording(iid).status == "transcribing"


def test_voice_is_refused_when_not_configured(env):
    env.asr = NoAsr()
    response = env.record()
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "voice_not_configured"
    mine = (
        sa.select(sa.func.count())
        .select_from(Instruction)
        .where(Instruction.patient_id == env.patient.user.id, Instruction.origin == "voice_ai")
    )
    assert env.db.scalar(mine) == 0


@pytest.mark.parametrize(
    ("kwargs", "status", "code"),
    [
        ({"data": b"%PDF-1.4 not audio at all"}, 415, "unsupported_audio"),
        ({"duration": 301}, 422, "validation_error"),
        ({"recipient": "physiotherapist"}, 422, "validation_error"),
    ],
)
def test_upload_is_validated(env, kwargs, status, code):
    response = env.record(**kwargs)
    assert response.status_code == status, response.text
    assert response.json()["error"]["code"] == code


def test_recording_over_25_mb_is_refused(env):
    response = env.record(data=M4A + b"\x00" * (25 * 1024 * 1024))
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "file_too_large"


def test_patient_referral_id_is_refused(env):
    response = env.record(referral_id=env.rid)
    assert response.status_code == 422


# --- audio retention (NFR-011) and audit ------------------------------------------------


def test_audio_is_deleted_30_days_after_approval(env, storage, storage_root, monkeypatch):
    iid = env.recorded()
    approve(env, iid)
    key = env.recording(iid).storage_key
    assert (storage_root / key).exists()

    set_clock(monkeypatch, NOW + timedelta(days=29))
    assert voice.purge_expired_audio(env.db, storage) == 0
    set_clock(monkeypatch, NOW + timedelta(days=31))
    # The next upload purges it (the command does the same).
    env.recorded()
    rec = env.recording(iid)
    assert rec.storage_key is None and rec.audio_deleted_at is not None
    assert not (storage_root / key).exists()
    assert env.state(iid)["audio_available"] is False
    # The transcript and the delivered text stay.
    assert env.state(iid)["transcript"] == SPOKEN
    assert env.instruction(iid, env.patient).status_code == 200


def test_voice_steps_are_audited_without_content(env):
    iid = env.recorded()
    approve(env, iid)
    rows = env.db.scalars(
        sa.select(audit.AuditLog)
        .where(audit.AuditLog.resource_id == iid)
        .order_by(audit.AuditLog.created_at)
    ).all()
    assert [r.action for r in rows] == ["instruction.recorded", "instruction.delivered"]
    for row in rows:
        assert set(row.details) <= {"patient_id", "recipient", "version"}


# --- permission matrix: only the author doctor handles a voice instruction ---------------

DOCTOR_ONLY = (401, 403, None, 403, 403, 403, 403, 403)
MATRIX = [
    ("POST", "upload", (401, 403, 202, 202, 202, 403, 403, 403)),
    ("GET", "/api/v1/instructions/{iid}/voice", DOCTOR_ONLY),
    ("POST", "/api/v1/instructions/{iid}/voice/retry", DOCTOR_ONLY),
    ("POST", "/api/v1/instructions/{iid}/voice/restructure", DOCTOR_ONLY),
    ("PUT", "/api/v1/instructions/{iid}/draft", DOCTOR_ONLY),
    ("POST", "/api/v1/instructions/{iid}/approve", DOCTOR_ONLY),
    ("POST", "/api/v1/instructions/{iid}/reject", DOCTOR_ONLY),
    ("GET", "/api/v1/instructions/{iid}", DOCTOR_ONLY),
]
# What the author gets (access passes; then the state rules apply).
AUTHOR = {
    "/api/v1/instructions/{iid}/voice": 200,
    "/api/v1/instructions/{iid}/voice/retry": 409,  # not failed
    "/api/v1/instructions/{iid}/voice/restructure": 202,
    "/api/v1/instructions/{iid}/draft": 200,
    "/api/v1/instructions/{iid}/approve": 200,
    "/api/v1/instructions/{iid}/reject": 200,
    "/api/v1/instructions/{iid}": 200,
}
CASES = [
    pytest.param(
        method,
        path,
        caller,
        expected[i] if expected[i] is not None else AUTHOR[path],
        id=f"{method} {path} as {caller}",
    )
    for method, path, expected in MATRIX
    for i, caller in enumerate(CALLERS)
]


@pytest.mark.parametrize(("method", "path", "caller", "expected"), CASES)
def test_voice_permission_matrix(env, audit_session, method, path, caller, expected):
    iid = env.recorded()
    who = None if caller == "anonymous" else getattr(env, caller)
    if path == "upload":
        if who is None:
            response = env.call(None, "POST", env.voice_url)
        else:
            response = env.record(who=who)
    else:
        bodies = {
            "/api/v1/instructions/{iid}/voice/restructure": {"transcript": "Concor daily"},
            "/api/v1/instructions/{iid}/draft": {"content": {"goals": "x"}},
            "/api/v1/instructions/{iid}/approve": {"content": {"goals": "x"}},
        }
        response = env.call(who, method, path.format(iid=iid), json=bodies.get(path))
    assert response.status_code == expected, response.text
    if who is not None:
        assert len(denials(audit_session, who.user.id)) == (1 if expected == 403 else 0)
