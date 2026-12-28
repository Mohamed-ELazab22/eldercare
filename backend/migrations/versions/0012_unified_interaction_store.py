"""One interaction store for every source and every kind of interaction (M10, ADR-035).

`interaction_pairs` held DDInter drug-drug pairs only. It now holds four kinds:
drug-drug, drug-food, drug-disease and therapeutic duplication. Side A is always an
ingredient. Side B is another ingredient (drug-drug) or a food, a condition or a drug
class, kept in the new table `interaction_subjects`.

New columns on each row:
- kind: drug_drug, drug_food, drug_disease or duplication;
- source_severity_raw: the source's own wording, kept verbatim ("Major");
- source_channel: how the source was read. DDInter has two: "files" (the eight
  downloads) and "pages" (its drug pages). A page row replaces a file row for the same
  pair, so there is still one row per pair per source;
- details: the source's own text (mechanism, management...), verbatim.
Severity may also be "no_interaction", for a source that states it. It is never a
finding, and the check does not use it to call a pair covered.

The existing rows become drug-drug rows read from the files, with their level as the
raw wording ("major" -> "Major", which is DDInter's wording).

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-28
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0012"
down_revision: str | None = "0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

PAIRS = "interaction_pairs"
SUBJECTS = "interaction_subjects"

SIDE_B = (
    "num_nonnulls(ingredient_b_id, subject_b_id) = 1"
    " AND (kind <> 'drug_drug' OR ingredient_b_id IS NOT NULL)"
    " AND (kind NOT IN ('drug_food', 'drug_disease') OR subject_b_id IS NOT NULL)"
)


def _ck(table: str, name: str) -> str:
    return op.f(f"ck_{table}_{name}")


def upgrade() -> None:
    op.create_table(
        SUBJECTS,
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("subject_type", sa.String(20), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("name_key", sa.String(200), nullable=False),
        sa.Column("ddinter_id", sa.String(30), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{SUBJECTS}")),
        sa.UniqueConstraint("subject_type", "name_key", name="uq_interaction_subjects_type_name"),
        sa.UniqueConstraint(
            "subject_type", "ddinter_id", name="uq_interaction_subjects_type_ddinter_id"
        ),
        sa.CheckConstraint(
            "subject_type IN ('food', 'condition', 'drug_class')", name=_ck(SUBJECTS, "type")
        ),
    )

    op.add_column(
        PAIRS, sa.Column("kind", sa.String(20), server_default="drug_drug", nullable=False)
    )
    op.add_column(PAIRS, sa.Column("subject_b_id", sa.Uuid(), nullable=True))
    op.add_column(PAIRS, sa.Column("source_severity_raw", sa.String(100), nullable=True))
    op.add_column(
        PAIRS, sa.Column("source_channel", sa.String(20), server_default="files", nullable=False)
    )
    op.add_column(
        PAIRS,
        sa.Column(
            "details",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default="{}",
            nullable=False,
        ),
    )
    op.execute(f"UPDATE {PAIRS} SET source_severity_raw = initcap(severity)")
    op.alter_column(PAIRS, "source_severity_raw", nullable=False)
    op.alter_column(PAIRS, "ingredient_b_id", nullable=True)
    op.alter_column(PAIRS, "severity", type_=sa.String(20))
    op.create_foreign_key(
        op.f(f"fk_{PAIRS}_subject_b_id_{SUBJECTS}"), PAIRS, SUBJECTS, ["subject_b_id"], ["id"]
    )
    op.create_index("ix_interaction_pairs_subject_b_id", PAIRS, ["subject_b_id"])

    op.drop_constraint("uq_interaction_pairs_pair_source", PAIRS, type_="unique")
    op.create_unique_constraint(
        "uq_interaction_pairs_pair_kind_source",
        PAIRS,
        ["ingredient_a_id", "ingredient_b_id", "subject_b_id", "kind", "source"],
        postgresql_nulls_not_distinct=True,
    )
    op.drop_constraint(_ck(PAIRS, "ordered"), PAIRS, type_="check")
    op.create_check_constraint(
        _ck(PAIRS, "ordered"), PAIRS, "ingredient_b_id IS NULL OR ingredient_a_id < ingredient_b_id"
    )
    op.drop_constraint(_ck(PAIRS, "severity"), PAIRS, type_="check")
    op.create_check_constraint(
        _ck(PAIRS, "severity"),
        PAIRS,
        "severity IN ('major', 'moderate', 'minor', 'unknown', 'no_interaction')",
    )
    op.create_check_constraint(
        _ck(PAIRS, "kind"),
        PAIRS,
        "kind IN ('drug_drug', 'drug_food', 'drug_disease', 'duplication')",
    )
    op.create_check_constraint(_ck(PAIRS, "side_b"), PAIRS, SIDE_B)


def downgrade() -> None:
    # Refuse rather than delete: rows the old table cannot hold must be removed on purpose
    # (re-import the DDInter files after the downgrade if needed).
    count = op.get_bind().scalar(
        sa.text(
            f"SELECT count(*) FROM {PAIRS} WHERE kind <> 'drug_drug' OR severity = 'no_interaction'"
        )
    )
    if count:
        raise RuntimeError(
            f"{count} interaction rows are not drug-drug pairs with a level; the downgrade"
            " would have to delete them. Not done."
        )
    op.drop_constraint(_ck(PAIRS, "side_b"), PAIRS, type_="check")
    op.drop_constraint(_ck(PAIRS, "kind"), PAIRS, type_="check")
    op.drop_constraint(_ck(PAIRS, "severity"), PAIRS, type_="check")
    op.create_check_constraint(
        _ck(PAIRS, "severity"), PAIRS, "severity IN ('major', 'moderate', 'minor', 'unknown')"
    )
    op.drop_constraint(_ck(PAIRS, "ordered"), PAIRS, type_="check")
    op.create_check_constraint(_ck(PAIRS, "ordered"), PAIRS, "ingredient_a_id < ingredient_b_id")
    op.drop_constraint("uq_interaction_pairs_pair_kind_source", PAIRS, type_="unique")
    op.create_unique_constraint(
        "uq_interaction_pairs_pair_source", PAIRS, ["ingredient_a_id", "ingredient_b_id", "source"]
    )
    op.drop_index("ix_interaction_pairs_subject_b_id", table_name=PAIRS)
    op.drop_constraint(op.f(f"fk_{PAIRS}_subject_b_id_{SUBJECTS}"), PAIRS, type_="foreignkey")
    op.alter_column(PAIRS, "severity", type_=sa.String(10))
    op.alter_column(PAIRS, "ingredient_b_id", nullable=False)
    for column in ("details", "source_channel", "source_severity_raw", "subject_b_id", "kind"):
        op.drop_column(PAIRS, column)
    op.drop_table(SUBJECTS)
