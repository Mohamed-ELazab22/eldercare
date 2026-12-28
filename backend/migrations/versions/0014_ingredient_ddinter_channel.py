"""Record which DDInter channel introduced each ingredient (M10, ADR-035).

The DDInter 2.0 drug pages list partners that are not in the eight downloaded files
(drugs added in DDInter 2.0, and a few in groups that have no file). The page import now
adds them as ingredients, so a page's partner list is stored in full. `ddinter_channel`
says where an ingredient's DDInter id came from: `files` (every existing row) or `pages`.
The file import only reassigns the ids of `files` ingredients, so it never removes a page
partner.

Upgrade marks as `pages` any ingredient whose generic catalog entry came from the page
import (so a downgrade and upgrade keep the mark). Downgrade drops the column and keeps
the rows; a file import under the old code would then clear the page partners' DDInter
ids, as it did before this revision.

Revision ID: 0014
Revises: 0013
Create Date: 2026-12-28
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0014"
down_revision: str | None = "0013"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE = "ingredients"


def upgrade() -> None:
    op.add_column(
        TABLE,
        sa.Column("ddinter_channel", sa.String(10), nullable=False, server_default="files"),
    )
    op.create_check_constraint(
        op.f("ck_ingredients_ddinter_channel"), TABLE, "ddinter_channel IN ('files', 'pages')"
    )
    # After a downgrade and upgrade, page partners are found again by their generic
    # catalog entry, which the page import gives the pages version.
    op.execute(
        """
        UPDATE ingredients i SET ddinter_channel = 'pages'
        FROM catalog_products p
        WHERE p.kind = 'generic' AND p.product_code = 'DDI-' || i.ddinter_id
          AND p.list_version LIKE 'DDInter 2.0 pages%'
        """
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_ingredients_ddinter_channel"), TABLE, type_="check")
    op.drop_column(TABLE, "ddinter_channel")
