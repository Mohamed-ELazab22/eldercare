"""Clinician approval before patient access (ADR-042).

- provider_profiles.verification_status: 'pending' or 'approved'.

Every clinician who already exists is set to 'approved' (the demo clinicians and anyone
who signed up before this change), so nothing that works today stops working. After
that, a new row starts as 'pending'.

Downgrade refuses while any clinician is pending: without the column that account would
get full access at once.

Revision ID: 0020
Revises: 0019
Create Date: 2026-12-31
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0020"
down_revision: str | None = "0019"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # The temporary default 'approved' fills the existing rows; the real default for new
    # rows is then set to 'pending'.
    op.add_column(
        "provider_profiles",
        sa.Column(
            "verification_status",
            sa.String(length=20),
            nullable=False,
            server_default="approved",
        ),
    )
    op.alter_column("provider_profiles", "verification_status", server_default="pending")
    op.create_check_constraint(
        op.f("ck_provider_profiles_verification_status"),
        "provider_profiles",
        "verification_status IN ('pending', 'approved')",
    )


def downgrade() -> None:
    count = op.get_bind().scalar(
        sa.text("SELECT count(*) FROM provider_profiles WHERE verification_status = 'pending'")
    )
    if count:
        raise RuntimeError(
            f"{count} clinician accounts are pending approval; without the column they would"
            " get full access. Approve or deactivate them first. Not done."
        )
    op.drop_constraint(
        op.f("ck_provider_profiles_verification_status"), "provider_profiles", type_="check"
    )
    op.drop_column("provider_profiles", "verification_status")
