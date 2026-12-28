"""Importing the DDInter files and the brand list (M5 PR 1 step 2), on the synthetic
fixture in tests/fixtures (invented names; see its README)."""

import shutil
from datetime import date
from pathlib import Path

import pytest
from sqlalchemy import func, select

from app.import_catalog import BRAND_LIST
from app.modules.safety.importing import (
    BRAND_HEADER,
    DataImportError,
    import_catalog,
    import_ddinter,
    read_brand_list,
)
from app.modules.safety.models import (
    CatalogProduct,
    CatalogProductIngredient,
    DataSource,
    Ingredient,
    InteractionPair,
)
from tests.conftest import SYNTHETIC_BRANDS, SYNTHETIC_DDINTER


def pair(db, catalog, a, b):
    ids = sorted((catalog.ingredient[a].id, catalog.ingredient[b].id))
    return db.scalar(
        select(InteractionPair).where(
            InteractionPair.ingredient_a_id == ids[0], InteractionPair.ingredient_b_id == ids[1]
        )
    )


def test_ddinter_import_stores_each_pair_once(db_session, synthetic_catalog):
    report = synthetic_catalog.ddinter
    assert report.drugs == 7
    # 6 rows in A, 4 in B, 1 in D; Alphazol+Betacoag, Amberin+Betacoag and
    # Alphazol+Dermacil appear in two files each, so 8 distinct pairs.
    assert report.pairs == 8
    # Only rows read from the files: rows read from DDInter drug pages (a real import in
    # the local database) are kept by the file import (ADR-035).
    from_files = select(func.count()).where(InteractionPair.source_channel == "files")
    assert db_session.scalar(from_files) == 8
    assert report.version == "DDInter downloads retrieved 2026-12-18 (" + report.version[-13:]
    assert [f["name"] for f in report.files][:2] == [
        "ddinter_downloads_code_A.csv",
        "ddinter_downloads_code_B.csv",
    ]
    assert all(len(f["sha256"]) == 64 for f in report.files)
    source = db_session.scalar(select(DataSource).where(DataSource.name == "ddinter_downloads"))
    assert source.licence == "CC BY-NC-SA 4.0"
    assert source.version == report.version


def test_a_level_conflict_keeps_the_more_severe_level(db_session, synthetic_catalog):
    assert pair(db_session, synthetic_catalog, "Alphazol", "Betacoag").severity == "major"
    assert synthetic_catalog.ddinter.level_conflicts == [
        "Alphazol + Betacoag: moderate / major -> kept major"
    ]
    assert pair(db_session, synthetic_catalog, "Amberin", "Cardiolol").severity == "unknown"


def test_full_partner_list_groups(synthetic_catalog):
    groups = {name: row.full_list_groups for name, row in synthetic_catalog.ingredient.items()}
    assert groups["Alphazol"] == ["A"]
    assert groups["Betacoag"] == ["B"]
    assert groups["Dermacil"] == ["A", "D"]
    # Like a cardiovascular drug: its pairs are spread over the files of its partners.
    assert groups["Cardiomab"] == []
    assert groups["Neurodine"] == []


def test_each_ddinter_drug_gets_one_generic_entry(db_session, synthetic_catalog):
    generic = synthetic_catalog.generic["Alphazol"]
    assert generic.kind == "generic"
    assert generic.brand_name_en is None
    assert generic.source_reference == "DDInter"
    links = db_session.scalars(
        select(CatalogProductIngredient.ingredient_id).where(
            CatalogProductIngredient.product_id == generic.id
        )
    ).all()
    assert links == [synthetic_catalog.ingredient["Alphazol"].id]


def test_brand_list_import(db_session, synthetic_catalog):
    combo = synthetic_catalog.product["EG-905"]
    assert (combo.kind, combo.brand_name_en, combo.brand_name_ar) == (
        "brand",
        "Alphacard",
        "ألفاكارد",
    )
    assert combo.source_reference == "team-verified"
    ingredient_ids = set(
        db_session.scalars(
            select(CatalogProductIngredient.ingredient_id).where(
                CatalogProductIngredient.product_id == combo.id
            )
        )
    )
    assert ingredient_ids == {
        synthetic_catalog.ingredient["Alphazol"].id,
        synthetic_catalog.ingredient["Cardiolol"].id,
    }
    # ATC codes are stored on the ingredient, from every row that uses it.
    assert synthetic_catalog.ingredient["Alphazol"].atc_codes == ["A01AA91"]
    assert synthetic_catalog.ingredient["Dermacil"].atc_codes == []


def test_atc_notes_and_disagreements(db_session, synthetic_catalog, tmp_path):
    # Cardiolol's only partner is in file A, so file A "holds its full list"; its code is
    # C (not downloaded): safe, reported as a note.
    assert synthetic_catalog.brands.atc_notes == [
        "Cardiolol: full partner list in A, but ATC C07AA91 is not in a downloaded group"
    ]
    assert synthetic_catalog.brands.atc_disagreements == []

    # Claiming group B for Cardiomab, whose pairs are not all in file B, is contradicted.
    text = SYNTHETIC_BRANDS.read_text(encoding="utf-8").replace("C01AA91", "B01AA92")
    changed = tmp_path / "brands.csv"
    changed.write_text(text, encoding="utf-8")
    report = import_catalog(db_session, changed)
    assert report.atc_disagreements == [
        "Cardiomab: ATC B01AA92 claims B, but its full partner list is in no downloaded file"
    ]


def test_reimport_keeps_products_and_deactivates_removed_ones(
    db_session, synthetic_catalog, tmp_path
):
    alphabrand_id = synthetic_catalog.product["EG-901"].id
    lines = SYNTHETIC_BRANDS.read_text(encoding="utf-8").splitlines()
    shorter = tmp_path / "brands.csv"
    shorter.write_text("\n".join(line for line in lines if "EG-906" not in line), "utf-8")

    report = import_catalog(db_session, shorter)

    assert report.deactivated == ["EG-906"]
    assert db_session.get(CatalogProduct, alphabrand_id).is_active
    assert not synthetic_catalog.product["EG-906"].is_active
    import_ddinter(db_session, SYNTHETIC_DDINTER, date(2026, 12, 18))
    assert synthetic_catalog.generic["Alphazol"].is_active


def test_a_drug_that_leaves_ddinter_loses_its_id(db_session, synthetic_catalog, tmp_path):
    folder = tmp_path / "ddinter"
    shutil.copytree(SYNTHETIC_DDINTER, folder)
    d_file = folder / "ddinter_downloads_code_D.csv"
    d_file.write_text(d_file.read_text().splitlines()[0] + "\n")
    a_file = folder / "ddinter_downloads_code_A.csv"
    a_file.write_text("\n".join(a_file.read_text().splitlines()[:-1]) + "\n")

    report = import_ddinter(db_session, folder)

    # (A real catalog in the local database also leaves; only the synthetic names count.)
    left = set(report.ingredients_left_source) & set(synthetic_catalog.ingredient)
    assert left == {"Dermacil"}
    dermacil = db_session.get(Ingredient, synthetic_catalog.ingredient["Dermacil"].id)
    assert dermacil.ddinter_id is None
    assert not synthetic_catalog.generic["Dermacil"].is_active


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda folder: (folder / "ddinter_downloads_code_V.csv").unlink(), "Missing"),
        (
            lambda folder: (folder / "ddinter_downloads_code_H.csv").write_text("a,b,c\n"),
            "unexpected header",
        ),
        (
            lambda folder: (folder / "ddinter_downloads_code_P.csv").write_text(
                "DDInterID_A,Drug_A,DDInterID_B,Drug_B,Level\nX1,Xa,X2,Xb,Severe\n"
            ),
            "invalid row",
        ),
        (
            lambda folder: (folder / "ddinter_downloads_code_P.csv").write_text(
                "DDInterID_A,Drug_A,DDInterID_B,Drug_B,Level\nSYN001,Renamed,X2,Xb,Minor\n"
            ),
            "two names",
        ),
    ],
)
def test_bad_ddinter_files_are_refused(db_session, tmp_path, change, message):
    folder = tmp_path / "ddinter"
    shutil.copytree(SYNTHETIC_DDINTER, folder)
    change(folder)
    with pytest.raises(DataImportError, match=message):
        import_ddinter(db_session, folder)


def _brands(tmp_path: Path, *rows: str) -> Path:
    path = tmp_path / "brands.csv"
    path.write_text("\n".join([",".join(BRAND_HEADER), *rows]) + "\n", encoding="utf-8")
    return path


GOOD = "EG-001,Name,اسم,5 mg,tablet,Alphazol,A01AA91,team-verified"


@pytest.mark.parametrize(
    ("row", "message"),
    [
        ("E-1,Name,اسم,5 mg,tablet,Alphazol,A01AA91,team-verified", "EG-001"),
        ("EG-002,,اسم,5 mg,tablet,Alphazol,A01AA91,team-verified", "brand_name_en is empty"),
        ("EG-002,Name,,5 mg,tablet,Alphazol,A01AA91,team-verified", "brand_name_ar is empty"),
        ("EG-002,Name,اسم,5 mg,tablet,Alphazol + Betacoag,A01AA91,x", "one ATC code"),
        ("EG-002,Name,اسم,5 mg,tablet,Alphazol,A01A,team-verified", "level 5"),
        (GOOD, "duplicate product_code"),
    ],
)
def test_bad_brand_rows_are_refused(tmp_path, row, message):
    with pytest.raises(DataImportError, match=message):
        read_brand_list(_brands(tmp_path, GOOD, row))


def test_unknown_ingredient_names_stop_the_import(db_session, synthetic_catalog, tmp_path):
    path = _brands(tmp_path, "EG-001,Name,اسم,5 mg,tablet,Paracetamol,N02BE01,team-verified")
    with pytest.raises(DataImportError, match="not DDInter names.*Paracetamol"):
        import_catalog(db_session, path)


def test_brand_list_needs_ddinter_first(db_session, monkeypatch):
    from app.modules.safety import importing

    monkeypatch.setattr(importing, "DDINTER_SOURCE", "not-imported-yet")
    with pytest.raises(DataImportError, match="DDInter files first"):
        import_catalog(db_session, SYNTHETIC_BRANDS)


def test_the_committed_brand_list_is_well_formed():
    """The shipped list (M5 decision 6 as changed): 45 team-verified products. Whether
    its ingredient names are DDInter names is checked when the real data is imported."""
    rows = read_brand_list(BRAND_LIST)
    assert len(rows) == 45
    assert {row.source_reference for row in rows} == {"team-verified"}
    assert [row.product_code for row in rows] == [f"EG-{n:03d}" for n in range(1, 46)]
    assert all(row.brand_name_ar for row in rows)
