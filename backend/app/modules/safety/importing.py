"""Importing the reference data for the safety check (M5 decisions 3, 5–7; ADR-029).

Two imports, always in this order:
1. import_ddinter(): the eight DDInter downloadable files, from a local folder (never
   committed). Creates or updates one ingredient per DDInter drug and one generic catalog
   entry for it, and replaces the drug-drug pairs read from these files. Levels are read
   through DDInter's mapping file (data/source_mappings/ddinter.json) and its own word is
   kept verbatim. A pair already read from a DDInter drug page (channel "pages",
   ADR-035) is newer and is left as it is.
2. import_catalog(): the committed brand list (backend/data/egypt_brands.csv). Every
   ingredient must be an exact DDInter name: unknown names stop the import instead of
   being guessed.

Both work inside the caller's transaction; the commands commit. Nothing referenced by a
medication or a stored check is deleted: a product that leaves the data is marked
inactive, and an ingredient that leaves DDInter loses its ddinter_id (a check then
reports a coverage gap for it).

Severity conflicts: a pair can appear in two files (one per drug's ATC group). If the
files disagree, the more severe level is kept and the conflict is listed in the report.
"""

import csv
import hashlib
import re
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path

from sqlalchemy import delete, func, insert, select
from sqlalchemy.orm import Session

from app.modules.safety.models import (
    DOWNLOADED_GROUPS,
    SEVERITY_RANK,
    CatalogProduct,
    CatalogProductIngredient,
    DataSource,
    Ingredient,
    InteractionKind,
    InteractionPair,
    ProductKind,
    Severity,
)
from app.modules.safety.sources import load_mapping

DDINTER_SOURCE = "ddinter_downloads"
DDINTER_PAGES_SOURCE = "ddinter_pages"  # DDInter 2.0 drug pages (ADR-035)
BRAND_LIST_SOURCE = "egypt_brand_list"
DDINTER_LICENCE = "CC BY-NC-SA 4.0"
BRAND_LIST_LICENCE = "ElderCare team list (academic demonstration)"
DDINTER_HEADER = ["DDInterID_A", "Drug_A", "DDInterID_B", "Drug_B", "Level"]
DDINTER_FILES = {
    group: f"ddinter_downloads_code_{group}.csv" for group in sorted(DOWNLOADED_GROUPS)
}
DDINTER = "ddinter"  # the source name on every row (data/source_mappings/ddinter.json)
FILES_CHANNEL = "files"
PAGES_CHANNEL = "pages"
# A file "holds the full partner list" of a drug when at least this share of all the
# drug's DDInter partners appear with it in that file (point C).
FULL_LIST_SHARE = 0.95

BRAND_HEADER = [
    "product_code",
    "brand_name_en",
    "brand_name_ar",
    "strength",
    "dosage_form",
    "ingredients",
    "ingredient_atc_codes",
    "source_reference",
]
PRODUCT_CODE = re.compile(r"^EG-\d{3}$")
ATC_CODE = re.compile(r"^[A-Z]\d{2}[A-Z]{2}\d{2}$")  # WHO ATC level 5, e.g. B01AA03


class DataImportError(Exception):
    """The data cannot be imported; the message lists every problem found."""


def name_key(name: str) -> str:
    """How ingredient names are compared: lower case, single spaces."""
    return " ".join(name.lower().split())


def sha256_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


# --- DDInter ------------------------------------------------------------------------


@dataclass
class DdinterReport:
    version: str = ""
    files: list[dict] = field(default_factory=list)
    drugs: int = 0
    pairs: int = 0
    by_severity: dict[str, int] = field(default_factory=dict)
    level_conflicts: list[str] = field(default_factory=list)
    skipped_self_pairs: int = 0
    ingredients_left_source: list[str] = field(default_factory=list)
    # Pairs in the files that were kept as read from a DDInter drug page (newer).
    kept_from_pages: int = 0


@dataclass
class _DdinterData:
    names: dict[str, str]  # DDInter id -> name
    pairs: dict[frozenset[str], tuple[str, str]]  # pair of ids -> (severity, DDInter's word)
    full_list_groups: dict[str, list[str]]  # DDInter id -> groups


def read_ddinter(folder: Path, report: DdinterReport) -> _DdinterData:
    """Read and check the eight files; raise DataImportError listing every problem."""
    problems: list[str] = []
    mapping = load_mapping(DDINTER)
    missing = [name for name in DDINTER_FILES.values() if not (folder / name).is_file()]
    if missing:
        raise DataImportError(f"Missing DDInter files in {folder}: {', '.join(missing)}")

    names: dict[str, str] = {}
    pairs: dict[frozenset[str], tuple[str, str]] = {}
    partners: dict[str, dict[str, set[str]]] = defaultdict(lambda: defaultdict(set))
    for group, file_name in DDINTER_FILES.items():
        path = folder / file_name
        rows = 0
        with path.open(encoding="utf-8-sig", newline="") as handle:
            reader = csv.reader(handle)
            header = next(reader, None)
            if header != DDINTER_HEADER:
                problems.append(f"{file_name}: unexpected header {header}")
                continue
            for line, row in enumerate(reader, start=2):
                if len(row) != len(DDINTER_HEADER):
                    problems.append(f"{file_name} line {line}: {len(row)} columns")
                    continue
                id_a, drug_a, id_b, drug_b, level = (value.strip() for value in row)
                if level not in mapping.severity_words or not all((id_a, drug_a, id_b, drug_b)):
                    problems.append(f"{file_name} line {line}: invalid row")
                    continue
                rows += 1
                for drug_id, drug in ((id_a, drug_a), (id_b, drug_b)):
                    if names.setdefault(drug_id, drug) != drug:
                        problems.append(f"{drug_id} has two names: {names[drug_id]}, {drug}")
                if id_a == id_b:
                    report.skipped_self_pairs += 1
                    continue
                partners[id_a][group].add(id_b)
                partners[id_b][group].add(id_a)
                key = frozenset((id_a, id_b))
                severity = mapping.severity(level)
                previous = pairs.get(key)
                if previous is not None and previous[0] != severity:
                    kept = max(previous[0], severity, key=lambda s: SEVERITY_RANK[Severity(s)])
                    first, second = sorted((names[id_a], names[id_b]))
                    report.level_conflicts.append(
                        f"{first} + {second}: {previous[0]} / {severity} -> kept {kept}"
                    )
                    if kept == previous[0]:
                        level = previous[1]
                    severity = kept
                pairs[key] = (severity, level)
        report.files.append({"name": file_name, "sha256": sha256_of(path), "rows": rows})

    keys_seen: dict[str, str] = {}
    for drug_id, drug in names.items():
        other = keys_seen.setdefault(name_key(drug), drug_id)
        if other != drug_id:
            problems.append(f"{drug} has two DDInter ids: {other}, {drug_id}")
    if problems:
        raise DataImportError("DDInter files rejected:\n" + "\n".join(problems[:50]))

    groups: dict[str, list[str]] = {}
    for drug_id, by_group in partners.items():
        everyone = set().union(*by_group.values())
        groups[drug_id] = sorted(
            g for g, found in by_group.items() if len(found) >= FULL_LIST_SHARE * len(everyone)
        )
    return _DdinterData(names=names, pairs=pairs, full_list_groups=groups)


def import_ddinter(db: Session, folder: Path, retrieved: date | None = None) -> DdinterReport:
    """Import the eight DDInter files from `folder`. `retrieved` is the download date
    shown as the source version (default: the newest file date)."""
    report = DdinterReport()
    data = read_ddinter(folder, report)
    if retrieved is None:
        newest = max((folder / f["name"]).stat().st_mtime for f in report.files)
        retrieved = datetime.fromtimestamp(newest, UTC).date()
    combined = hashlib.sha256("".join(f["sha256"] for f in report.files).encode()).hexdigest()
    report.version = f"DDInter downloads retrieved {retrieved.isoformat()} ({combined[:12]})"

    # Ingredients: match by DDInter id, then by name. Clear every ddinter_id first so ids
    # can move between rows without breaking the UNIQUE rule in the middle.
    # Ingredients added from DDInter 2.0 drug pages (channel "pages") keep their ids: they
    # are in no file, and removing them would leave the pages' partner lists incomplete.
    existing = {row.name_key: row for row in db.scalars(select(Ingredient))}
    by_ddinter_id = {row.ddinter_id: row for row in existing.values() if row.ddinter_id}
    for row in existing.values():
        if row.ddinter_channel != PAGES_CHANNEL:
            row.ddinter_id = None
        row.full_list_groups = []
    db.flush()
    current: dict[str, Ingredient] = {}
    for drug_id, drug in data.names.items():
        row = by_ddinter_id.get(drug_id) or existing.get(name_key(drug))
        if row is None:
            row = Ingredient(name=drug, name_key=name_key(drug))
            db.add(row)
        row.name, row.name_key = drug, name_key(drug)
        if row.ddinter_id != drug_id:
            # Free the id first if a page-only ingredient holds it under another name.
            holder = by_ddinter_id.get(drug_id)
            if holder is not None and holder is not row:
                holder.ddinter_id = None
                db.flush()
        row.ddinter_id, row.ddinter_channel = drug_id, FILES_CHANNEL
        row.full_list_groups = data.full_list_groups.get(drug_id, [])
        current[drug_id] = row
    db.flush()
    in_source = {row.id for row in current.values()}
    page_partners = {
        row.ddinter_id
        for row in existing.values()
        if row.ddinter_channel == PAGES_CHANNEL and row.ddinter_id and row.id not in in_source
    }
    report.ingredients_left_source = sorted(
        row.name for row in existing.values() if row.id not in in_source and row.ddinter_id is None
    )
    report.drugs = len(current)

    _sync_generic_products(db, current, report.version, keep=page_partners)

    from_files = (
        (InteractionPair.source == DDINTER)
        & (InteractionPair.kind == InteractionKind.DRUG_DRUG)
        & (InteractionPair.source_channel == FILES_CHANNEL)
    )
    db.execute(delete(InteractionPair).where(from_files))
    from_pages = set(
        db.execute(
            select(InteractionPair.ingredient_a_id, InteractionPair.ingredient_b_id).where(
                InteractionPair.source == DDINTER,
                InteractionPair.kind == InteractionKind.DRUG_DRUG,
            )
        ).all()
    )
    counts: dict[str, int] = defaultdict(int)
    batch = []
    for key, (severity, word) in data.pairs.items():
        a, b = sorted(current[drug_id].id for drug_id in key)
        if (a, b) in from_pages:
            report.kept_from_pages += 1
            continue
        batch.append(
            {
                "kind": InteractionKind.DRUG_DRUG.value,
                "ingredient_a_id": a,
                "ingredient_b_id": b,
                "severity": str(severity),
                "source_severity_raw": word,
                "source": DDINTER,
                "source_channel": FILES_CHANNEL,
                "source_version": report.version,
            }
        )
        counts[str(severity)] += 1
    for start in range(0, len(batch), 5000):
        db.execute(insert(InteractionPair), batch[start : start + 5000])
    report.pairs = len(batch)
    report.by_severity = dict(counts)

    _save_source(
        db,
        DDINTER_SOURCE,
        report.version,
        DDINTER_LICENCE,
        report.files,
        "DDInter downloadable dataset (8 ATC-group files). Xiong et al., Nucleic Acids "
        "Research, 2024; https://ddinter2.scbdd.com",
    )
    db.flush()
    return report


def _sync_generic_products(
    db: Session,
    current: dict[str, Ingredient],
    version: str,
    keep: set[str] = frozenset(),
    deactivate_others: bool = True,
) -> None:
    """One active generic catalog entry per DDInter ingredient in `current` (DDInter id ->
    ingredient). With deactivate_others, every other generic entry becomes inactive,
    except those of the DDInter ids in `keep` (ingredients added from drug pages)."""
    generics = {
        row.product_code: row
        for row in db.scalars(select(CatalogProduct).where(CatalogProduct.kind == "generic"))
    }
    links = set(
        db.execute(
            select(CatalogProductIngredient.product_id, CatalogProductIngredient.ingredient_id)
        ).all()
    )
    products: dict[str, tuple[CatalogProduct, Ingredient]] = {}
    for drug_id, ingredient in current.items():
        code = f"DDI-{drug_id}"[:30]
        product = generics.get(code)
        if product is None:
            product = CatalogProduct(product_code=code, kind=ProductKind.GENERIC)
            db.add(product)
        product.source_reference = "DDInter"
        product.list_version = version
        product.is_active = True
        products[code] = (product, ingredient)
    db.flush()  # gives the new products their ids
    for product, ingredient in products.values():
        if (product.id, ingredient.id) not in links:
            db.execute(
                delete(CatalogProductIngredient).where(
                    CatalogProductIngredient.product_id == product.id
                )
            )
            db.add(CatalogProductIngredient(product_id=product.id, ingredient_id=ingredient.id))
    if not deactivate_others:
        return
    wanted = set(products) | {f"DDI-{drug_id}"[:30] for drug_id in keep}
    for code, product in generics.items():
        if code not in wanted:
            product.is_active = False


def _save_source(db, name, version, licence, files, notes) -> None:
    source = db.scalar(select(DataSource).where(DataSource.name == name))
    if source is None:
        source = DataSource(name=name)
        db.add(source)
    source.version, source.licence, source.files = version, licence, files
    source.notes, source.imported_at = notes, datetime.now(UTC)


# --- brand list ---------------------------------------------------------------------


@dataclass
class CatalogReport:
    version: str = ""
    products: int = 0
    deactivated: list[str] = field(default_factory=list)
    # The ATC codes claim a downloaded group, but no downloaded file holds the
    # ingredient's full partner list: the claim is ignored (treated as not covered).
    atc_disagreements: list[str] = field(default_factory=list)
    # No code in a downloaded group, though a downloaded file holds the full partner
    # list. Safe (more pairs show as not covered); listed so the team can check.
    atc_notes: list[str] = field(default_factory=list)


@dataclass
class BrandRow:
    product_code: str
    brand_name_en: str
    brand_name_ar: str
    strength: str
    dosage_form: str
    ingredients: list[str]
    atc_codes: list[str]
    source_reference: str


def read_brand_list(path: Path) -> list[BrandRow]:
    problems: list[str] = []
    rows: list[BrandRow] = []
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames != BRAND_HEADER:
            raise DataImportError(f"{path.name}: expected columns {BRAND_HEADER}")
        codes = set()
        for line, raw in enumerate(reader, start=2):
            values = {k: (v or "").strip() for k, v in raw.items()}
            ingredients = [x.strip() for x in values["ingredients"].split("+") if x.strip()]
            atc = [x.strip() for x in values["ingredient_atc_codes"].split("+") if x.strip()]
            row_problems = []
            if not PRODUCT_CODE.match(values["product_code"]):
                row_problems.append("product_code must look like EG-001")
            elif values["product_code"] in codes:
                row_problems.append("duplicate product_code")
            codes.add(values["product_code"])
            for column in ("brand_name_en", "brand_name_ar", "source_reference"):
                if not values[column]:
                    row_problems.append(f"{column} is empty")
            if not ingredients or len(atc) != len(ingredients):
                row_problems.append("one ATC code is needed per ingredient")
            if any(not ATC_CODE.match(code) for code in atc):
                row_problems.append("ATC codes must be level 5, e.g. B01AA03")
            if row_problems:
                problems.append(f"line {line}: {'; '.join(row_problems)}")
                continue
            rows.append(
                BrandRow(
                    product_code=values["product_code"],
                    brand_name_en=values["brand_name_en"],
                    brand_name_ar=values["brand_name_ar"],
                    strength=values["strength"],
                    dosage_form=values["dosage_form"],
                    ingredients=ingredients,
                    atc_codes=atc,
                    source_reference=values["source_reference"],
                )
            )
    if problems:
        raise DataImportError(f"{path.name} rejected:\n" + "\n".join(problems))
    return rows


def import_catalog(db: Session, path: Path) -> CatalogReport:
    """Import the brand list after the DDInter data."""
    if db.scalar(select(DataSource.id).where(DataSource.name == DDINTER_SOURCE)) is None:
        raise DataImportError("Import the DDInter files first (python -m app.import_ddinter).")
    rows = read_brand_list(path)
    report = CatalogReport(version=f"brand list {sha256_of(path)[:12]}")

    known = {
        row.name_key: row
        for row in db.scalars(select(Ingredient).where(Ingredient.ddinter_id.is_not(None)))
    }
    unknown = sorted(
        {name for row in rows for name in row.ingredients if name_key(name) not in known}
    )
    if unknown:
        raise DataImportError(
            "These ingredients are not DDInter names (check the spelling against DDInter): "
            + ", ".join(unknown)
        )

    # ATC codes live on the ingredient; they come only from this list.
    for ingredient in db.scalars(
        select(Ingredient).where(func.cardinality(Ingredient.atc_codes) > 0)
    ):
        ingredient.atc_codes = []
    codes: dict[str, set[str]] = defaultdict(set)
    for row in rows:
        for name, code in zip(row.ingredients, row.atc_codes, strict=True):
            codes[name_key(name)].add(code)
    for key, found in codes.items():
        known[key].atc_codes = sorted(found)

    brands = {
        row.product_code: row
        for row in db.scalars(select(CatalogProduct).where(CatalogProduct.kind == "brand"))
    }
    for row in rows:
        product = brands.get(row.product_code)
        if product is None:
            product = CatalogProduct(product_code=row.product_code, kind=ProductKind.BRAND)
            db.add(product)
        product.brand_name_en = row.brand_name_en
        product.brand_name_ar = row.brand_name_ar
        product.strength = row.strength or None
        product.dosage_form = row.dosage_form or None
        product.source_reference = row.source_reference
        product.list_version = report.version
        product.is_active = True
        db.flush()
        db.execute(
            delete(CatalogProductIngredient).where(
                CatalogProductIngredient.product_id == product.id
            )
        )
        for name in dict.fromkeys(row.ingredients):  # keeps order, drops repeats
            db.add(
                CatalogProductIngredient(
                    product_id=product.id, ingredient_id=known[name_key(name)].id
                )
            )
    listed = {row.product_code for row in rows}
    for code, product in brands.items():
        if code not in listed and product.is_active:
            product.is_active = False
            report.deactivated.append(code)
    report.products = len(rows)

    for key in sorted(codes):
        ingredient = known[key]
        claimed = {code[0] for code in ingredient.atc_codes} & DOWNLOADED_GROUPS
        held = set(ingredient.full_list_groups)
        if claimed and not claimed & held:
            report.atc_disagreements.append(
                f"{ingredient.name}: ATC {', '.join(ingredient.atc_codes)} claims "
                f"{', '.join(sorted(claimed))}, but its full partner list is in "
                f"{', '.join(sorted(held)) or 'no downloaded file'}"
            )
        elif not claimed and held:
            report.atc_notes.append(
                f"{ingredient.name}: full partner list in {', '.join(sorted(held))}, "
                f"but ATC {', '.join(ingredient.atc_codes)} is not in a downloaded group"
            )

    _save_source(
        db,
        BRAND_LIST_SOURCE,
        report.version,
        BRAND_LIST_LICENCE,
        [{"name": path.name, "sha256": sha256_of(path), "rows": len(rows)}],
        "ElderCare demonstration brand list (45 products, team-verified 2026-12-23).",
    )
    db.flush()
    return report
