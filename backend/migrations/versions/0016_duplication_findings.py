"""Therapeutic duplication as a finding (M10, after M10-E).

A check may now report two ingredients that DDInter's drug pages place in the same
drug class for therapeutic duplication (finding type `duplication`). DDInter gives no
level for these, so, like `same_ingredient`, the finding has no severity. `drug_class`
holds DDInter's class name exactly as the page gives it, and is set only for
duplication findings.

Downgrade refuses while duplication findings exist: stored checks are a record and are
never rewritten silently.

Revision ID: 0016
Revises: 0015
Create Date: 2026-12-28
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0016"
down_revision: str | None = "0015"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE = "safety_check_findings"


def _replace(name: str, condition: str) -> None:
    op.drop_constraint(op.f(f"ck_{TABLE}_{name}"), TABLE, type_="check")
    op.create_check_constraint(op.f(f"ck_{TABLE}_{name}"), TABLE, condition)


def upgrade() -> None:
    op.add_column(TABLE, sa.Column("drug_class", sa.String(100), nullable=True))
    _replace(
        "finding_type",
        "finding_type IN ('same_ingredient', 'interaction', 'allergy', 'duplication')",
    )
    _replace(
        "severity_set",
        "(finding_type IN ('same_ingredient', 'duplication')) = (severity IS NULL)",
    )
    op.create_check_constraint(
        op.f(f"ck_{TABLE}_drug_class_set"),
        TABLE,
        "(finding_type = 'duplication') = (drug_class IS NOT NULL)",
    )


def downgrade() -> None:
    count = op.get_bind().scalar(
        sa.text(f"SELECT count(*) FROM {TABLE} WHERE finding_type = 'duplication'")
    )
    if count:
        raise RuntimeError(
            f"{count} stored findings are therapeutic duplications; the downgrade would have"
            " to delete them. Not done."
        )
    op.drop_constraint(op.f(f"ck_{TABLE}_drug_class_set"), TABLE, type_="check")
    _replace("severity_set", "(finding_type = 'same_ingredient') = (severity IS NULL)")
    _replace("finding_type", "finding_type IN ('same_ingredient', 'interaction', 'allergy')")
    op.drop_column(TABLE, "drug_class")
