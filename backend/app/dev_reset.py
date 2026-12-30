"""Development-only reset of demo activity (M2 decision 9 and answer B; M3 decision 10;
M4 decision 9; M5; M6).

Deletes ALL invitations, care relationships, consents, medical records, documents (rows
and their stored files), medications, personal reminders, schedule versions, adherence
answers, safety checks, referrals, rehabilitation plans, exercises, exercise answers,
progress reports, food check-ins and answers (M11), mind exercise results (M13) and
audit log entries, so the demo can start again from the seeded users. Users and
profiles are kept, and so is the imported catalog (DDInter data and the brand list):
re-importing it is a separate step.

Run from backend/ with the virtual environment active:

    python -m app.dev_reset --confirm-delete-demo-activity

It refuses to run unless all three hold:
- ENVIRONMENT is not "production";
- the database host is localhost or 127.0.0.1 (a forgotten ENVIRONMENT on a server
  defaults to "development", so the host is checked too);
- the confirmation flag is given.

Only files listed in medical_documents are deleted, one by one; the storage folder itself
and anything else in it are never touched.

The audit log is append-only: a trigger blocks UPDATE and DELETE. TRUNCATE is a different
statement that the row trigger does not see; this command is the only place that uses it.
"""

import argparse
import sys
from collections.abc import Sequence

from sqlalchemy import select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.adapters.storage import StorageService, get_storage
from app.core.config import get_settings
from app.core.database import get_session_factory
from app.modules.instructions.models import VoiceRecording
from app.modules.records.models import MedicalDocument

CONFIRM_FLAG = "--confirm-delete-demo-activity"
LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1"})
TABLES = (
    # M13
    "mind_exercise_results",
    # M11
    "food_checkin_items",
    "food_checkins",
    "food_settings",
    # M8
    "notifications",
    # M7
    "ai_draft_runs",
    "transcripts",
    "voice_recordings",
    "instruction_versions",
    "instructions",
    # M6 (children first; TRUNCATE of one statement handles the order anyway)
    "report_comments",
    "progress_report_versions",
    "progress_reports",
    "exercise_adherence_logs",
    "exercise_versions",
    "exercises",
    "rehab_plans",
    "referral_document_shares",
    "referrals",
    "safety_check_findings",
    "safety_checks",
    "medication_adherence_logs",
    "schedule_versions",
    "personal_reminders",
    "doctor_medication_ingredients",  # M10-E
    "doctor_medications",
    "medical_documents",
    "vital_signs",
    "allergies",
    "diagnoses",
    "medical_history",
    "consent_records",
    "care_relationships",
    "connection_invitations",
    "audit_logs",
)


def refusal_reason(environment: str, database_url: str, confirmed: bool) -> str | None:
    """Why the reset must not run, or None when it may."""
    if environment == "production":
        return "ENVIRONMENT is production."
    host = make_url(database_url).host
    if host not in LOCAL_HOSTS:
        return f"the database host is {host!r}, not localhost or 127.0.0.1."
    if not confirmed:
        return f"add {CONFIRM_FLAG} to confirm that all demo activity will be deleted."
    return None


def reset(db: Session) -> list[str]:
    """TRUNCATE the activity tables and return the storage keys of the deleted documents
    and voice recordings.
    The caller commits, then deletes those files (after the commit, so a failed reset
    never leaves rows without their files)."""
    keys = list(db.scalars(select(MedicalDocument.storage_key)))
    keys += db.scalars(
        select(VoiceRecording.storage_key).where(VoiceRecording.storage_key.is_not(None))
    )
    db.execute(text(f"TRUNCATE {', '.join(TABLES)}"))
    return keys


def delete_files(storage: StorageService, keys: list[str]) -> int:
    """Delete the stored files; returns how many could not be deleted."""
    failed = 0
    for key in keys:
        try:
            storage.delete(key)
        except OSError:
            failed += 1
    return failed


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description="Delete all invitations, relationships, consents, medical records, "
        "documents, medications, reminders, adherence answers, safety checks and audit "
        "entries (local development only). The imported catalog is kept."
    )
    parser.add_argument(CONFIRM_FLAG, dest="confirmed", action="store_true")
    args = parser.parse_args(argv)

    settings = get_settings()
    reason = refusal_reason(settings.environment, settings.database_url, args.confirmed)
    if reason is not None:
        sys.exit(f"Refusing to reset: {reason}")
    with get_session_factory()() as db:
        keys = reset(db)
        db.commit()
    failed = delete_files(get_storage(), keys)
    print(
        "Deleted all invitations, care relationships, consents, medical records, "
        "documents, medications, personal reminders, adherence answers, safety checks and "
        "audit log entries. The imported catalog is unchanged."
    )
    print(f"Deleted {len(keys) - failed} stored file(s). Users and profiles are unchanged.")
    if failed:
        sys.exit(f"{failed} stored file(s) could not be deleted from {settings.storage_dir}.")


if __name__ == "__main__":
    main()
