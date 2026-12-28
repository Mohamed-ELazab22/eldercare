"""Importing cached DDInter 2.0 drug pages (ADR-035), on a synthetic cache built in a
temporary folder with the invented drugs of the M5 fixture (no DDInter data)."""

import json
from datetime import date
from pathlib import Path

import pytest
from sqlalchemy import select

from app.modules.safety.checks import _pair_lookup, source_versions
from app.modules.safety.ddinter_pages import cache_path, page_path, write_manifest
from app.modules.safety.engine import Medicine, run_check
from app.modules.safety.importing import DataImportError, import_ddinter
from app.modules.safety.importing_pages import import_ddinter_pages
from app.modules.safety.models import Ingredient, InteractionPair, InteractionSubject
from app.modules.safety.products import ingredient_info
from tests.conftest import SYNTHETIC_DDINTER

VERSION = "DDInter 2.0 pages fetched 2026-12-28"


def ddi(drug_id, name, level):
    return {"drug_id": drug_id, "drug_name": name, "interaction_id": 1, "level": level,
            "metabolism": "1", "absorption": "0"}  # fmt: skip


PAGES = {
    "SYN004": {  # Cardiomab
        "drug_drug": [
            ddi("SYN001", "Alphazol", 2),  # the files say Major: the page row replaces it
            ddi("SYN006", "Neurodine", 3),  # not in the files: a new pair
            ddi("SYN003", "Betacoag", 3),
            ddi("SYN003", "Betacoag", 3),  # listed twice on the page
            ddi("SYN999", "Unknownium", 1),  # not one of our ingredients
        ],  # Cardiolol is not listed: covered, no findings
        "food": [
            {
                "interaction_id": "7",
                "level": "1",
                "foodName": "Tea",
                "magnesium": "Synergy",
                "newInteraction": "Tea may raise levels.",
                "newManagement": "Avoid large amounts.",
                "references": "Ref A",
            },
            {
                "interaction_id": "8",
                "level": "2",
                "foodName": "tea ",
                "magnesium": "",
                "newInteraction": "Again.",
                "newManagement": "",
                "references": "",
            },
        ],  # fmt: skip
        "disease": [
            {
                "interaction_id": "9",
                "level": "3",
                "diseaseName": "Bleeding",
                "text": "Contraindicated in active bleeding.",
                "references": "Ref B",
            },
        ],  # fmt: skip
        "duplication": [
            {
                "interaction_id": 10,
                "drugmulti_trade": "Combo One",
                "drugmulti": "x/y",
                "drugtype": "anti-x agen",
                "warning": "Two anti-x agents.",
                "note": "Ask.",
            },
            {
                "interaction_id": 11,
                "drugmulti_trade": "Combo Two",
                "drugmulti": "x/z",
                "drugtype": "anti-x agen",
                "warning": "Two anti-x agents.",
                "note": "Ask.",
            },
        ],  # fmt: skip
    },
    "SYN006": {  # Neurodine
        "drug_drug": [
            ddi("SYN004", "Cardiomab", 2),  # Cardiomab's page says 3: the more severe stays
            ddi("SYN001", "alphazol", 1),
        ],
        "food": [],
        "disease": [],
        "duplication": [],
    },
}


def write_cache(folder: Path, pages=PAGES, totals=None) -> Path:
    for drug_id, tables in pages.items():
        page = page_path(folder, drug_id)
        page.parent.mkdir(parents=True, exist_ok=True)
        page.write_text("<html>synthetic</html>", encoding="utf-8")
        for table, rows in tables.items():
            total = (totals or {}).get((drug_id, table), len(rows))
            answer = {"draw": 1, "recordsTotal": total, "recordsFiltered": total, "data": rows}
            cache_path(folder, drug_id, table).write_text(json.dumps(answer), encoding="utf-8")
    write_manifest(folder, list(pages), "2026-12-28")
    return folder


def pair_rows(db, catalog, a, b) -> list[InteractionPair]:
    ids = sorted((catalog.ingredient[a].id, catalog.ingredient[b].id))
    return list(
        db.scalars(
            select(InteractionPair).where(
                InteractionPair.ingredient_a_id == ids[0],
                InteractionPair.ingredient_b_id == ids[1],
            )
        )
    )


def outcome(db, catalog, a, b):
    db.expire_all()
    proposed = Medicine(ref={}, ingredients=(ingredient_info(catalog.ingredient[a]),))
    existing = Medicine(ref={}, ingredients=(ingredient_info(catalog.ingredient[b]),))
    lookup = _pair_lookup(db, proposed, [existing])
    result = run_check(proposed, [existing], lookup, "files v", "list v", version_of=lookup.version)
    if result.findings:
        return result.findings[0].severity, result.findings[0].source_version
    return (result.gaps[0]["reason"] if result.gaps else "no_findings"), None


@pytest.fixture
def imported(db_session, synthetic_catalog, tmp_path):
    report = import_ddinter_pages(db_session, write_cache(tmp_path))
    return report


def test_page_rows_replace_file_rows_and_add_new_pairs(db_session, synthetic_catalog, imported):
    (row,) = pair_rows(db_session, synthetic_catalog, "Alphazol", "Cardiomab")
    assert (row.severity, row.source_severity_raw, row.source_channel) == ("moderate", "2", "pages")
    assert row.source_version == VERSION
    assert row.details == {"interaction_id": 1, "mechanisms": ["metabolism"]}
    (new,) = pair_rows(db_session, synthetic_catalog, "Cardiomab", "Neurodine")
    assert new.source_channel == "pages"
    # Cardiomab+Alphazol, +Betacoag (replace file rows); Neurodine+Alphazol (replaces);
    # Cardiomab+Neurodine is new.
    assert (imported.drug_drug, imported.replaced_file_rows, imported.new_pairs) == (4, 3, 1)
    assert imported.unknown_partners == 1
    assert imported.duplicate_rows == 2  # Betacoag twice on a page, Tea twice
    assert imported.name_mismatches == []  # "alphazol" differs only in case


def test_two_pages_disagreeing_keep_the_more_severe(db_session, synthetic_catalog, imported):
    (row,) = pair_rows(db_session, synthetic_catalog, "Cardiomab", "Neurodine")
    assert row.severity == "major"
    assert imported.level_conflicts == ["Cardiomab + Neurodine: major / moderate -> kept major"]


def test_a_fetched_page_makes_its_pairs_covered(db_session, synthetic_catalog, tmp_path):
    # Cardiolol + Neurodine: neither in a downloaded group, so the files cannot say.
    assert outcome(db_session, synthetic_catalog, "Cardiolol", "Neurodine") == ("not_covered", None)
    import_ddinter_pages(db_session, write_cache(tmp_path))
    # Neurodine's page lists every DDInter partner and Cardiolol is not one of them:
    # "no findings from the data source" (never "safe").
    assert outcome(db_session, synthetic_catalog, "Cardiolol", "Neurodine") == ("no_findings", None)
    marked = db_session.scalars(
        select(Ingredient.name).where(Ingredient.ddinter_pages_version == VERSION)
    ).all()
    assert sorted(marked) == ["Cardiomab", "Neurodine"]


def test_a_finding_names_the_page_version(db_session, synthetic_catalog, imported):
    assert outcome(db_session, synthetic_catalog, "Cardiomab", "Neurodine") == ("major", VERSION)
    # a pair still read from the files keeps the files' version
    severity, version = outcome(db_session, synthetic_catalog, "Amberin", "Cardiolol")
    assert (severity, version.startswith("DDInter downloads retrieved")) == ("unknown", True)
    assert source_versions(db_session)["ddinter_pages"] == VERSION


def test_food_disease_and_duplication_rows_keep_ddinters_words(
    db_session, synthetic_catalog, imported
):
    cardiomab = synthetic_catalog.ingredient["Cardiomab"]
    rows = {
        row.kind: row
        for row in db_session.scalars(
            select(InteractionPair).where(
                InteractionPair.ingredient_a_id == cardiomab.id,
                InteractionPair.subject_b_id.is_not(None),
            )
        )
    }
    assert set(rows) == {"drug_food", "drug_disease", "duplication"}
    food = rows["drug_food"]
    assert (food.severity, food.source_severity_raw) == ("moderate", "2")  # Tea twice: more severe
    assert db_session.get(InteractionSubject, food.subject_b_id).name in ("Tea", "tea")
    assert rows["drug_disease"].details["text"] == "Contraindicated in active bleeding."
    assert rows["drug_disease"].severity == "major"
    dup = rows["duplication"]
    assert (dup.severity, dup.source_severity_raw) == ("unknown", "(no level)")
    assert [p["trade_name"] for p in dup.details["products"]] == ["Combo One", "Combo Two"]
    assert db_session.get(InteractionSubject, dup.subject_b_id).subject_type == "drug_class"
    assert (imported.food, imported.foods, imported.disease, imported.duplication) == (1, 1, 1, 1)


def test_the_food_rows_are_not_used_by_the_check(db_session, synthetic_catalog, imported):
    # Only drug_drug rows give interaction findings (ADR-035 point 6).
    assert outcome(db_session, synthetic_catalog, "Cardiomab", "Cardiolol") == ("no_findings", None)


def test_reimporting_replaces_every_page_row(db_session, synthetic_catalog, imported, tmp_path):
    before = db_session.query(InteractionPair).filter_by(source_channel="pages").count()
    again = import_ddinter_pages(db_session, tmp_path)
    after = db_session.query(InteractionPair).filter_by(source_channel="pages").count()
    assert before == after == 7  # 4 drug-drug + food + disease + duplication
    assert again.replaced_file_rows == 0  # the file rows were already replaced


def test_the_file_import_keeps_page_rows(db_session, synthetic_catalog, imported):
    report = import_ddinter(db_session, SYNTHETIC_DDINTER, date(2026, 12, 18))
    assert report.kept_from_pages == 3
    (row,) = pair_rows(db_session, synthetic_catalog, "Alphazol", "Cardiomab")
    assert row.source_channel == "pages"


@pytest.mark.parametrize(
    ("damage", "message"),
    [
        (lambda f: (f / "MANIFEST.json").unlink(), "the fetch did not finish"),
        (lambda f: (f / "SYN004" / "food_p0.json").write_text("{}"), "changed since the fetch"),
        (lambda f: (f / "SYN006" / "disease_p0.json").unlink(), "missing SYN006/disease_p0"),
    ],
)
def test_a_damaged_cache_is_refused(db_session, synthetic_catalog, tmp_path, damage, message):
    damage(write_cache(tmp_path))
    with pytest.raises(DataImportError, match=message):
        import_ddinter_pages(db_session, tmp_path)


def test_an_unlisted_level_stops_the_import(db_session, synthetic_catalog, tmp_path):
    pages = json.loads(json.dumps(PAGES))
    pages["SYN006"]["drug_drug"][0]["level"] = 4
    with pytest.raises(DataImportError, match="severity '4' is not in its mapping file"):
        import_ddinter_pages(db_session, write_cache(tmp_path, pages))


def test_a_truncated_table_stops_the_import(db_session, synthetic_catalog, tmp_path):
    with pytest.raises(DataImportError, match="2 rows cached, the site said 3"):
        import_ddinter_pages(db_session, write_cache(tmp_path, totals={("SYN006", "drug_drug"): 3}))


def test_page_drugs_must_be_known_ingredients(db_session, synthetic_catalog, tmp_path):
    pages = {"SYN404": PAGES["SYN006"]}
    with pytest.raises(DataImportError, match="SYN404"):
        import_ddinter_pages(db_session, write_cache(tmp_path, pages))
