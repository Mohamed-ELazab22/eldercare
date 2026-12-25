"""Allergy findings in the safety check (ADR-034).

A finding may now be of type "allergy" (source "patient_record"); it always has severity
"major". Only CHECK constraints change, no data is touched.

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-25
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0011"
down_revision: str | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE = "safety_check_findings"


def _replace(name: str, condition: str) -> None:
    op.drop_constraint(op.f(f"ck_{TABLE}_{name}"), TABLE, type_="check")
    op.create_check_constraint(op.f(f"ck_{TABLE}_{name}"), TABLE, condition)


def upgrade() -> None:
    _replace("finding_type", "finding_type IN ('same_ingredient', 'interaction', 'allergy')")
    _replace("severity_set", "(finding_type = 'same_ingredient') = (severity IS NULL)")
    op.create_check_constraint(
        op.f(f"ck_{TABLE}_allergy_is_major"),
        TABLE,
        "finding_type <> 'allergy' OR severity = 'major'",
    )


def downgrade() -> None:
    # Refuse rather than delete: allergy findings belong to saved checks (audit trail).
    count = op.get_bind().scalar(
        sa.text(f"SELECT count(*) FROM {TABLE} WHERE finding_type = 'allergy'")
    )
    if count:
        raise RuntimeError(
            f"{count} allergy findings exist; the downgrade would have to delete them. Not done."
        )
    op.drop_constraint(op.f(f"ck_{TABLE}_allergy_is_major"), TABLE, type_="check")
    _replace("severity_set", "(finding_type = 'interaction') = (severity IS NOT NULL)")
    _replace("finding_type", "finding_type IN ('same_ingredient', 'interaction')")
