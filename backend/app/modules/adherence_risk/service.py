"""The doctor's "May need a follow-up this week" list (FR-090–FR-094; ADR-040).

An early-warning aid trained on synthetic data, not a validated clinical score. For each
patient who shares `medications` with the doctor now, from the last 28 local days of
adherence (doctor medications and shared reminders, as on the doctor home):
- too few answers in the last 7 days → "not enough data", never low risk (FR-092);
- otherwise the model's probability of a low-adherence week next (under 70% of answered
  doses taken). At or above the threshold: Moderate; at or above `higher`: Higher.

If the model did not pass its rule (`model.json` mode "baseline"), the list uses the simple
rule "last week under 70%" with that reason instead (FR-094).

Nothing is stored. Each listed patient is audited as read, like the doctor home lists.
"""

import json
import uuid
from datetime import date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import audit, clock
from app.core.access import has_active_consent
from app.core.scopes import Scope
from app.modules.adherence_risk import features as F
from app.modules.adherence_risk.schemas import FollowUpList, FollowUpPatient, Reason
from app.modules.auth.models import User
from app.modules.care.models import CareRelationship, RelationshipStatus
from app.modules.medications.occurrence_listing import list_occurrences
from app.modules.profiles.models import PatientProfile
from app.modules.scheduling.versions import patient_timezone

MODEL = json.loads((Path(__file__).parent / "model.json").read_text(encoding="utf-8"))
HISTORY_DAYS = 28

# The direction in which each feature means more risk. A feature is given as a reason only
# when it pushes this patient's risk up AND the model's weight points this way, so a reason
# sentence ("Evening doses are skipped more often") is always true and makes sense.
RISK_DIRECTION = {
    "taken_7d": -1,
    "taken_28d": -1,
    "skipped_7d": 1,
    "answer_rate_7d": -1,
    "evening_skip_28d": 1,
    "weekend_skip_28d": 1,
    "delay_hours_7d": 1,
    "medicines_7d": 1,
    "doses_per_day_7d": 1,
}


def _percent(share: float) -> int:
    """Rounded down, like the doctor home's shares (69.9% shows as 69)."""
    return int(100 * share + 1e-9)


def _reason(name: str, f: dict[str, float]) -> Reason:
    """The numbers each reason sentence shows."""
    if name in ("taken_7d", "taken_28d", "answer_rate_7d", "evening_skip_28d", "weekend_skip_28d"):
        return Reason(code=name, value=_percent(f[name]))
    if name in ("delay_hours_7d", "doses_per_day_7d"):
        return Reason(code=name, value=round(f[name]))
    return Reason(code=name, value=int(f[name]))


def contributions(f: dict[str, float], model: dict) -> tuple[dict[str, float], dict[str, float]]:
    """Each feature's push on this patient's risk (weight × standardised value), and the
    weight per unit of the feature, for choosing reasons.

    `trend` is exactly taken_7d − taken_28d, so on its own its weight cannot be read: the
    three weights share one effect. Its part is moved, exactly, onto the two shares it is
    made of, so a reason about last week's or the last 4 weeks' share shows that share's
    whole effect. The probability is unchanged; `trend` is then never a reason."""
    params = {
        name: (mean, scale, weight)
        for name, mean, scale, weight in zip(
            model["features"], model["mean"], model["scale"], model["coef"], strict=True
        )
    }
    per_unit = {name: weight / scale for name, (_, scale, weight) in params.items()}
    push = {name: per_unit[name] * (f[name] - mean) for name, (mean, _, _) in params.items()}
    if "trend" in params:
        k = per_unit.pop("trend")
        push.pop("trend")
        for name, sign in (("taken_7d", 1), ("taken_28d", -1)):
            per_unit[name] += sign * k
            push[name] += sign * k * (f[name] - params[name][0])
    return push, per_unit


def assess(f: dict[str, float], model: dict = MODEL) -> tuple[str, list[Reason]] | None:
    """(level, reasons) for a scored patient, or None when they are not listed."""
    if model["mode"] == "baseline":
        if not F.baseline_flag(f):
            return None
        return "higher", [Reason(code="baseline_last_week", value=_percent(f["taken_7d"]))]
    probability = F.score(f, model).probability
    if probability < model["threshold"]:
        return None
    push, per_unit = contributions(f, model)
    ranked = sorted(push, key=lambda name: -push[name])
    reasons = [
        _reason(name, f)
        for name in ranked
        if push[name] > 0 and per_unit[name] * RISK_DIRECTION[name] > 0
    ][:3]
    if not reasons:
        # Every push up came from a feature whose weight points the unexpected way; show
        # the plainest fact instead of no reason at all.
        reasons = [_reason("taken_7d", f)]
    level = "higher" if probability >= model["higher"] else "moderate"
    return level, reasons


def doses_for(db: Session, patient_id: uuid.UUID, now: datetime) -> tuple[list[F.Dose], date]:
    zone = ZoneInfo(patient_timezone(db, patient_id))
    today = now.astimezone(zone).date()
    start = datetime.combine(today - timedelta(days=HISTORY_DAYS), time(0), tzinfo=zone)
    end = datetime.combine(today, time(0), tzinfo=zone)
    listed = list_occurrences(db, patient_id, start, end, now, shared_reminders_only=True)
    doses = [
        F.Dose(
            local_time=item.scheduled_at.astimezone(zone).replace(tzinfo=None),
            status=item.status,
            delay_hours=(
                (item.responded_at - item.scheduled_at).total_seconds() / 3600
                if item.responded_at
                else None
            ),
            source=str(item.source_id),
        )
        for item in listed
    ]
    return doses, today


def follow_up(db: Session, doctor: User) -> FollowUpList:
    rows = db.execute(
        select(CareRelationship, PatientProfile.full_name)
        .join(PatientProfile, PatientProfile.user_id == CareRelationship.patient_id)
        .where(
            CareRelationship.doctor_id == doctor.id,
            CareRelationship.status == RelationshipStatus.ACTIVE,
        )
        .order_by(PatientProfile.full_name, CareRelationship.patient_id)
    ).all()
    now = clock.now()
    listed: list[FollowUpPatient] = []
    for relationship, full_name in rows:
        if not has_active_consent(db, relationship.id, Scope.MEDICATIONS):
            continue
        patient_id = relationship.patient_id
        doses, today = doses_for(db, patient_id, now)
        f = F.compute(doses, today)
        if isinstance(f, F.NotEnoughData):
            if f.total == 0:
                continue  # no doses scheduled in the last 7 days: nothing to follow up
            entry = FollowUpPatient(
                patient_id=patient_id,
                full_name=full_name,
                status="not_enough_data",
                answered=f.answered,
                total=f.total,
            )
        else:
            result = assess(f)
            if result is None:
                continue
            level, reasons = result
            entry = FollowUpPatient(
                patient_id=patient_id, full_name=full_name, status=level, reasons=reasons
            )
        listed.append(entry)
        audit.record(
            db,
            actor_id=doctor.id,
            action="record.viewed",
            resource_type="patient",
            resource_id=patient_id,
            details={"section": "follow_up"},
        )
    db.commit()
    order = {"higher": 0, "moderate": 1, "not_enough_data": 2}
    listed.sort(key=lambda p: (order[p.status], p.full_name))
    return FollowUpList(patients=listed, mode=MODEL["mode"], trained_on=MODEL["trained_on"])
