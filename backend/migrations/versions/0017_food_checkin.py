"""Food check-in (M11, ADR-037).

- food_checkins: one answered day per patient (a day without a row is Not Recorded,
  derived), with the "None of these" flag, the short optional "Something else" text and
  a copy of the one-time alcohol answer at the time of saving.
- food_checkin_items: the chips chosen that day (keys from data/food_chips.csv).
- food_settings: the patient's one-time, optional alcohol answer.

No interaction result is stored; the doctor's view is computed when it is read.

Downgrade refuses while any food log or answer exists: it is the patient's own data and
is never deleted silently.

Revision ID: 0017
Revises: 0016
Create Date: 2026-12-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0017"
down_revision: str | None = "0016"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "food_checkins",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("patient_id", sa.Uuid(), nullable=False),
        sa.Column("local_date", sa.Date(), nullable=False),
        sa.Column("none_of_these", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("other_text", sa.String(length=100), nullable=True),
        sa.Column("alcohol", sa.String(length=10), nullable=True),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.Column(
            "answered_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "alcohol IS NULL OR alcohol IN ('yes', 'no', 'prefer_not')",
            name=op.f("ck_food_checkins_alcohol"),
        ),
        sa.CheckConstraint(
            "NOT (none_of_these AND other_text IS NOT NULL)",
            name=op.f("ck_food_checkins_none_no_text"),
        ),
        sa.CheckConstraint(
            "char_length(other_text) <= 100", name=op.f("ck_food_checkins_other_text_length")
        ),
        sa.CheckConstraint("version >= 1", name=op.f("ck_food_checkins_version_positive")),
        sa.ForeignKeyConstraint(
            ["patient_id"], ["users.id"], name=op.f("fk_food_checkins_patient_id_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_food_checkins")),
        sa.UniqueConstraint("patient_id", "local_date", name="uq_food_checkins_patient_day"),
    )
    op.create_table(
        "food_settings",
        sa.Column("patient_id", sa.Uuid(), nullable=False),
        sa.Column("alcohol", sa.String(length=10), nullable=False),
        sa.Column(
            "answered_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "alcohol IN ('yes', 'no', 'prefer_not')", name=op.f("ck_food_settings_alcohol")
        ),
        sa.ForeignKeyConstraint(
            ["patient_id"], ["users.id"], name=op.f("fk_food_settings_patient_id_users")
        ),
        sa.PrimaryKeyConstraint("patient_id", name=op.f("pk_food_settings")),
    )
    op.create_table(
        "food_checkin_items",
        sa.Column("checkin_id", sa.Uuid(), nullable=False),
        sa.Column("chip_key", sa.String(length=30), nullable=False),
        sa.ForeignKeyConstraint(
            ["checkin_id"],
            ["food_checkins.id"],
            name=op.f("fk_food_checkin_items_checkin_id_food_checkins"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("checkin_id", "chip_key", name=op.f("pk_food_checkin_items")),
    )


def downgrade() -> None:
    bind = op.get_bind()
    count = bind.scalar(sa.text("SELECT count(*) FROM food_checkins")) + bind.scalar(
        sa.text("SELECT count(*) FROM food_settings")
    )
    if count:
        raise RuntimeError(
            f"{count} food check-ins or answers are stored; the downgrade would delete the"
            " patients' own data. Not done."
        )
    op.drop_table("food_checkin_items")
    op.drop_table("food_settings")
    op.drop_table("food_checkins")
