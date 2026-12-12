"""Add users.failed_login_count and failed_login_at.

Revision ID: 0029_login_lockout
Revises: 0028_mfa_totp
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0029_login_lockout"
down_revision = "0028_mfa_totp"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column(
            "failed_login_count",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
    )
    op.add_column(
        "users",
        sa.Column("failed_login_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("users", "failed_login_at")
    op.drop_column("users", "failed_login_count")
