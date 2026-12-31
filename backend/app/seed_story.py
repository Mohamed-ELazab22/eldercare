"""The whole demo story in one command (M9): every demo seed in order, then the M7 part.

Run from backend/ with the virtual environment active, after the catalog imports (M5):

    python -m app.seed_story

The story (all synthetic):
1. seed_demo: the demo users (patient1-5, doctor1-2, physio1-2), password from
   SEED_DEMO_PASSWORD;
2. seed_medications: patient1's and patient2's medicines, reminders and 10 days of answers
   (doctor1 sees them after linking and getting `medications`);
3. seed_records: 90 days of vital signs, history, a diagnosis, an allergy and a PDF for
   patient1;
4. seed_rehab: doctor2 linked with patient1 (`rehabilitation` only), a referral to physio1,
   accepted, with a plan, a week of answers (two painful) and reports;
5. here: one delivered plain-text instruction from doctor2 to patient1, so the patient's
   "My instructions" and notification bell have something to show;
6. here: five earlier days of patient1's food check-in (M11), with one day left Not
   Recorded and today left for the live demo; the one-time alcohol question is not
   answered, so it can be shown live too;
7. here: six earlier weeks of patient1's daily mind games (M13, ADR-039), one of them
   with only two days played (no share-correct point), and today left for the live
   demo. doctor1 sees the trend after linking and getting `medical_records`;
8. seed_follow_up: patient4 and patient5 linked with doctor2 (`medications` only) and
   about five weeks of answers, so doctor2's "May need a follow-up this week" section
   shows patient4 as Higher and patient5 as Not enough data (M14, ADR-040).

Each step adds nothing if its data is already there, so running the command twice is
safe. It refuses when ENVIRONMENT is production. To start again from the users:
`python -m app.dev_reset --confirm-delete-demo-activity`, then this command.
"""

import sys
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.adapters.storage import get_storage
from app.core import clock
from app.core.config import get_settings
from app.core.database import get_session_factory
from app.modules.food.models import FoodCheckin, FoodCheckinItem
from app.modules.instructions.models import (
    Instruction,
    InstructionStatus,
    InstructionVersion,
    Origin,
    RecipientRole,
)
from app.modules.medications.common import patient_today
from app.modules.mind.models import GAME_ITEMS, Game, MindExerciseResult
from app.modules.notifications import service as notifications
from app.seed_demo import _password_or_exit, seed
from app.seed_follow_up import seed_follow_up
from app.seed_medications import seed_medications
from app.seed_records import PATIENT_EMAIL, SeedError, _user, seed_records
from app.seed_rehab import DOCTOR2_EMAIL, seed_rehab

# doctor2's instruction to patient1, in Egyptian colloquial (she is female and uses the
# app in Arabic).
INSTRUCTION = {
    "goals": "تمشي بأمان في البيت ويفضل السكر مظبوط.",
    "patient_instructions": "خدي أدويتك في مواعيد التذكير وردّي على كل تذكير في "
    "التطبيق. اتمشي 10 دقايق بعد الغدا.",
    "rehab_instructions": None,
    "precautions": "امسكي الدرابزين على السلم. كلّمي العيادة لو حسيتي بدوخة.",
}


def seed_instruction(db: Session) -> bool:
    """One delivered instruction from doctor2 to patient1 (needs seed_rehab's link).
    Returns False when patient1 already has an instruction."""
    patient = _user(db, PATIENT_EMAIL)
    doctor = _user(db, DOCTOR2_EMAIL)
    if db.scalar(select(Instruction.id).where(Instruction.patient_id == patient.id)):
        return False
    instruction = Instruction(
        patient_id=patient.id,
        doctor_id=doctor.id,
        recipient_role=RecipientRole.PATIENT,
        origin=Origin.PLAIN_TEXT,
        status=InstructionStatus.DRAFT,
    )
    db.add(instruction)
    db.flush()
    version = InstructionVersion(
        instruction_id=instruction.id,
        version_number=1,
        content=INSTRUCTION,
        is_approved=True,
        approved_at=clock.now(),
        created_by_id=doctor.id,
    )
    db.add(version)
    db.flush()
    instruction.current_version_id = version.id
    instruction.status = InstructionStatus.APPROVED
    notifications.notify_instruction(db, instruction, updated=False)
    db.commit()
    return True


# Days before today -> chips (patient1 takes Marevan: green leafy vegetables appear on the
# doctor's "Known interactions" as Moderate, never as a line for the patient). Day 3 is
# left without an answer, so the diary shows Not Recorded.
FOOD_DAYS = {
    1: ["leafy_greens", "tea", "salty"],
    2: ["tea", "sweets"],
    4: ["leafy_greens", "tea", "coffee"],
    5: ["tea", "other"],
    6: ["fibre", "tea"],
}
FOOD_OTHER_TEXT = "كشري"


def seed_food(db: Session) -> bool:
    """patient1's earlier food days. Returns False when patient1 already has one."""
    patient = _user(db, PATIENT_EMAIL)
    if db.scalar(select(FoodCheckin.id).where(FoodCheckin.patient_id == patient.id)):
        return False
    today = patient_today(db, patient.id)
    for back, keys in FOOD_DAYS.items():
        checkin = FoodCheckin(
            patient_id=patient.id,
            local_date=today - timedelta(days=back),
            other_text=FOOD_OTHER_TEXT if "other" in keys else None,
        )
        db.add(checkin)
        db.flush()
        db.add_all(FoodCheckinItem(checkin_id=checkin.id, chip_key=key) for key in keys)
    db.commit()
    return True


# Days back from today with a game session: five days a week for six weeks, except the
# third week back, which has only two (so the doctor sees a week without a share point).
MIND_DAYS = [
    back
    for back in range(1, 43)
    if (back % 7 in (1, 2, 4, 5, 6) and not 15 <= back <= 21) or back in (16, 19)
]
MIND_SHOPPING = (3, 4, 2, 4, 3)  # right out of 4, in turn
MIND_MONEY = (2, 3, 3, 2, 3)  # right out of 3, in turn


def seed_mind(db: Session) -> bool:
    """patient1's earlier game days. Returns False when patient1 already has one."""
    patient = _user(db, PATIENT_EMAIL)
    if db.scalar(select(MindExerciseResult.id).where(MindExerciseResult.patient_id == patient.id)):
        return False
    today = patient_today(db, patient.id)
    for n, back in enumerate(MIND_DAYS):
        day = today - timedelta(days=back)
        counts = {
            Game.SHOPPING_LIST: MIND_SHOPPING[n % len(MIND_SHOPPING)],
            Game.MONEY: MIND_MONEY[n % len(MIND_MONEY)],
            Game.PAIRS: None,
            Game.CALENDAR: None,
        }
        db.add_all(
            MindExerciseResult(
                patient_id=patient.id,
                local_date=day,
                game=game,
                items=GAME_ITEMS[game],
                correct=correct,
            )
            for game, correct in counts.items()
        )
    db.commit()
    return True


def _report(step: str, added) -> None:
    if added:
        print(f"{step}: added")
        if isinstance(added, dict):
            for name, count in added.items():
                print(f"  {count!s:>4} {name}")
    else:
        print(f"{step}: already there, nothing added")


def main() -> None:
    if get_settings().environment == "production":
        sys.exit("Refusing to add the demo story: ENVIRONMENT is production.")
    password = _password_or_exit()
    with get_session_factory()() as db:
        users = seed(db, password)
        print("1. demo users:")
        for email, status in users.items():
            print(f"  {email:32} {status}")  # emails only; the password is never printed
        try:
            _report("2. medications", seed_medications(db))
            _report("3. records", seed_records(db, get_storage()))
            _report("4. rehabilitation", seed_rehab(db))
            _report("5. instruction", seed_instruction(db))
            _report("6. food check-in", seed_food(db))
            _report("7. mind games", seed_mind(db))
            _report("8. follow-up demo", seed_follow_up(db))
        except SeedError as error:
            sys.exit(str(error))
    print("Password: the value of SEED_DEMO_PASSWORD in .env")


if __name__ == "__main__":
    main()
