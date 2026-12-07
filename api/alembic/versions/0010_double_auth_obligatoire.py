"""Double authentification à configurer dès la première connexion (premier administrateur).

Revision ID: 0010_double_auth_obligatoire
Revises: 0009_langue
Create Date: 2026-12-07
"""

import sqlalchemy as sa

from alembic import op

revision = "0010_double_auth_obligatoire"
down_revision = "0009_langue"
branch_labels = None
depends_on = None


def upgrade() -> None:
    cols = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("user_account")}
    if "must_enroll_mfa" not in cols:
        # Comptes existants : rien ne change pour eux.
        op.add_column(
            "user_account",
            sa.Column("must_enroll_mfa", sa.Boolean(), nullable=False, server_default=sa.false()),
        )


def downgrade() -> None:
    op.drop_column("user_account", "must_enroll_mfa")
