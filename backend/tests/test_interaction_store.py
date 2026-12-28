"""The unified interaction store (M10, ADR-035; migration 0012): the table's rules, the
per-source mapping files, the DDInter file import's channel rule, and the check's
"most severe wins" lookup. Runs on the synthetic fixture (invented names)."""

import json
from pathlib import Path

import pytest
from sqlalchemy import select, text

from app.modules.safety.checks import _pair_lookup
from app.modules.safety.engine import IngredientInfo, Medicine
from app.modules.safety.importing import import_ddinter
from app.modules.safety.models import InteractionPair, InteractionSubject
from app.modules.safety.sources import MAPPINGS_DIR, MappingError, load_mapping, parse_mapping
from tests.conftest import SYNTHETIC_DDINTER
from tests.test_schema import _expect_violation

# --- the table's rules ----------------------------------------------------------------

ROW = (
    "INSERT INTO interaction_pairs (id, kind, ingredient_a_id, ingredient_b_id, subject_b_id,"
    " severity, source_severity_raw, source, source_version)"
    " VALUES (gen_random_uuid(), '{kind}', :i1, {b}, {subject}, '{severity}', 'x',"
    " '{source}', 'test')"
)
SUBJECT = (
    "INSERT INTO interaction_subjects (id, subject_type, name, name_key)"
    " VALUES (gen_random_uuid(), '{type}', '{name}', '{key}') RETURNING id"
)


def row(kind="drug_drug", b=":i2", subject="NULL", severity="major", source="ddinter") -> str:
    return ROW.format(kind=kind, b=b, subject=subject, severity=severity, source=source)


@pytest.fixture
def ids(db_session):
    ids = {}
    ids["i1"], ids["i2"] = sorted(
        db_session.execute(
            text(
                "INSERT INTO ingredients (id, name, name_key) VALUES"
                " (gen_random_uuid(), 'S1', 's1 store'), (gen_random_uuid(), 'S2', 's2 store')"
                " RETURNING id"
            )
        ).scalars()
    )
    for name, kind in (("food", "food"), ("cond", "condition"), ("cls", "drug_class")):
        ids[name] = db_session.execute(
            text(SUBJECT.format(type=kind, name=f"T {name}", key=f"t {name} store"))
        ).scalar_one()
    return ids


@pytest.mark.parametrize(
    ("statement", "constraint"),
    [
        (row(kind="drug_herb"), "ck_interaction_pairs_kind"),
        (row(severity="safe"), "ck_interaction_pairs_severity"),
        # side B: an ingredient for drug-drug, a subject for food and disease, never both
        (row(subject=":food"), "ck_interaction_pairs_side_b"),
        (row(kind="drug_drug", b="NULL", subject=":cls"), "ck_interaction_pairs_side_b"),
        (row(kind="drug_food", b=":i2"), "ck_interaction_pairs_side_b"),
        (row(kind="drug_disease", b=":i2"), "ck_interaction_pairs_side_b"),
        (row(kind="drug_food", b="NULL"), "ck_interaction_pairs_side_b"),
        (row(kind="duplication", b=":i2", subject=":cls"), "ck_interaction_pairs_side_b"),
        # drug-drug is stored once, smaller id first
        (row(b=":i1"), "ck_interaction_pairs_ordered"),
        (SUBJECT.format(type="herb", name="H", key="h store"), "ck_interaction_subjects_type"),
    ],
)
def test_invalid_rows_are_rejected(db_session, ids, statement, constraint):
    _expect_violation(db_session, statement, ids, constraint)


def test_every_kind_can_be_stored(db_session, ids):
    db_session.execute(text(row()), ids)
    db_session.execute(text(row(kind="drug_food", b="NULL", subject=":food")), ids)
    db_session.execute(text(row(kind="drug_disease", b="NULL", subject=":cond")), ids)
    db_session.execute(text(row(kind="duplication", b="NULL", subject=":cls")), ids)
    db_session.execute(text(row(kind="duplication", b=":i2")), ids)
    # a source that states there is no interaction
    db_session.execute(text(row(severity="no_interaction", source="other")), ids)
    stored = db_session.execute(
        text("SELECT count(*) FROM interaction_pairs WHERE ingredient_a_id = :i1"), ids
    ).scalar_one()
    assert stored == 6


@pytest.mark.parametrize(
    "statement",
    [row(), row(kind="drug_food", b="NULL", subject=":food")],
    ids=["drug_drug", "drug_food (side B ingredient is NULL)"],
)
def test_one_row_per_pair_kind_and_source(db_session, ids, statement):
    """A source's opinion is stored once; NULLs count as equal, so a food row cannot be
    added twice either."""
    db_session.execute(text(statement), ids)
    _expect_violation(db_session, statement, ids, "uq_interaction_pairs_pair_kind_source")


def test_other_sources_keep_their_own_opinion(db_session, ids):
    db_session.execute(text(row(severity="minor")), ids)
    db_session.execute(text(row(severity="major", source="other")), ids)
    severities = db_session.execute(
        text("SELECT source, severity FROM interaction_pairs WHERE ingredient_a_id = :i1"), ids
    ).all()
    assert sorted(severities) == [("ddinter", "minor"), ("other", "major")]


def test_a_subject_name_is_unique_per_type(db_session, ids):
    statement = SUBJECT.format(type="food", name="T food", key="t food store")
    _expect_violation(db_session, statement, ids, "uq_interaction_subjects_type_name")
    # the same name as another type is a different subject
    db_session.execute(text(SUBJECT.format(type="condition", name="T food", key="t food store")))


# --- mapping files --------------------------------------------------------------------

GOOD = {
    "source": "demo",
    "title": "Demo",
    "licence": "CC0",
    "attribution": "Demo source",
    "kinds": ["drug_drug"],
    "channels": ["api", "dump"],
    "severity": {"Severe": "major", "None": "no_interaction"},
}


def test_the_ddinter_mapping_lists_ddinters_levels():
    mapping = load_mapping("ddinter")
    assert mapping.licence == "CC BY-NC-SA 4.0"
    assert mapping.severity_words == {
        # the downloadable files
        "Major": "major",
        "Moderate": "moderate",
        "Minor": "minor",
        "Unknown": "unknown",
        # the drug pages: numbers, as the site's own page renders them (ADR-035)
        "3": "major",
        "2": "moderate",
        "1": "minor",
        "0": "unknown",
        # duplication rows carry no level
        "(no level)": "unknown",
    }
    # ADR-035: a page row replaces a file row for the same pair, never the reverse
    assert mapping.channels == ("pages", "files")
    assert mapping.replaces("pages", "files")
    assert not mapping.replaces("files", "pages")


def test_every_committed_mapping_file_is_valid():
    files = sorted(MAPPINGS_DIR.glob("*.json"))
    assert files, "no mapping files found"
    for path in files:
        parse_mapping(json.loads(path.read_text(encoding="utf-8")), path.stem)


def test_an_unlisted_severity_word_is_never_guessed():
    mapping = parse_mapping(GOOD, "demo")
    assert mapping.severity(" Severe ") == "major"
    with pytest.raises(MappingError, match="'Serious' is not in its mapping file"):
        mapping.severity("Serious")
    with pytest.raises(MappingError, match="does not provide drug_food"):
        mapping.check_kind("drug_food")


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"source": "other"}, "must match the file name"),
        ({"kinds": ["drug_herb"]}, "kinds must be some of"),
        ({"kinds": []}, "kinds must be some of"),
        ({"severity": {"Severe": "deadly"}}, "unknown levels ['deadly']"),
        ({"severity": {}}, "severity mapping is empty"),
        ({"channels": []}, "channels must be"),
        ({"extra": 1}, "fields must be exactly"),
    ],
)
def test_bad_mapping_files_are_refused(change, message):
    with pytest.raises(MappingError) as error:
        parse_mapping({**GOOD, **change}, "demo")
    assert message in str(error.value)


def test_a_missing_mapping_file_is_reported(tmp_path: Path):
    with pytest.raises(MappingError, match="No mapping file for source 'nothing'"):
        load_mapping("nothing", tmp_path)


# --- the DDInter file import ----------------------------------------------------------


def _pair(db, catalog, a, b) -> list[InteractionPair]:
    ids = sorted((catalog.ingredient[a].id, catalog.ingredient[b].id))
    return list(
        db.scalars(
            select(InteractionPair).where(
                InteractionPair.ingredient_a_id == ids[0],
                InteractionPair.ingredient_b_id == ids[1],
            )
        )
    )


def test_file_rows_keep_ddinters_own_word(db_session, synthetic_catalog):
    (stored,) = _pair(db_session, synthetic_catalog, "Alphazol", "Cardiomab")
    assert (stored.kind, stored.severity, stored.source_severity_raw) == (
        "drug_drug",
        "major",
        "Major",
    )
    assert (stored.source, stored.source_channel) == ("ddinter", "files")
    # In a level conflict the kept level keeps its own word (moderate / major -> Major).
    (conflict,) = _pair(db_session, synthetic_catalog, "Alphazol", "Betacoag")
    assert (conflict.severity, conflict.source_severity_raw) == ("major", "Major")


def test_a_page_row_is_not_replaced_by_the_files(db_session, synthetic_catalog):
    """ADR-035: the drug pages are the newer release. Re-importing the files keeps the
    page row and adds no second DDInter row for that pair."""
    (stored,) = _pair(db_session, synthetic_catalog, "Alphazol", "Cardiomab")
    stored.source_channel, stored.severity, stored.source_severity_raw = (
        "pages",
        "moderate",
        "Moderate",
    )
    stored.source_version = "DDInter 2.0 pages fetched 2026-12-29"
    db_session.flush()

    report = import_ddinter(db_session, SYNTHETIC_DDINTER)

    assert report.kept_from_pages == 1
    assert report.pairs == 7  # the 8 pairs of the files, less the page one
    (kept,) = _pair(db_session, synthetic_catalog, "Alphazol", "Cardiomab")
    assert (kept.source_channel, kept.severity) == ("pages", "moderate")
    assert kept.source_version == "DDInter 2.0 pages fetched 2026-12-29"


def test_the_file_import_leaves_other_kinds_and_sources_alone(db_session, synthetic_catalog):
    alphazol = synthetic_catalog.ingredient["Alphazol"]
    food = InteractionSubject(subject_type="food", name="Synthetic tea", name_key="synthetic tea")
    db_session.add(food)
    db_session.flush()
    db_session.add_all(
        [
            InteractionPair(
                kind="drug_food",
                ingredient_a_id=alphazol.id,
                subject_b_id=food.id,
                severity="moderate",
                source_severity_raw="Moderate",
                source_channel="pages",
                source_version="pages 2026-12-29",
            ),
            InteractionPair(
                ingredient_a_id=min(alphazol.id, synthetic_catalog.ingredient["Betacoag"].id),
                ingredient_b_id=max(alphazol.id, synthetic_catalog.ingredient["Betacoag"].id),
                severity="minor",
                source_severity_raw="Minor",
                source="other",
                source_channel="dump",
                source_version="other v1",
            ),
        ]
    )
    db_session.flush()

    import_ddinter(db_session, SYNTHETIC_DDINTER)

    kinds = db_session.execute(
        select(InteractionPair.kind, InteractionPair.source).where(
            InteractionPair.ingredient_a_id.in_(
                [alphazol.id, synthetic_catalog.ingredient["Betacoag"].id]
            )
            | (InteractionPair.subject_b_id == food.id)
        )
    ).all()
    assert ("drug_food", "ddinter") in kinds
    assert ("drug_drug", "other") in kinds


# --- the check's lookup: most severe wins ---------------------------------------------


def _medicine(ingredient) -> Medicine:
    info = IngredientInfo(id=ingredient.id, name=ingredient.name, in_source=True)
    return Medicine(ref={}, ingredients=(info,))


def _add_opinion(db, catalog, a, b, severity, source):
    first, second = sorted((catalog.ingredient[a].id, catalog.ingredient[b].id))
    db.add(
        InteractionPair(
            ingredient_a_id=first,
            ingredient_b_id=second,
            severity=severity,
            source_severity_raw=severity,
            source=source,
            source_channel="dump",
            source_version=f"{source} v1",
        )
    )
    db.flush()


def _lookup(db, catalog, a, b):
    severity_of = _pair_lookup(
        db, _medicine(catalog.ingredient[a]), [_medicine(catalog.ingredient[b])]
    )
    return severity_of(catalog.ingredient[a].id, catalog.ingredient[b].id)


def test_the_most_severe_opinion_wins(db_session, synthetic_catalog):
    # DDInter says Minor for Alphazol + Neurodine; another source says Major.
    assert _lookup(db_session, synthetic_catalog, "Alphazol", "Neurodine") == "minor"
    _add_opinion(db_session, synthetic_catalog, "Alphazol", "Neurodine", "major", "other")
    assert _lookup(db_session, synthetic_catalog, "Alphazol", "Neurodine") == "major"
    # A less severe opinion from a third source does not lower it.
    _add_opinion(db_session, synthetic_catalog, "Alphazol", "Neurodine", "unknown", "third")
    assert _lookup(db_session, synthetic_catalog, "Alphazol", "Neurodine") == "major"


def test_no_interaction_never_hides_or_creates_a_finding(db_session, synthetic_catalog):
    # Another source says "no interaction" where DDInter lists Minor: DDInter's stays.
    _add_opinion(db_session, synthetic_catalog, "Alphazol", "Neurodine", "no_interaction", "other")
    assert _lookup(db_session, synthetic_catalog, "Alphazol", "Neurodine") == "minor"
    # Where DDInter lists nothing, "no interaction" gives nothing (not a finding).
    assert _lookup(db_session, synthetic_catalog, "Cardiomab", "Neurodine") is None
    _add_opinion(db_session, synthetic_catalog, "Cardiomab", "Neurodine", "no_interaction", "other")
    assert _lookup(db_session, synthetic_catalog, "Cardiomab", "Neurodine") is None


def test_only_drug_drug_rows_are_used_by_the_check(db_session, synthetic_catalog):
    first, second = sorted(
        (synthetic_catalog.ingredient["Cardiomab"].id, synthetic_catalog.ingredient["Neurodine"].id)
    )
    db_session.add(
        InteractionPair(
            kind="duplication",
            ingredient_a_id=first,
            ingredient_b_id=second,
            severity="major",
            source_severity_raw="Major",
            source_channel="pages",
            source_version="pages 2026-12-29",
        )
    )
    db_session.flush()
    assert _lookup(db_session, synthetic_catalog, "Cardiomab", "Neurodine") is None
