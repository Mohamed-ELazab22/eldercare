"""Health-data consent at sign-up (M16, ADR-041).

- users.health_data_consent_at: when the person ticked the consent box.
- users.health_data_consent_version: which consent text they agreed to.

Both are empty for accounts made before this migration; those people are asked once, at
their next sign-in. Both are set together or not at all.

Downgrade refuses while any consent is stored: it is the record of what a person agreed
to and is never deleted silently.

Revision ID: 0019
Revises: 0018
Create Date: 2026-12-31
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0019"
down_revision: str | None = "0018"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("users", sa.Column("health_data_consent_at", sa.DateTime(timezone=True)))
    op.add_column("users", sa.Column("health_data_consent_version", sa.String(length=20)))
    op.create_check_constraint(
        op.f("ck_users_consent_fields_together"),
        "users",
        "(health_data_consent_at IS NULL) = (health_data_consent_version IS NULL)",
    )


def downgrade() -> None:
    count = op.get_bind().scalar(
        sa.text("SELECT count(*) FROM users WHERE health_data_consent_at IS NOT NULL")
    )
    if count:
        raise RuntimeError(
            f"{count} accounts have a stored health-data consent; the downgrade would delete"
            " what they agreed to. Not done."
        )
    op.drop_constraint(op.f("ck_users_consent_fields_together"), "users", type_="check")
    op.drop_column("users", "health_data_consent_version")
    op.drop_column("users", "health_data_consent_at")
