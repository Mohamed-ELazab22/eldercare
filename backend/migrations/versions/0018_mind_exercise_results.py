"""Daily mind exercise results (M13, ADR-039).

- mind_exercise_results: one row per patient, local day and game, with how many items
  the game had and how many were right (empty for the practice-only games). Nothing about
  what was shown or answered is stored.

Downgrade refuses while any result exists: it is the patient's own data and is never
deleted silently.

Revision ID: 0018
Revises: 0017
Create Date: 2026-12-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0018"
down_revision: str | None = "0017"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "mind_exercise_results",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("patient_id", sa.Uuid(), nullable=False),
        sa.Column("local_date", sa.Date(), nullable=False),
        sa.Column("game", sa.String(length=20), nullable=False),
        sa.Column("items", sa.SmallInteger(), nullable=False),
        sa.Column("correct", sa.SmallInteger(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "game IN ('shopping_list', 'pairs', 'money', 'calendar')",
            name=op.f("ck_mind_exercise_results_game"),
        ),
        sa.CheckConstraint(
            "items BETWEEN 1 AND 10", name=op.f("ck_mind_exercise_results_items_range")
        ),
        sa.CheckConstraint(
            "correct IS NULL OR correct BETWEEN 0 AND items",
            name=op.f("ck_mind_exercise_results_correct_range"),
        ),
        sa.ForeignKeyConstraint(
            ["patient_id"], ["users.id"], name=op.f("fk_mind_exercise_results_patient_id_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_mind_exercise_results")),
        sa.UniqueConstraint("patient_id", "local_date", "game", name="uq_mind_results_day_game"),
    )


def downgrade() -> None:
    count = op.get_bind().scalar(sa.text("SELECT count(*) FROM mind_exercise_results"))
    if count:
        raise RuntimeError(
            f"{count} mind exercise results are stored; the downgrade would delete the"
            " patients' own data. Not done."
        )
    op.drop_table("mind_exercise_results")
