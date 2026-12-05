"""Changement de mot de passe obligatoire.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-05
"""

import sqlalchemy as sa

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def _columns() -> set[str]:
    return {c["name"] for c in sa.inspect(op.get_bind()).get_columns("user_account")}


def upgrade() -> None:
    # Une installation neuve a déjà ces colonnes (0001 crée le schéma depuis le modèle courant).
    cols = _columns()
    if "must_change_password" not in cols:
        op.add_column(
            "user_account",
            sa.Column("must_change_password", sa.Boolean(), nullable=False, server_default=sa.false()),
        )
    if "password_changed_at" not in cols:
        op.add_column("user_account", sa.Column("password_changed_at", sa.DateTime(timezone=True)))


def downgrade() -> None:
    op.drop_column("user_account", "password_changed_at")
    op.drop_column("user_account", "must_change_password")
