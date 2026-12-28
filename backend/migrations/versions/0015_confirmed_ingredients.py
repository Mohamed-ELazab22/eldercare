"""Doctor-confirmed ingredients for a medicine not in the catalog (M10-E, ADR-036).

- doctor_medications: mapping_status may be `confirmed` (no catalog product; the doctor
  confirmed its active ingredients). Who confirmed, when, and whether the ingredients came
  from an AI suggestion or the doctor's own pick are stored on the row and must all be set
  exactly when the status is `confirmed`.
- doctor_medication_ingredients: the confirmed ingredients of one medication. They belong
  to that medication only and are never added to the shared catalog.
- safety_checks: proposed_ingredient_ids and proposed_ingredients_origin, set only for a
  new medication typed as free text whose ingredients the doctor confirmed.

Downgrade refuses while any confirmed medication or check exists: the old schema cannot
hold them, and deleting prescriptions is never done silently.

Revision ID: 0015
Revises: 0014
Create Date: 2026-12-28
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0015"
down_revision: str | None = "0014"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

MEDS = "doctor_medications"
CHECKS = "safety_checks"
LINKS = "doctor_medication_ingredients"
ORIGINS = "('ai_suggestion', 'doctor_selected')"
CONFIRMED_FIELDS = (
    "(mapping_status = 'confirmed') = (ingredients_confirmed_at IS NOT NULL)"
    " AND (mapping_status = 'confirmed') = (ingredients_confirmed_by IS NOT NULL)"
    " AND (mapping_status = 'confirmed') = (ingredients_origin IS NOT NULL)"
)
PROPOSED_INGREDIENTS = (
    "proposed_ingredient_ids IS NULL OR (proposed_product_id IS NULL"
    " AND proposed_entered_name IS NOT NULL AND kind = 'new_medication'"
    " AND cardinality(proposed_ingredient_ids) >= 1)"
)


def _ck(table: str, name: str) -> str:
    return op.f(f"ck_{table}_{name}")


def upgrade() -> None:
    op.drop_constraint(_ck(MEDS, "mapping_status"), MEDS, type_="check")
    op.create_check_constraint(
        _ck(MEDS, "mapping_status"), MEDS, "mapping_status IN ('mapped', 'unmapped', 'confirmed')"
    )
    op.add_column(
        MEDS,
        sa.Column(
            "ingredients_confirmed_by",
            sa.Uuid(),
            sa.ForeignKey(
                "users.id", name=op.f("fk_doctor_medications_ingredients_confirmed_by_users")
            ),
            nullable=True,
        ),
    )
    op.add_column(
        MEDS, sa.Column("ingredients_confirmed_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column(MEDS, sa.Column("ingredients_origin", sa.String(20), nullable=True))
    op.create_check_constraint(
        _ck(MEDS, "ingredients_origin"),
        MEDS,
        f"ingredients_origin IS NULL OR ingredients_origin IN {ORIGINS}",
    )
    op.create_check_constraint(_ck(MEDS, "confirmed_fields"), MEDS, CONFIRMED_FIELDS)

    op.create_table(
        LINKS,
        sa.Column(
            "medication_id",
            sa.Uuid(),
            sa.ForeignKey(f"{MEDS}.id", name=op.f(f"fk_{LINKS}_medication_id_{MEDS}")),
            nullable=False,
        ),
        sa.Column(
            "ingredient_id",
            sa.Uuid(),
            sa.ForeignKey("ingredients.id", name=op.f(f"fk_{LINKS}_ingredient_id_ingredients")),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("medication_id", "ingredient_id", name=op.f(f"pk_{LINKS}")),
    )

    op.add_column(
        CHECKS, sa.Column("proposed_ingredient_ids", postgresql.ARRAY(sa.Uuid()), nullable=True)
    )
    op.add_column(CHECKS, sa.Column("proposed_ingredients_origin", sa.String(20), nullable=True))
    op.create_check_constraint(_ck(CHECKS, "proposed_ingredients"), CHECKS, PROPOSED_INGREDIENTS)
    op.create_check_constraint(
        _ck(CHECKS, "proposed_ingredients_origin"),
        CHECKS,
        "(proposed_ingredient_ids IS NULL) = (proposed_ingredients_origin IS NULL)"
        f" AND (proposed_ingredients_origin IS NULL OR proposed_ingredients_origin IN {ORIGINS})",
    )


def downgrade() -> None:
    bind = op.get_bind()
    meds = bind.scalar(sa.text(f"SELECT count(*) FROM {MEDS} WHERE mapping_status = 'confirmed'"))
    checks = bind.scalar(
        sa.text(f"SELECT count(*) FROM {CHECKS} WHERE proposed_ingredient_ids IS NOT NULL")
    )
    if meds or checks:
        raise RuntimeError(
            f"{meds} medications and {checks} safety checks use doctor-confirmed ingredients;"
            " the downgrade would have to delete them. Not done."
        )
    op.drop_constraint(_ck(CHECKS, "proposed_ingredients_origin"), CHECKS, type_="check")
    op.drop_constraint(_ck(CHECKS, "proposed_ingredients"), CHECKS, type_="check")
    op.drop_column(CHECKS, "proposed_ingredients_origin")
    op.drop_column(CHECKS, "proposed_ingredient_ids")
    op.drop_table(LINKS)
    op.drop_constraint(_ck(MEDS, "confirmed_fields"), MEDS, type_="check")
    op.drop_constraint(_ck(MEDS, "ingredients_origin"), MEDS, type_="check")
    op.drop_column(MEDS, "ingredients_origin")
    op.drop_column(MEDS, "ingredients_confirmed_at")
    op.drop_column(MEDS, "ingredients_confirmed_by")
    op.drop_constraint(_ck(MEDS, "mapping_status"), MEDS, type_="check")
    op.create_check_constraint(
        _ck(MEDS, "mapping_status"), MEDS, "mapping_status IN ('mapped', 'unmapped')"
    )
