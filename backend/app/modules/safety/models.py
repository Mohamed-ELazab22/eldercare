"""Medication Safety Check tables (database design section 5; SRS FR-038–FR-046).

Two kinds of data live here:
- reference data, imported by commands (never typed in through the API):
  data_sources, ingredients, catalog_products, catalog_product_ingredients,
  interaction_subjects, interaction_pairs. The DDInter data is imported from a local
  folder and never committed; the brand list is committed (ADR-029, ADR-035);
- the stored checks: safety_checks and safety_check_findings (FR-044, BR-012). A check
  keeps its own copy of everything it showed (medicine names, ingredients, levels,
  source versions), so a later import never changes an old check.
"""

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
    Uuid,
    func,
    true,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base

# The eight ATC first-level groups that DDInter offers as downloads (checked 2026-12-18).
# There is no file for C (cardiovascular), N (nervous system), G, J, M or S.
DOWNLOADED_GROUPS = frozenset("ABDHLPRV")


class Severity(StrEnum):
    """The interaction level every source is mapped to (data/source_mappings/). `unknown`
    means the source gives no level; the app shows it as "severity not given by the
    source" (M5 decision 4). `no_interaction` is for a source that states there is no
    interaction: it is never a finding and never makes a pair count as covered."""

    MAJOR = "major"
    MODERATE = "moderate"
    MINOR = "minor"
    UNKNOWN = "unknown"
    NO_INTERACTION = "no_interaction"


# Most severe first is the highest number; `no_interaction` is below every real level.
SEVERITY_RANK = {
    Severity.NO_INTERACTION: -1,
    Severity.UNKNOWN: 0,
    Severity.MINOR: 1,
    Severity.MODERATE: 2,
    Severity.MAJOR: 3,
}


class InteractionKind(StrEnum):
    DRUG_DRUG = "drug_drug"  # side B is an ingredient
    DRUG_FOOD = "drug_food"  # side B is a food
    DRUG_DISEASE = "drug_disease"  # side B is a condition
    DUPLICATION = "duplication"  # side B is an ingredient or a drug class


class SubjectType(StrEnum):
    FOOD = "food"
    CONDITION = "condition"
    DRUG_CLASS = "drug_class"


class ProductKind(StrEnum):
    BRAND = "brand"  # a row of the curated Egyptian brand list
    GENERIC = "generic"  # one entry per DDInter ingredient name (M5 decision 7)


class CheckStatus(StrEnum):
    FINDINGS = "findings"
    NO_FINDINGS = "no_findings"
    INCOMPLETE = "incomplete"


class CheckKind(StrEnum):
    NEW_MEDICATION = "new_medication"
    LINK_PRODUCT = "link_product"  # linking an unmapped medication once (M5 decision 9)


class Decision(StrEnum):
    PENDING = "pending"
    PROCEEDED = "proceeded"
    MODIFIED = "modified"
    CANCELLED = "cancelled"


class FindingType(StrEnum):
    SAME_INGREDIENT = "same_ingredient"
    INTERACTION = "interaction"
    ALLERGY = "allergy"  # ADR-034: a recorded allergy names an ingredient of the medicine
    # Two ingredients that DDInter's drug pages place in the same class for therapeutic
    # duplication (no level from the source).
    DUPLICATION = "duplication"


def _created_at() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now())


def _updated_at() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class DataSource(Base):
    """One row per imported source ("ddinter_downloads", "egypt_brand_list"). Re-importing
    replaces the row; checks keep their own copy of the versions they used."""

    __tablename__ = "data_sources"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(40), unique=True)
    version: Mapped[str] = mapped_column(String(100))
    licence: Mapped[str] = mapped_column(String(100))
    # For DDInter: [{"name": ..., "sha256": ..., "rows": ...}] per downloaded file.
    files: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list, server_default="[]")
    notes: Mapped[str | None] = mapped_column(String(500))
    imported_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Ingredient(Base):
    """An active ingredient, named as in DDInter (international non-proprietary names, e.g.
    "Acetaminophen", not "paracetamol").

    - ddinter_id is set while the ingredient is in the current DDInter import; NULL means
      the data source does not know it (a check then reports a coverage gap).
    - atc_codes come from the brand list (WHO ATC level 5); empty for an ingredient no
      brand row uses.
    - full_list_groups: the downloaded files that hold (almost) all of this ingredient's
      DDInter pairs, worked out by the import. Together with atc_codes it decides
      whether a pair is covered (M5 decision 3, point C)."""

    __tablename__ = "ingredients"
    __table_args__ = (
        CheckConstraint("ddinter_channel IN ('files', 'pages')", name="ddinter_channel"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(200))
    name_key: Mapped[str] = mapped_column(String(200), unique=True)
    ddinter_id: Mapped[str | None] = mapped_column(String(20), unique=True)
    atc_codes: Mapped[list[str]] = mapped_column(
        ARRAY(String(7)), default=list, server_default="{}"
    )
    full_list_groups: Mapped[list[str]] = mapped_column(
        ARRAY(String(1)), default=list, server_default="{}"
    )
    # Set when this ingredient's DDInter 2.0 drug page is imported (ADR-035): DDInter then
    # holds its full partner list, so a pair with it counts as covered.
    ddinter_pages_version: Mapped[str | None] = mapped_column(String(100))
    # Where the DDInter id came from: "files" (the eight downloads) or "pages" (a partner
    # listed on a DDInter 2.0 drug page but in no downloaded file). The file import leaves
    # "pages" ingredients alone, so a page's partner list stays complete.
    ddinter_channel: Mapped[str] = mapped_column(
        String(10), default="files", server_default="files"
    )


class CatalogProduct(Base):
    """A medicine the doctor can choose: a brand product from the curated list, or a
    generic entry for one DDInter ingredient. A product that medications refer to is
    never deleted; one that leaves the list is marked inactive."""

    __tablename__ = "catalog_products"
    __table_args__ = (
        CheckConstraint("kind IN ('brand', 'generic')", name="kind"),
        CheckConstraint("kind = 'generic' OR brand_name_en IS NOT NULL", name="brand_has_name"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    product_code: Mapped[str] = mapped_column(String(30), unique=True)
    kind: Mapped[str] = mapped_column(String(10))
    brand_name_en: Mapped[str | None] = mapped_column(String(200))
    brand_name_ar: Mapped[str | None] = mapped_column(String(200))
    strength: Mapped[str | None] = mapped_column(String(100))
    dosage_form: Mapped[str | None] = mapped_column(String(50))
    source_reference: Mapped[str] = mapped_column(String(20))  # "EDA" or "DDInter"
    list_version: Mapped[str] = mapped_column(String(100))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())
    created_at: Mapped[datetime] = _created_at()
    updated_at: Mapped[datetime] = _updated_at()


class CatalogProductIngredient(Base):
    """Which ingredients a product contains (several for a combination product)."""

    __tablename__ = "catalog_product_ingredients"

    product_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("catalog_products.id"), primary_key=True
    )
    ingredient_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("ingredients.id"), primary_key=True)


class InteractionSubject(Base):
    """Side B of an interaction that is not an ingredient: a food, a condition (disease)
    or a drug class. Named once for all sources; `ddinter_id` is DDInter's own id when
    the subject came from DDInter."""

    __tablename__ = "interaction_subjects"
    __table_args__ = (
        CheckConstraint("subject_type IN ('food', 'condition', 'drug_class')", name="type"),
        UniqueConstraint("subject_type", "name_key", name="uq_interaction_subjects_type_name"),
        UniqueConstraint(
            "subject_type", "ddinter_id", name="uq_interaction_subjects_type_ddinter_id"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    subject_type: Mapped[str] = mapped_column(String(20))
    name: Mapped[str] = mapped_column(String(200))
    name_key: Mapped[str] = mapped_column(String(200))
    ddinter_id: Mapped[str | None] = mapped_column(String(30))


class InteractionPair(Base):
    """One source's opinion on one interaction (M10, ADR-035). Every source is mapped into
    this table at import time (data/source_mappings/<source>.json), so nothing downstream
    needs to know which source a row came from.

    - Side A is always an ingredient. Side B is an ingredient for drug-drug (stored once,
      smaller id first) or a subject (food, condition, drug class) for the other kinds.
    - One row per pair, kind and source: a source never overwrites another source's
      opinion. When sources disagree, the check takes the most severe.
    - source_channel says how the source was read (DDInter: "files" or "pages"). For the
      same source a newer channel replaces the older row; source_version records the
      channel and the date.
    - source_severity_raw and details keep the source's own words, verbatim."""

    __tablename__ = "interaction_pairs"
    __table_args__ = (
        CheckConstraint(
            "ingredient_b_id IS NULL OR ingredient_a_id < ingredient_b_id", name="ordered"
        ),
        CheckConstraint(
            "severity IN ('major', 'moderate', 'minor', 'unknown', 'no_interaction')",
            name="severity",
        ),
        CheckConstraint(
            "kind IN ('drug_drug', 'drug_food', 'drug_disease', 'duplication')", name="kind"
        ),
        CheckConstraint(
            "num_nonnulls(ingredient_b_id, subject_b_id) = 1"
            " AND (kind <> 'drug_drug' OR ingredient_b_id IS NOT NULL)"
            " AND (kind NOT IN ('drug_food', 'drug_disease') OR subject_b_id IS NOT NULL)",
            name="side_b",
        ),
        UniqueConstraint(
            "ingredient_a_id",
            "ingredient_b_id",
            "subject_b_id",
            "kind",
            "source",
            name="uq_interaction_pairs_pair_kind_source",
            postgresql_nulls_not_distinct=True,
        ),
        Index("ix_interaction_pairs_ingredient_b_id", "ingredient_b_id"),
        Index("ix_interaction_pairs_subject_b_id", "subject_b_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    kind: Mapped[str] = mapped_column(
        String(20), default=InteractionKind.DRUG_DRUG, server_default=InteractionKind.DRUG_DRUG
    )
    ingredient_a_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("ingredients.id"))
    ingredient_b_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("ingredients.id"))
    subject_b_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("interaction_subjects.id"))
    severity: Mapped[str] = mapped_column(String(20))
    source_severity_raw: Mapped[str] = mapped_column(String(100))
    source: Mapped[str] = mapped_column(String(20), default="ddinter", server_default="ddinter")
    source_channel: Mapped[str] = mapped_column(String(20), default="files", server_default="files")
    source_version: Mapped[str] = mapped_column(String(100))
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, server_default="{}")


class SafetyCheck(Base):
    """One run of the check for one proposed medicine, with the doctor's decision.

    A medication is saved (or linked) only with a check of the same doctor, patient and
    product that was decided "proceeded", is recent, has not been used yet, and whose
    compared medications have not changed since (compared_fingerprint)."""

    __tablename__ = "safety_checks"
    __table_args__ = (
        CheckConstraint("kind IN ('new_medication', 'link_product')", name="kind"),
        CheckConstraint("status IN ('findings', 'no_findings', 'incomplete')", name="status"),
        CheckConstraint(
            "decision IN ('pending', 'proceeded', 'modified', 'cancelled')", name="decision"
        ),
        CheckConstraint(
            "num_nonnulls(proposed_product_id, proposed_entered_name) >= 1", name="proposed_set"
        ),
        CheckConstraint(
            "(kind = 'link_product') = (target_medication_id IS NOT NULL)", name="link_target"
        ),
        CheckConstraint("(decision = 'pending') = (decided_at IS NULL)", name="decided_at_set"),
        CheckConstraint("used_at IS NULL OR decision = 'proceeded'", name="used_only_proceeded"),
        CheckConstraint(
            "proposed_ingredient_ids IS NULL OR (proposed_product_id IS NULL"
            " AND proposed_entered_name IS NOT NULL AND kind = 'new_medication'"
            " AND cardinality(proposed_ingredient_ids) >= 1)",
            name="proposed_ingredients",
        ),
        CheckConstraint(
            "(proposed_ingredient_ids IS NULL) = (proposed_ingredients_origin IS NULL)"
            " AND (proposed_ingredients_origin IS NULL OR proposed_ingredients_origin IN "
            "('ai_suggestion', 'doctor_selected'))",
            name="proposed_ingredients_origin",
        ),
        Index("ix_safety_checks_patient_id_created_at", "patient_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    patient_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    doctor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    kind: Mapped[str] = mapped_column(String(20))
    target_medication_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("doctor_medications.id")
    )
    proposed_product_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("catalog_products.id"))
    proposed_entered_name: Mapped[str | None] = mapped_column(String(200))
    # ADR-036: the doctor-confirmed ingredients of a free-text medicine, and their origin.
    proposed_ingredient_ids: Mapped[list[uuid.UUID] | None] = mapped_column(ARRAY(Uuid))
    proposed_ingredients_origin: Mapped[str | None] = mapped_column(String(20))
    # Minimum fields of each compared medication (NFR-009), as shown to the doctor.
    compared: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    compared_fingerprint: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(15))
    has_coverage_gaps: Mapped[bool] = mapped_column(Boolean)
    coverage_gaps: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    ai_warnings: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, default=list, server_default="[]"
    )
    source_versions: Mapped[dict[str, Any]] = mapped_column(JSONB)
    decision: Mapped[str] = mapped_column(
        String(10), default=Decision.PENDING, server_default=Decision.PENDING
    )
    decision_reason: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[datetime] = _created_at()
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SafetyCheckFinding(Base):
    """One finding of a check: the same ingredient twice, a DDInter pair, a recorded
    allergy that names an ingredient of the proposed medicine (ADR-034), or a therapeutic
    duplication (two ingredients in the same DDInter drug class; `drug_class` is DDInter's
    class name). An allergy finding is always severity "major", so proceeding needs a
    reason (FR-046); a duplication has no level."""

    __tablename__ = "safety_check_findings"
    __table_args__ = (
        CheckConstraint(
            "finding_type IN ('same_ingredient', 'interaction', 'allergy', 'duplication')",
            name="finding_type",
        ),
        CheckConstraint(
            "severity IS NULL OR severity IN ('major', 'moderate', 'minor', 'unknown')",
            name="severity",
        ),
        CheckConstraint(
            "(finding_type IN ('same_ingredient', 'duplication')) = (severity IS NULL)",
            name="severity_set",
        ),
        CheckConstraint(
            "(finding_type = 'duplication') = (drug_class IS NOT NULL)", name="drug_class_set"
        ),
        CheckConstraint("finding_type <> 'allergy' OR severity = 'major'", name="allergy_is_major"),
        Index("ix_safety_check_findings_check_id", "check_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    check_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("safety_checks.id"))
    finding_type: Mapped[str] = mapped_column(String(20))
    proposed_ingredient: Mapped[str] = mapped_column(String(200))
    existing_ingredient: Mapped[str] = mapped_column(String(200))
    existing_medication_ref: Mapped[dict[str, Any]] = mapped_column(JSONB)
    severity: Mapped[str | None] = mapped_column(String(10))
    source: Mapped[str] = mapped_column(String(20))  # "ddinter", "catalog", "patient_record"
    source_version: Mapped[str] = mapped_column(String(100))
    drug_class: Mapped[str | None] = mapped_column(String(100))
