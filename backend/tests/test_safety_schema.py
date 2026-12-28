"""Database rules from migration 0006 (M5): catalog, interaction pairs, safety checks, and
the catalog links on medications."""

import pytest
from sqlalchemy import text

from tests.test_medications_schema import SCHEDULE
from tests.test_schema import _expect_violation, _insert_user

JSON = "CAST(:json AS jsonb)"


@pytest.fixture
def ids(db_session):
    ids = {
        "json": "[]",
        "schedule": '{"kind": "as_needed"}',
        "p": _insert_user(db_session, email="p@example.test", role="patient"),
        "d": _insert_user(db_session, email="d@example.test", role="doctor"),
    }
    ids["i1"], ids["i2"] = sorted(
        db_session.execute(
            text(
                "INSERT INTO ingredients (id, name, name_key) VALUES"
                " (gen_random_uuid(), 'X1', 'x1 schema'), (gen_random_uuid(), 'X2', 'x2 schema')"
                " RETURNING id"
            )
        ).scalars()
    )
    ids["prod"] = db_session.execute(text(product()), ids).scalar_one()
    ids["med"] = db_session.execute(text(medication()), ids).scalar_one()
    return ids


PRODUCT = (
    "INSERT INTO catalog_products"
    " (id, product_code, kind, brand_name_en, source_reference, list_version)"
    " VALUES (gen_random_uuid(), '{code}', '{kind}', {name}, 'EDA', 'v1') RETURNING id"
)
PAIR = (
    "INSERT INTO interaction_pairs (id, ingredient_a_id, ingredient_b_id, severity,"
    " source_severity_raw, source_version)"
    " VALUES (gen_random_uuid(), :{a}, :{b}, '{severity}', 'x', 'test')"
)
MEDICATION = (
    "INSERT INTO doctor_medications"
    " (id, patient_id, doctor_id, entered_name, dosage, schedule, start_date,"
    " mapping_status, catalog_product_id)"
    f" VALUES (gen_random_uuid(), :p, :d, 'x', 'x', {SCHEDULE}, '2027-01-10',"
    " '{mapping}', {product}) RETURNING id"
)
CHECK = (
    "INSERT INTO safety_checks"
    " (id, patient_id, doctor_id, kind, target_medication_id, proposed_product_id,"
    " proposed_entered_name, compared, compared_fingerprint, status, has_coverage_gaps,"
    f" coverage_gaps, source_versions, decision, decided_at, used_at)"
    f" VALUES (gen_random_uuid(), :p, :d, '{{kind}}', {{target}}, {{product}}, {{name}},"
    f" {JSON}, 'f', '{{status}}', false, {JSON}, CAST('{{{{}}}}' AS jsonb), '{{decision}}',"
    " {decided}, {used}) RETURNING id"
)
_CHECK_DEFAULTS = {
    "kind": "new_medication",
    "target": "NULL",
    "product": ":prod",
    "name": "NULL",
    "status": "no_findings",
    "decision": "pending",
    "decided": "NULL",
    "used": "NULL",
}
FINDING = (
    "INSERT INTO safety_check_findings (id, check_id, finding_type, proposed_ingredient,"
    " existing_ingredient, existing_medication_ref, severity, source, source_version)"
    " VALUES (gen_random_uuid(), :check, '{type}', 'x', 'y', CAST('{{}}' AS jsonb),"
    " {severity}, 'ddinter', 'test')"
)


def product(code="SCHEMA-1", kind="brand", name="'Brand'") -> str:
    return PRODUCT.format(code=code, kind=kind, name=name)


def medication(mapping="unmapped", product="NULL") -> str:
    return MEDICATION.format(mapping=mapping, product=product)


def check(**changes) -> str:
    return CHECK.format(**{**_CHECK_DEFAULTS, **changes})


@pytest.mark.parametrize(
    ("statement", "constraint"),
    [
        (product(code="SCHEMA-2", kind="combo"), "ck_catalog_products_kind"),
        (product(code="SCHEMA-2", name="NULL"), "ck_catalog_products_brand_has_name"),
        (product(), "uq_catalog_products_product_code"),
        # pairs are stored once, smaller id first
        (PAIR.format(a="i2", b="i1", severity="major"), "ck_interaction_pairs_ordered"),
        (PAIR.format(a="i1", b="i1", severity="major"), "ck_interaction_pairs_ordered"),
        (PAIR.format(a="i1", b="i2", severity="severe"), "ck_interaction_pairs_severity"),
        # mapped exactly when a product is linked
        (medication(mapping="mapped"), "ck_doctor_medications_mapped_has_product"),
        (medication(product=":prod"), "ck_doctor_medications_mapped_has_product"),
        (check(kind="edit"), "ck_safety_checks_kind"),
        (check(status="safe"), "ck_safety_checks_status"),
        (check(decision="approved", decided="now()"), "ck_safety_checks_decision"),
        (check(product="NULL"), "ck_safety_checks_proposed_set"),
        # a link check names the medication; a new-medication check does not
        (check(kind="link_product"), "ck_safety_checks_link_target"),
        (check(target=":med"), "ck_safety_checks_link_target"),
        (check(decision="proceeded"), "ck_safety_checks_decided_at_set"),
        (check(decided="now()"), "ck_safety_checks_decided_at_set"),
        (
            check(decision="cancelled", decided="now()", used="now()"),
            "ck_safety_checks_used_only_proceeded",
        ),
    ],
)
def test_invalid_rows_are_rejected(db_session, ids, statement, constraint):
    _expect_violation(db_session, statement, ids, constraint)


def test_valid_rows_are_accepted(db_session, ids):
    db_session.execute(text(product(code="SCHEMA-G", kind="generic", name="NULL")), ids)
    db_session.execute(text(PAIR.format(a="i1", b="i2", severity="unknown")), ids)
    db_session.execute(text(medication(mapping="mapped", product=":prod")), ids)
    db_session.execute(text(check(product="NULL", name="'free text'", status="incomplete")), ids)
    db_session.execute(text(check(kind="link_product", target=":med")), ids)
    ids["check"] = db_session.execute(
        text(check(decision="proceeded", decided="now()", used="now()", status="findings")), ids
    ).scalar_one()
    db_session.execute(text(FINDING.format(type="interaction", severity="'major'")), ids)
    db_session.execute(text(FINDING.format(type="same_ingredient", severity="NULL")), ids)


def test_a_pair_is_stored_once_per_source(db_session, ids):
    db_session.execute(text(PAIR.format(a="i1", b="i2", severity="major")), ids)
    _expect_violation(
        db_session,
        PAIR.format(a="i1", b="i2", severity="minor"),
        ids,
        "uq_interaction_pairs_pair_kind_source",
    )


@pytest.mark.parametrize(
    ("finding_type", "severity"), [("interaction", "NULL"), ("same_ingredient", "'major'")]
)
def test_only_interactions_have_a_severity(db_session, ids, finding_type, severity):
    ids["check"] = db_session.execute(text(check()), ids).scalar_one()
    _expect_violation(
        db_session,
        FINDING.format(type=finding_type, severity=severity),
        ids,
        "ck_safety_check_findings_severity_set",
    )
