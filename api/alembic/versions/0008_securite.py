"""Anti force brute, sessions inactives et activation du TOTP.

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-06
"""

import sqlalchemy as sa

from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def _columns(table: str) -> set[str]:
    return {c["name"] for c in sa.inspect(op.get_bind()).get_columns(table)}


def upgrade() -> None:
    if "login_attempt" not in sa.inspect(op.get_bind()).get_table_names():
        op.create_table(
            "login_attempt",
            sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
            sa.Column("at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("ip", sa.String(45)),
            sa.Column("email", sa.String(254), nullable=False),
            sa.Column("result", sa.String(16), nullable=False),
        )
        op.create_index("ix_login_attempt_at", "login_attempt", ["at"])
        op.create_index("ix_login_attempt_ip", "login_attempt", ["ip"])
        op.create_index("ix_login_attempt_email", "login_attempt", ["email"])

    if "last_seen_at" not in _columns("user_session"):
        op.add_column("user_session", sa.Column("last_seen_at", sa.DateTime(timezone=True)))
    cols = _columns("user_account")
    if "mfa_pending" not in cols:
        op.add_column("user_account", sa.Column("mfa_pending", sa.String(255)))
    if "mfa_last_step" not in cols:
        op.add_column("user_account", sa.Column("mfa_last_step", sa.Integer))


def downgrade() -> None:
    op.drop_column("user_account", "mfa_last_step")
    op.drop_column("user_account", "mfa_pending")
    op.drop_column("user_session", "last_seen_at")
    op.drop_table("login_attempt")
