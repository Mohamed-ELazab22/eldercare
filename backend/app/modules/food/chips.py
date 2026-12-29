"""The food chips (M11, ADR-037), read from the committed file data/food_chips.csv.

Labels and examples are the team's own display text (checked by the team, like the brand
list). `ddinter_food_items` names DDInter's food items as plain words; the DDInter rows
themselves stay in the local database and are never committed.

Kinds:
- checked: compared with the patient's medicines through DDInter's food items;
- diary: everyday foods that DDInter has no row for; logged for the doctor's diary only;
- other: "Something else", with a short optional text; diary only;
- settings: not a daily chip; the one-time alcohol question in the check-in settings.
"""

import csv
from dataclasses import dataclass
from functools import cache
from pathlib import Path

CHIPS_FILE = Path(__file__).resolve().parents[3] / "data" / "food_chips.csv"
KINDS = ("checked", "diary", "other", "settings")
ALCOHOL = "alcohol"
OTHER = "other"


@dataclass(frozen=True)
class Chip:
    key: str
    kind: str
    label_en: str
    label_ar: str
    examples_en: str
    examples_ar: str
    food_items: tuple[str, ...]  # DDInter food item names; empty for diary chips


def _split(value: str) -> tuple[str, ...]:
    return tuple(part.strip() for part in value.split(";") if part.strip())


@cache
def all_chips() -> tuple[Chip, ...]:
    with CHIPS_FILE.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    chips = tuple(
        Chip(
            key=row["key"].strip(),
            kind=row["kind"].strip(),
            label_en=row["label_en"].strip(),
            label_ar=row["label_ar"].strip(),
            examples_en=row["examples_en"].strip(),
            examples_ar=row["examples_ar"].strip(),
            food_items=_split(row["ddinter_food_items"]),
        )
        for row in rows
    )
    for chip in chips:
        if chip.kind not in KINDS:
            raise ValueError(f"food_chips.csv: unknown kind {chip.kind!r} for {chip.key}")
        if (chip.kind in ("checked", "settings")) != bool(chip.food_items):
            raise ValueError(f"food_chips.csv: {chip.key} and its DDInter food items disagree")
    if len({chip.key for chip in chips}) != len(chips):
        raise ValueError("food_chips.csv: duplicate key")
    return chips


def by_key() -> dict[str, Chip]:
    return {chip.key: chip for chip in all_chips()}


def daily_chips() -> tuple[Chip, ...]:
    """What the patient taps each day (everything except the settings question)."""
    return tuple(chip for chip in all_chips() if chip.kind != "settings")
