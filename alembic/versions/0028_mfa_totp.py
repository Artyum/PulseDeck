"""TOTP secrets per user (encrypted at rest).

Revision ID: 0028_mfa_totp
Revises: 0027_ticket_title_len
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0028_mfa_totp"
down_revision = "0027_ticket_title_len"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "mfa_totp_secrets",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("secret_enc", sa.String(length=255), nullable=False),
        sa.Column("key_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_used_step", sa.BigInteger(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id"),
    )
    op.create_index("ix_mfa_totp_secrets_user_id", "mfa_totp_secrets", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_mfa_totp_secrets_user_id", table_name="mfa_totp_secrets")
    op.drop_table("mfa_totp_secrets")
