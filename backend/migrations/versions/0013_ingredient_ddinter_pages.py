"""Mark the ingredients whose DDInter 2.0 drug page is imported (M10, ADR-035 point 4).

`ingredients.ddinter_pages_version` holds the page fetch the ingredient came from (for
example "DDInter 2.0 pages fetched 2026-12-28"). DDInter then holds the ingredient's
full partner list, so a pair with it counts as covered. NULL for every ingredient until
the pages are imported.

Revision ID: 0013
Revises: 0012
Create Date: 2026-12-28
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0013"
down_revision: str | None = "0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("ingredients", sa.Column("ddinter_pages_version", sa.String(100), nullable=True))


def downgrade() -> None:
    op.drop_column("ingredients", "ddinter_pages_version")
