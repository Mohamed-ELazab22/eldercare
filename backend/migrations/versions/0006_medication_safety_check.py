"""Medication Safety Check (M5): data_sources, ingredients, catalog_products,
catalog_product_ingredients, interaction_pairs, safety_checks, safety_check_findings;
catalog links on doctor_medications and personal_reminders.

Existing M4 medications stay `unmapped` with no product and no check.

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-23
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _timestamp(name: str) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False)


def _fk(table: str, column: str, target: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        [column], [f"{target}.id"], name=op.f(f"fk_{table}_{column}_{target}")
    )


def _check(table: str, name: str, condition: str) -> sa.CheckConstraint:
    return sa.CheckConstraint(condition, name=op.f(f"ck_{table}_{name}"))


def _uuid(name: str, nullable: bool = False) -> sa.Column:
    return sa.Column(name, sa.Uuid(), nullable=nullable)


def upgrade() -> None:
    table = "data_sources"
    op.create_table(
        table,
        _uuid("id"),
        sa.Column("name", sa.String(40), nullable=False),
        sa.Column("version", sa.String(100), nullable=False),
        sa.Column("licence", sa.String(100), nullable=False),
        sa.Column("files", postgresql.JSONB(), server_default="[]", nullable=False),
        sa.Column("notes", sa.String(500), nullable=True),
        sa.Column("imported_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{table}")),
        sa.UniqueConstraint("name", name=op.f(f"uq_{table}_name")),
    )

    table = "ingredients"
    op.create_table(
        table,
        _uuid("id"),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("name_key", sa.String(200), nullable=False),
        sa.Column("ddinter_id", sa.String(20), nullable=True),
        sa.Column("atc_codes", postgresql.ARRAY(sa.String(7)), server_default="{}", nullable=False),
        sa.Column(
            "full_list_groups",
            postgresql.ARRAY(sa.String(1)),
            server_default="{}",
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{table}")),
        sa.UniqueConstraint("name_key", name=op.f(f"uq_{table}_name_key")),
        sa.UniqueConstraint("ddinter_id", name=op.f(f"uq_{table}_ddinter_id")),
    )

    table = "catalog_products"
    op.create_table(
        table,
        _uuid("id"),
        sa.Column("product_code", sa.String(30), nullable=False),
        sa.Column("kind", sa.String(10), nullable=False),
        sa.Column("brand_name_en", sa.String(200), nullable=True),
        sa.Column("brand_name_ar", sa.String(200), nullable=True),
        sa.Column("strength", sa.String(100), nullable=True),
        sa.Column("dosage_form", sa.String(50), nullable=True),
        sa.Column("source_reference", sa.String(20), nullable=False),
        sa.Column("list_version", sa.String(100), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.true(), nullable=False),
        _timestamp("created_at"),
        _timestamp("updated_at"),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{table}")),
        sa.UniqueConstraint("product_code", name=op.f(f"uq_{table}_product_code")),
        _check(table, "kind", "kind IN ('brand', 'generic')"),
        _check(table, "brand_has_name", "kind = 'generic' OR brand_name_en IS NOT NULL"),
    )

    table = "catalog_product_ingredients"
    op.create_table(
        table,
        _uuid("product_id"),
        _uuid("ingredient_id"),
        sa.PrimaryKeyConstraint("product_id", "ingredient_id", name=op.f(f"pk_{table}")),
        _fk(table, "product_id", "catalog_products"),
        _fk(table, "ingredient_id", "ingredients"),
    )

    table = "interaction_pairs"
    op.create_table(
        table,
        _uuid("id"),
        _uuid("ingredient_a_id"),
        _uuid("ingredient_b_id"),
        sa.Column("severity", sa.String(10), nullable=False),
        sa.Column("source", sa.String(20), server_default="ddinter", nullable=False),
        sa.Column("source_version", sa.String(100), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{table}")),
        _fk(table, "ingredient_a_id", "ingredients"),
        _fk(table, "ingredient_b_id", "ingredients"),
        sa.UniqueConstraint(
            "ingredient_a_id", "ingredient_b_id", "source", name="uq_interaction_pairs_pair_source"
        ),
        _check(table, "ordered", "ingredient_a_id < ingredient_b_id"),
        _check(table, "severity", "severity IN ('major', 'moderate', 'minor', 'unknown')"),
    )
    op.create_index(f"ix_{table}_ingredient_b_id", table, ["ingredient_b_id"])

    table = "safety_checks"
    op.create_table(
        table,
        _uuid("id"),
        _uuid("patient_id"),
        _uuid("doctor_id"),
        sa.Column("kind", sa.String(20), nullable=False),
        _uuid("target_medication_id", nullable=True),
        _uuid("proposed_product_id", nullable=True),
        sa.Column("proposed_entered_name", sa.String(200), nullable=True),
        sa.Column("compared", postgresql.JSONB(), nullable=False),
        sa.Column("compared_fingerprint", sa.String(64), nullable=False),
        sa.Column("status", sa.String(15), nullable=False),
        sa.Column("has_coverage_gaps", sa.Boolean(), nullable=False),
        sa.Column("coverage_gaps", postgresql.JSONB(), nullable=False),
        sa.Column("ai_warnings", postgresql.JSONB(), server_default="[]", nullable=False),
        sa.Column("source_versions", postgresql.JSONB(), nullable=False),
        sa.Column("decision", sa.String(10), server_default="pending", nullable=False),
        sa.Column("decision_reason", sa.String(500), nullable=True),
        _timestamp("created_at"),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{table}")),
        _fk(table, "patient_id", "users"),
        _fk(table, "doctor_id", "users"),
        _fk(table, "target_medication_id", "doctor_medications"),
        _fk(table, "proposed_product_id", "catalog_products"),
        _check(table, "kind", "kind IN ('new_medication', 'link_product')"),
        _check(table, "status", "status IN ('findings', 'no_findings', 'incomplete')"),
        _check(table, "decision", "decision IN ('pending', 'proceeded', 'modified', 'cancelled')"),
        _check(
            table, "proposed_set", "num_nonnulls(proposed_product_id, proposed_entered_name) >= 1"
        ),
        _check(
            table, "link_target", "(kind = 'link_product') = (target_medication_id IS NOT NULL)"
        ),
        _check(table, "decided_at_set", "(decision = 'pending') = (decided_at IS NULL)"),
        _check(table, "used_only_proceeded", "used_at IS NULL OR decision = 'proceeded'"),
    )
    op.create_index(f"ix_{table}_patient_id_created_at", table, ["patient_id", "created_at"])

    table = "safety_check_findings"
    op.create_table(
        table,
        _uuid("id"),
        _uuid("check_id"),
        sa.Column("finding_type", sa.String(20), nullable=False),
        sa.Column("proposed_ingredient", sa.String(200), nullable=False),
        sa.Column("existing_ingredient", sa.String(200), nullable=False),
        sa.Column("existing_medication_ref", postgresql.JSONB(), nullable=False),
        sa.Column("severity", sa.String(10), nullable=True),
        sa.Column("source", sa.String(20), nullable=False),
        sa.Column("source_version", sa.String(100), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{table}")),
        _fk(table, "check_id", "safety_checks"),
        _check(table, "finding_type", "finding_type IN ('same_ingredient', 'interaction')"),
        _check(
            table,
            "severity",
            "severity IS NULL OR severity IN ('major', 'moderate', 'minor', 'unknown')",
        ),
        _check(table, "severity_set", "(finding_type = 'interaction') = (severity IS NOT NULL)"),
    )
    op.create_index(f"ix_{table}_check_id", table, ["check_id"])

    # Links from the M4 tables. Existing rows get NULL: unmapped, no check.
    table = "doctor_medications"
    op.add_column(table, _uuid("catalog_product_id", nullable=True))
    op.add_column(table, _uuid("safety_check_id", nullable=True))
    op.create_foreign_key(
        op.f(f"fk_{table}_catalog_product_id_catalog_products"),
        table,
        "catalog_products",
        ["catalog_product_id"],
        ["id"],
    )
    op.create_foreign_key(
        op.f(f"fk_{table}_safety_check_id_safety_checks"),
        table,
        "safety_checks",
        ["safety_check_id"],
        ["id"],
    )
    op.create_check_constraint(
        op.f(f"ck_{table}_mapped_has_product"),
        table,
        "(mapping_status = 'mapped') = (catalog_product_id IS NOT NULL)",
    )

    table = "personal_reminders"
    op.add_column(table, _uuid("catalog_product_id", nullable=True))
    op.create_foreign_key(
        op.f(f"fk_{table}_catalog_product_id_catalog_products"),
        table,
        "catalog_products",
        ["catalog_product_id"],
        ["id"],
    )


def downgrade() -> None:
    op.drop_constraint(
        op.f("fk_personal_reminders_catalog_product_id_catalog_products"),
        "personal_reminders",
        type_="foreignkey",
    )
    op.drop_column("personal_reminders", "catalog_product_id")
    table = "doctor_medications"
    op.drop_constraint(op.f(f"ck_{table}_mapped_has_product"), table, type_="check")
    op.drop_constraint(op.f(f"fk_{table}_safety_check_id_safety_checks"), table, type_="foreignkey")
    op.drop_constraint(
        op.f(f"fk_{table}_catalog_product_id_catalog_products"), table, type_="foreignkey"
    )
    op.drop_column(table, "safety_check_id")
    op.drop_column(table, "catalog_product_id")
    # Dropping a table also drops its indexes.
    for table in (
        "safety_check_findings",
        "safety_checks",
        "interaction_pairs",
        "catalog_product_ingredients",
        "catalog_products",
        "ingredients",
        "data_sources",
    ):
        op.drop_table(table)
