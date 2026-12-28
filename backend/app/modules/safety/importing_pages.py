"""Importing the cached DDInter 2.0 drug pages into the interaction store (M10, ADR-035).

Reads the folder written by `python -m app.fetch_ddinter_pages` (one folder per fetch
date, with MANIFEST.json). Every file is checked against the manifest's checksum first;
a missing or changed file stops the import.

What is stored, all as source "ddinter", channel "pages", version "DDInter 2.0 pages
fetched <date>":
- drug_drug: every partner on a drug's page. A partner that is not yet an ingredient (a
  drug added in DDInter 2.0, or one in no downloaded file) is added as an ingredient
  with channel "pages" and a generic catalog entry, so the page's partner list is stored
  in full. A page row replaces the file row for the same pair (newer release, one row per
  pair). A pair listed twice with different levels (on one page or on two) keeps the
  more severe level, and the conflict is reported.
- A partner that cannot be added (its name already belongs to an ingredient with another
  DDInter id) is reported, and the drug whose page lists it gets no page coverage: its
  partner list in the database would be incomplete, so a pair it does not list must not
  read as "no findings from the data source".
- drug_food and drug_disease: one row per food or disease named on the page, with
  DDInter's own text kept verbatim in `details`.
- duplication: one row per pharmacological class, listing DDInter's combination
  products and their warning verbatim in `details`. DDInter gives no level here.
Levels go through DDInter's mapping file; a level it does not list stops the import.
Each imported drug's ingredient whose partners were all stored gets
`ddinter_pages_version`, so its pairs count as covered (ADR-035 point 4). Food, disease
and duplication rows are stored but not used by the check yet (ADR-035 point 6).

Works inside the caller's transaction; the command commits. Re-importing replaces every
page row.
"""

import hashlib
import json
import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from sqlalchemy import delete, insert, select, tuple_
from sqlalchemy.orm import Session

from app.modules.safety.ddinter_pages import cache_path
from app.modules.safety.importing import (
    DDINTER,
    DDINTER_LICENCE,
    DDINTER_PAGES_SOURCE,
    PAGES_CHANNEL,
    DataImportError,
    _save_source,
    _sync_generic_products,
    name_key,
)
from app.modules.safety.models import (
    SEVERITY_RANK,
    Ingredient,
    InteractionKind,
    InteractionPair,
    InteractionSubject,
    Severity,
    SubjectType,
)
from app.modules.safety.sources import MappingError, load_mapping

NO_LEVEL = "(no level)"  # duplication rows carry no level (mapping: unknown)
MECHANISM_FLAGS = (
    "absorption",
    "distribution",
    "metabolism",
    "excretion",
    "synergistic_effect",
    "antagonistic_effect",
    "others",
)


@dataclass
class PagesReport:
    version: str = ""
    drugs: int = 0
    drug_drug: int = 0
    by_severity: dict[str, int] = field(default_factory=dict)
    replaced_file_rows: int = 0
    new_pairs: int = 0  # pairs that had no file row at the time of this import
    level_conflicts: list[str] = field(default_factory=list)
    partners_added: list[str] = field(default_factory=list)  # new ingredients, from pages
    partners_not_added: list[str] = field(default_factory=list)  # name clash: not stored
    pages_not_complete: list[str] = field(default_factory=list)  # drugs left uncovered
    name_mismatches: list[str] = field(default_factory=list)
    food: int = 0
    foods: int = 0
    disease: int = 0
    diseases: int = 0
    duplication: int = 0
    duplicate_rows: int = 0  # the same partner listed twice on one page


def _read_manifest(folder: Path) -> dict:
    path = folder / "MANIFEST.json"
    if not path.is_file():
        raise DataImportError(
            f"No MANIFEST.json in {folder}: the fetch did not finish (run it again)."
        )
    manifest = json.loads(path.read_text(encoding="utf-8"))
    problems = []
    for name, digest in manifest["files"].items():
        file = folder / name
        if not file.is_file():
            problems.append(f"missing {name}")
        elif hashlib.sha256(file.read_bytes()).hexdigest() != digest:
            problems.append(f"changed since the fetch: {name}")
    if problems:
        raise DataImportError("DDInter page cache rejected:\n" + "\n".join(problems[:50]))
    return manifest


def _rows(folder: Path, drug_id: str, table: str) -> list[dict]:
    rows, page = [], 0
    while (path := cache_path(folder, drug_id, table, page)).is_file():
        answer = json.loads(path.read_text(encoding="utf-8"))
        rows.extend(answer["data"])
        page += 1
    if page == 0:
        raise DataImportError(f"{drug_id}: no cached {table} answer")
    if len(rows) != answer["recordsTotal"]:
        raise DataImportError(
            f"{drug_id} {table}: {len(rows)} rows cached, the site said {answer['recordsTotal']}"
        )
    return rows


def import_ddinter_pages(db: Session, folder: Path) -> PagesReport:
    manifest = _read_manifest(folder)
    mapping = load_mapping(DDINTER)
    report = PagesReport(version=f"DDInter 2.0 pages fetched {manifest['fetched_on']}")

    known = {
        row.ddinter_id: row
        for row in db.scalars(select(Ingredient).where(Ingredient.ddinter_id.is_not(None)))
    }
    by_key = {row.name_key: row for row in db.scalars(select(Ingredient))}
    missing = sorted(d for d in manifest["drugs"] if d not in known)
    if missing:
        raise DataImportError(
            "These page drugs are not DDInter ingredients in the database (import the "
            "DDInter files and the brand list first): " + ", ".join(missing)
        )

    def level(raw) -> str:
        try:
            return mapping.severity(str(raw))
        except MappingError as error:
            raise DataImportError(str(error)) from None

    pairs: dict[tuple, tuple[str, str, dict]] = {}  # (a, b) -> (severity, raw, details)
    added: dict[str, Ingredient] = {}  # ddinter id -> ingredient added from a page
    not_complete: set[str] = set()  # page drugs with a partner that could not be stored

    def partner_for(partner_id: str, name: str) -> Ingredient | None:
        """Our ingredient for a page partner, added if it is new; None on a name clash."""
        if partner_id in known:
            return known[partner_id]
        row = by_key.get(name_key(name))
        if row is not None and row.ddinter_id is not None:
            report.partners_not_added.append(
                f"{partner_id} {name!r}: the name belongs to {row.ddinter_id} {row.name!r}"
            )
            return None
        if row is None:  # a new ingredient; an existing one without a DDInter id is reused
            row = Ingredient(id=uuid.uuid4(), name=name.strip(), name_key=name_key(name))
            db.add(row)
            by_key[row.name_key] = row
        row.ddinter_id, row.ddinter_channel = partner_id, PAGES_CHANNEL
        known[partner_id] = added[partner_id] = row
        return row

    other: dict[tuple, dict] = {}  # (kind, a, subject) -> row

    def add_other(item: dict) -> None:
        """One row per ingredient, kind and subject: a repeat keeps the more severe."""
        key = (item["kind"], item["a"], item["subject"])
        previous = other.get(key)
        if previous is not None:
            report.duplicate_rows += 1
            if (
                SEVERITY_RANK[Severity(previous["severity"])]
                >= SEVERITY_RANK[Severity(item["severity"])]
            ):
                return
        other[key] = item

    subjects: dict[tuple[str, str], str] = {}  # (type, name_key) -> name

    for drug_id in manifest["drugs"]:
        me = known[drug_id]
        seen_on_page: set[str] = set()
        for row in _rows(folder, drug_id, "drug_drug"):
            partner_id = str(row["drug_id"])
            if partner_id in seen_on_page:
                report.duplicate_rows += 1
            seen_on_page.add(partner_id)
            partner = partner_for(partner_id, row["drug_name"])
            if partner is None:
                not_complete.add(drug_id)
                continue
            if partner.id == me.id:
                continue
            if name_key(row["drug_name"]) != partner.name_key:
                report.name_mismatches.append(
                    f"{partner_id}: page says {row['drug_name']!r}, we have {partner.name!r}"
                )
            severity, raw = level(row["level"]), str(row["level"])
            details = {
                "interaction_id": row.get("interaction_id"),
                "mechanisms": [f for f in MECHANISM_FLAGS if str(row.get(f)) == "1"],
            }
            key = tuple(sorted((me.id, partner.id)))
            previous = pairs.get(key)
            if previous is not None and previous[0] != severity:
                kept = max(previous[0], severity, key=lambda s: SEVERITY_RANK[Severity(s)])
                first, second = sorted((me.name, partner.name))
                report.level_conflicts.append(
                    f"{first} + {second}: {previous[0]} / {severity} -> kept {kept}"
                )
                if kept == previous[0]:
                    continue
            elif previous is not None:
                continue
            pairs[key] = (severity, raw, details)

        for row in _rows(folder, drug_id, "food"):
            subjects[(SubjectType.FOOD, name_key(row["foodName"]))] = row["foodName"].strip()
            add_other(
                {
                    "kind": InteractionKind.DRUG_FOOD,
                    "a": me.id,
                    "subject": (SubjectType.FOOD, name_key(row["foodName"])),
                    "severity": level(row["level"]),
                    "raw": str(row["level"]),
                    "details": {
                        "interaction_id": row.get("interaction_id"),
                        "mechanism": row.get("magnesium"),
                        "interaction": row.get("newInteraction"),
                        "management": row.get("newManagement"),
                        "references": row.get("references"),
                    },
                }
            )
        for row in _rows(folder, drug_id, "disease"):
            key = (SubjectType.CONDITION, name_key(row["diseaseName"]))
            subjects[key] = row["diseaseName"].strip()
            add_other(
                {
                    "kind": InteractionKind.DRUG_DISEASE,
                    "a": me.id,
                    "subject": key,
                    "severity": level(row["level"]),
                    "raw": str(row["level"]),
                    "details": {
                        "interaction_id": row.get("interaction_id"),
                        "text": row.get("text"),
                        "references": row.get("references"),
                    },
                }
            )
        by_class: dict[tuple, list[dict]] = defaultdict(list)
        for row in _rows(folder, drug_id, "duplication"):
            key = (SubjectType.DRUG_CLASS, name_key(row["drugtype"]))
            subjects[key] = row["drugtype"].strip()
            by_class[key].append(
                {
                    "interaction_id": row.get("interaction_id"),
                    "trade_name": row.get("drugmulti_trade"),
                    "ingredients": row.get("drugmulti"),
                    "warning": row.get("warning"),
                    "note": row.get("note"),
                }
            )
        for key, products in by_class.items():
            add_other(
                {
                    "kind": InteractionKind.DUPLICATION,
                    "a": me.id,
                    "subject": key,
                    "severity": level(NO_LEVEL),
                    "raw": NO_LEVEL,
                    "details": {"products": products},
                }
            )
        report.drugs += 1
    report.partners_added = sorted(f"{d} {row.name}" for d, row in added.items())
    report.pages_not_complete = sorted(f"{d} {known[d].name}" for d in not_complete)
    db.flush()
    _sync_generic_products(db, added, report.version, deactivate_others=False)

    # Subjects: reuse a subject of the same type and name; add the new ones.
    existing_subjects = {
        (row.subject_type, row.name_key): row for row in db.scalars(select(InteractionSubject))
    }
    for (subject_type, key), name in subjects.items():
        if (subject_type, key) not in existing_subjects:
            row = InteractionSubject(subject_type=subject_type, name=name, name_key=key)
            db.add(row)
            existing_subjects[(subject_type, key)] = row
    db.flush()

    # Replace: every earlier page row, then the file rows of the pairs the pages now hold.
    page_rows = (InteractionPair.source == DDINTER) & (
        InteractionPair.source_channel == PAGES_CHANNEL
    )
    db.execute(delete(InteractionPair).where(page_rows))
    keys = list(pairs)
    for start in range(0, len(keys), 5000):
        chunk = keys[start : start + 5000]
        result = db.execute(
            delete(InteractionPair).where(
                InteractionPair.source == DDINTER,
                InteractionPair.kind == InteractionKind.DRUG_DRUG,
                tuple_(InteractionPair.ingredient_a_id, InteractionPair.ingredient_b_id).in_(chunk),
            )
        )
        report.replaced_file_rows += result.rowcount
    report.new_pairs = len(pairs) - report.replaced_file_rows

    counts: dict[str, int] = defaultdict(int)
    batch = []
    for (a, b), (severity, raw, details) in pairs.items():
        batch.append(_row(InteractionKind.DRUG_DRUG, a, b, None, severity, raw, details, report))
        counts[severity] += 1
    other_rows = list(other.values())
    for item in other_rows:
        subject = existing_subjects[item["subject"]]
        batch.append(
            _row(
                item["kind"],
                item["a"],
                None,
                subject.id,
                item["severity"],
                item["raw"],
                item["details"],
                report,
            )
        )
    for start in range(0, len(batch), 5000):
        db.execute(insert(InteractionPair), batch[start : start + 5000])
    report.drug_drug = len(pairs)
    report.by_severity = dict(counts)
    report.food = sum(1 for r in other_rows if r["kind"] == InteractionKind.DRUG_FOOD)
    report.disease = sum(1 for r in other_rows if r["kind"] == InteractionKind.DRUG_DISEASE)
    report.duplication = sum(1 for r in other_rows if r["kind"] == InteractionKind.DUPLICATION)
    report.foods = len({k for k in subjects if k[0] == SubjectType.FOOD})
    report.diseases = len({k for k in subjects if k[0] == SubjectType.CONDITION})

    imported = {known[d].id for d in manifest["drugs"] if d not in not_complete}
    for row in db.scalars(select(Ingredient).where(Ingredient.ddinter_pages_version.is_not(None))):
        row.ddinter_pages_version = None
    for ingredient in known.values():
        if ingredient.id in imported:
            ingredient.ddinter_pages_version = report.version

    _save_source(
        db,
        DDINTER_PAGES_SOURCE,
        report.version,
        DDINTER_LICENCE,
        [
            {
                "name": "MANIFEST.json",
                "drugs": len(manifest["drugs"]),
                "files": len(manifest["files"]),
            }
        ],
        "DDInter 2.0 drug pages for catalog ingredients (ADR-035). Xiong et al., Nucleic "
        "Acids Research, 2024; https://ddinter2.scbdd.com",
    )
    db.flush()
    return report


def _row(kind, a, b, subject_id, severity, raw, details, report: PagesReport) -> dict:
    return {
        "kind": str(kind),
        "ingredient_a_id": a,
        "ingredient_b_id": b,
        "subject_b_id": subject_id,
        "severity": severity,
        "source_severity_raw": raw,
        "source": DDINTER,
        "source_channel": PAGES_CHANNEL,
        "source_version": report.version,
        "details": details,
    }
