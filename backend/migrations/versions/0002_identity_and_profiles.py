"""Identity and profiles (M1): users, refresh_tokens, patient_profiles, provider_profiles.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-13
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Frozen copy of the specialty codes at this revision. A migration must not import app
# constants: if the list changes later, that change needs its own migration.
SPECIALTIES = (
    "general_practice",
    "internal_medicine",
    "geriatrics",
    "cardiology",
    "neurology",
    "orthopedics",
    "endocrinology",
    "rheumatology",
    "pulmonology",
    "nephrology",
    "other",
    "orthopedic",
    "neurological",
    "geriatric",
    "cardiopulmonary",
    "sports",
)


def _timestamp(name: str) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False)


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("email", sa.String(254), nullable=False),
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column("role", sa.String(20), nullable=False),
        sa.Column("account_state", sa.String(20), server_default="active", nullable=False),
        sa.Column("token_version", sa.Integer(), server_default="1", nullable=False),
        sa.Column("deactivated_at", sa.DateTime(timezone=True), nullable=True),
        _timestamp("created_at"),
        _timestamp("updated_at"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_users")),
        sa.UniqueConstraint("email", name=op.f("uq_users_email")),
        sa.CheckConstraint(
            "role IN ('patient', 'doctor', 'physiotherapist')", name=op.f("ck_users_role")
        ),
        sa.CheckConstraint(
            "account_state IN ('active', 'deactivated')", name=op.f("ck_users_account_state")
        ),
        sa.CheckConstraint("email = lower(email)", name=op.f("ck_users_email_lowercase")),
        sa.CheckConstraint(
            "(account_state = 'deactivated') = (deactivated_at IS NOT NULL)",
            name=op.f("ck_users_deactivated_at_matches_state"),
        ),
    )

    op.create_table(
        "refresh_tokens",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("replaced_by_id", sa.Uuid(), nullable=True),
        _timestamp("created_at"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_refresh_tokens")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_refresh_tokens_token_hash")),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_refresh_tokens_user_id_users")
        ),
        sa.ForeignKeyConstraint(
            ["replaced_by_id"],
            ["refresh_tokens.id"],
            name=op.f("fk_refresh_tokens_replaced_by_id_refresh_tokens"),
        ),
    )
    op.create_index(op.f("ix_refresh_tokens_user_id"), "refresh_tokens", ["user_id"])

    op.create_table(
        "patient_profiles",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("full_name", sa.String(120), nullable=False),
        sa.Column("date_of_birth", sa.Date(), nullable=True),
        sa.Column("gender", sa.String(10), nullable=True),
        sa.Column("preferred_language", sa.String(2), server_default="ar", nullable=False),
        sa.Column("timezone", sa.String(64), server_default="Africa/Cairo", nullable=False),
        sa.Column("emergency_contact_name", sa.String(120), nullable=True),
        sa.Column("emergency_contact_phone", sa.String(20), nullable=True),
        sa.Column("emergency_contact_relationship", sa.String(60), nullable=True),
        _timestamp("updated_at"),
        sa.PrimaryKeyConstraint("user_id", name=op.f("pk_patient_profiles")),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_patient_profiles_user_id_users")
        ),
        sa.CheckConstraint("gender IN ('male', 'female')", name=op.f("ck_patient_profiles_gender")),
        sa.CheckConstraint(
            "preferred_language IN ('ar', 'en')",
            name=op.f("ck_patient_profiles_preferred_language"),
        ),
        sa.CheckConstraint(
            "(emergency_contact_name IS NULL) = (emergency_contact_phone IS NULL)",
            name=op.f("ck_patient_profiles_emergency_contact_complete"),
        ),
        sa.CheckConstraint(
            "emergency_contact_relationship IS NULL OR emergency_contact_name IS NOT NULL",
            name=op.f("ck_patient_profiles_emergency_contact_relationship_needs_contact"),
        ),
    )

    specialty_list = ", ".join(f"'{code}'" for code in SPECIALTIES)
    op.create_table(
        "provider_profiles",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("full_name", sa.String(120), nullable=False),
        sa.Column("specialty", sa.String(40), nullable=True),
        sa.Column("demo_institution", sa.String(120), nullable=True),
        sa.Column("is_demo_account", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("profile_completed", sa.Boolean(), server_default="false", nullable=False),
        _timestamp("updated_at"),
        sa.PrimaryKeyConstraint("user_id", name=op.f("pk_provider_profiles")),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_provider_profiles_user_id_users")
        ),
        sa.CheckConstraint(
            f"specialty IN ({specialty_list})", name=op.f("ck_provider_profiles_specialty")
        ),
        sa.CheckConstraint(
            "profile_completed = (length(btrim(full_name)) > 0"
            " AND specialty IS NOT NULL AND demo_institution IS NOT NULL)",
            name=op.f("ck_provider_profiles_profile_completed_matches_fields"),
        ),
    )


def downgrade() -> None:
    op.drop_table("provider_profiles")
    op.drop_table("patient_profiles")
    op.drop_index(op.f("ix_refresh_tokens_user_id"), table_name="refresh_tokens")
    op.drop_table("refresh_tokens")
    op.drop_table("users")
