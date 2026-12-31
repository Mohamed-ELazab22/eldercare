"""Syndicate registration number on clinician profiles (ADR-042).

- provider_profiles.syndicate_number: digits only, up to 20; asked at sign-up.

Nullable: clinicians who signed up before this change have no number. The demo seed
fills in made-up numbers for the demo clinicians. The number is shown to the operator who
approves the account; it is not checked against any registry.

Revision ID: 0021
Revises: 0020
Create Date: 2027-01-01
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0021"
down_revision: str | None = "0020"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "provider_profiles", sa.Column("syndicate_number", sa.String(length=20), nullable=True)
    )
    op.create_check_constraint(
        op.f("ck_provider_profiles_syndicate_number_digits"),
        "provider_profiles",
        "syndicate_number ~ '^[0-9]{1,20}$'",
    )


def downgrade() -> None:
    # Drops the numbers that were entered; they can be asked again but not recovered.
    op.drop_constraint(
        op.f("ck_provider_profiles_syndicate_number_digits"), "provider_profiles", type_="check"
    )
    op.drop_column("provider_profiles", "syndicate_number")
