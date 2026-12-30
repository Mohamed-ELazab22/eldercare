"""The Patient progress screen (FR-026; ADR-031 as amended on 2026-12-23).

Three parts for one patient, each shown only to whom it may be shown:
- weekly medication adherence (`medications` scope): the last 8 weeks, each 7 local
  days ending today; taken / skipped / not recorded kept separate, and the taken share
  of answered doses (Not Recorded is not answered, BR-010);
- exercise pain over time (`rehabilitation` scope): every Done answer with a pain rating
  in the same 8 weeks;
- daily mind exercises (`medical_records` scope, doctor only, M13, ADR-039): days played
  and share correct per week, the same 8 weeks; never to the patient themself or the
  physiotherapist;
- events, newest first: medication added, changed or stopped (`medications`), referral
  sent, accepted, completed, cancelled or rejected and progress reports
  (`rehabilitation`).

The doctor reaches it through /patients/{id}/progress (relationship checked by
core/access.py, parts by consent scope). The physiotherapist has no consent scopes of
their own: they reach it through /referrals/{id}/progress while the referral is accepted
by them, and see only the rehabilitation parts of that one referral, never medication
adherence (BR-003).
"""

import uuid
from collections import defaultdict
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from fastapi import Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import audit, clock
from app.core.access import has_active_consent, require_access, require_referral
from app.core.scopes import Scope
from app.modules.auth.models import User
from app.modules.dashboard.schemas import (
    PainPoint,
    PatientProgress,
    ProgressEvent,
    SharedParts,
    WeekAdherence,
)
from app.modules.dashboard.service import taken_percent
from app.modules.medications.models import DoctorMedication
from app.modules.medications.occurrence_listing import list_occurrences
from app.modules.mind.service import weekly_trend
from app.modules.profiles.models import ProviderProfile
from app.modules.rehab.common import audit_read
from app.modules.rehab.models import (
    Exercise,
    ExerciseAdherenceLog,
    ProgressReport,
    Referral,
    RehabPlan,
)
from app.modules.scheduling.versions import patient_timezone

WEEKS = 8

# Medication audit actions -> timeline event (the audit log is the only record of when a
# medication was changed; it holds ids only, so names come from the medication itself).
_MEDICATION_EVENTS = {
    "medication.created": "medication_added",
    "medication.updated": "medication_changed",
    "medication.product_linked": "medication_changed",
    "medication.stopped": "medication_stopped",
}


def _first_day(zone: ZoneInfo, now: datetime):
    today = now.astimezone(zone).date()
    return today, today - timedelta(days=7 * WEEKS - 1)


def _names(db: Session, ids: set[uuid.UUID]) -> dict[uuid.UUID, str]:
    if not ids:
        return {}
    return dict(
        db.execute(
            select(ProviderProfile.user_id, ProviderProfile.full_name).where(
                ProviderProfile.user_id.in_(ids)
            )
        ).all()
    )


def _weekly_adherence(
    db: Session, patient_id: uuid.UUID, zone: ZoneInfo, now: datetime, is_patient: bool
) -> list[WeekAdherence]:
    today, first = _first_day(zone, now)
    start = datetime.combine(first, time(0), tzinfo=zone)
    listed = list_occurrences(db, patient_id, start, now, now, shared_reminders_only=not is_patient)
    counts: list[dict[str, int]] = [defaultdict(int) for _ in range(WEEKS)]
    for item in listed:
        week = (item.scheduled_at.astimezone(zone).date() - first).days // 7
        counts[week][item.status] += 1
    weeks = []
    for index, c in enumerate(counts):
        week_start = first + timedelta(days=7 * index)
        weeks.append(
            WeekAdherence(
                week_start=week_start,
                week_end=week_start + timedelta(days=6),
                taken=c["taken"],
                skipped=c["skipped"],
                not_recorded=c["not_recorded"],
                taken_percent=taken_percent(c["taken"], c["skipped"]),
            )
        )
    return weeks


def _medication_events(db: Session, patient_id: uuid.UUID) -> list[ProgressEvent]:
    rows = db.scalars(
        select(audit.AuditLog).where(
            audit.AuditLog.resource_type == "doctor_medications",
            audit.AuditLog.action.in_(list(_MEDICATION_EVENTS)),
            audit.AuditLog.details["patient_id"].astext == str(patient_id),
        )
    ).all()
    medications = {
        m.id: m
        for m in db.scalars(
            select(DoctorMedication).where(DoctorMedication.patient_id == patient_id)
        )
    }
    names = _names(db, {row.actor_id for row in rows if row.actor_id})
    events = []
    for row in rows:
        medication = medications.get(row.resource_id)
        if medication is None:
            continue
        events.append(
            ProgressEvent(
                at=row.created_at,
                kind=_MEDICATION_EVENTS[row.action],
                label=medication.entered_name,
                actor_name=names.get(row.actor_id),
            )
        )
    return events


def _rehab_parts(
    db: Session, referrals: list[Referral], zone: ZoneInfo, now: datetime
) -> tuple[list[PainPoint], list[ProgressEvent]]:
    if not referrals:
        return [], []
    by_id = {r.id: r for r in referrals}
    plans = list(db.scalars(select(RehabPlan).where(RehabPlan.referral_id.in_(list(by_id)))))
    plan_referral = {p.id: p.referral_id for p in plans}
    _, first = _first_day(zone, now)
    start = datetime.combine(first, time(0), tzinfo=zone)

    pain: list[PainPoint] = []
    if plans:
        rows = db.execute(
            select(ExerciseAdherenceLog, Exercise.name, Exercise.plan_id)
            .join(Exercise, Exercise.id == ExerciseAdherenceLog.exercise_id)
            .where(
                Exercise.plan_id.in_(list(plan_referral)),
                ExerciseAdherenceLog.pain_level.is_not(None),
                ExerciseAdherenceLog.scheduled_at >= start,
            )
            .order_by(ExerciseAdherenceLog.scheduled_at)
        ).all()
        pain = [
            PainPoint(
                scheduled_at=log.scheduled_at,
                pain_level=log.pain_level,
                exercise_name=name,
                referral_id=plan_referral[plan_id],
            )
            for log, name, plan_id in rows
        ]

    names = _names(db, {r.doctor_id for r in referrals} | {r.physiotherapist_id for r in referrals})
    events: list[ProgressEvent] = []
    for r in referrals:
        physio = names.get(r.physiotherapist_id)

        def add(at, kind, actor, referral=r, label=physio):
            if at is not None:
                events.append(
                    ProgressEvent(
                        at=at, kind=kind, label=label, actor_name=actor, referral_id=referral.id
                    )
                )

        add(r.created_at, "referral_sent", names.get(r.doctor_id))
        add(r.accepted_at, "referral_accepted", physio)
        if r.status in ("completed", "cancelled", "rejected"):
            add(r.closed_at, f"referral_{r.status}", None)
    if plans:
        for report in db.scalars(
            select(ProgressReport).where(ProgressReport.plan_id.in_(list(plan_referral)))
        ):
            events.append(
                ProgressEvent(
                    at=report.created_at,
                    kind="report_added",
                    label=report.report_type,
                    actor_name=names.get(report.physiotherapist_id),
                    referral_id=plan_referral[report.plan_id],
                )
            )
    return pain, events


def _newest_first(events: list[ProgressEvent]) -> list[ProgressEvent]:
    return sorted(events, key=lambda e: e.at, reverse=True)


def patient_progress(
    db: Session, user: User, patient_id: uuid.UUID, request: Request
) -> PatientProgress:
    """The doctor (or the patient themself). Parts the patient has not shared with this
    doctor are None, not an error: the screen says they are not shared."""
    relationship = require_access(db, user, patient_id, None, "read", request)
    is_patient = relationship is None
    medications = is_patient or has_active_consent(db, relationship.id, Scope.MEDICATIONS)
    rehabilitation = is_patient or has_active_consent(db, relationship.id, Scope.REHABILITATION)
    medical_records = is_patient or has_active_consent(db, relationship.id, Scope.MEDICAL_RECORDS)
    timezone = patient_timezone(db, patient_id)
    zone = ZoneInfo(timezone)
    now = clock.now()

    events: list[ProgressEvent] = []
    adherence = None
    if medications:
        adherence = _weekly_adherence(db, patient_id, zone, now, is_patient)
        events += _medication_events(db, patient_id)
    pain = None
    if rehabilitation:
        referrals = list(db.scalars(select(Referral).where(Referral.patient_id == patient_id)))
        pain, rehab_events = _rehab_parts(db, referrals, zone, now)
        events += rehab_events
    mind = None
    if medical_records and not is_patient:
        mind = weekly_trend(db, patient_id, _first_day(zone, now)[1], WEEKS)
    if not is_patient:
        audit.record(
            db,
            actor_id=user.id,
            action="record.viewed",
            resource_type="patient",
            resource_id=patient_id,
            details={"section": "progress"},
        )
        db.commit()
    return PatientProgress(
        patient_id=patient_id,
        timezone=timezone,
        shared=SharedParts(
            medications=medications,
            rehabilitation=rehabilitation,
            medical_records=medical_records,
        ),
        adherence=adherence,
        pain=pain,
        mind=mind,
        events=_newest_first(events),
    )


def referral_progress(
    db: Session, user: User, referral_id: uuid.UUID, request: Request
) -> PatientProgress:
    """The physiotherapist of an accepted referral: pain and events of this referral."""
    referral, _ = require_referral(db, user, referral_id, "read_progress", request)
    timezone = patient_timezone(db, referral.patient_id)
    pain, events = _rehab_parts(db, [referral], ZoneInfo(timezone), clock.now())
    audit_read(db, user, referral, "progress")
    return PatientProgress(
        patient_id=referral.patient_id,
        timezone=timezone,
        shared=SharedParts(medications=False, rehabilitation=True),
        adherence=None,
        pain=pain,
        events=_newest_first(events),
    )
