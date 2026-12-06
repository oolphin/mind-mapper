"""Intervenants sans accès et suppression des comptes.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-06
"""

import sqlalchemy as sa

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Une installation neuve a déjà tout (0001 crée le schéma depuis le modèle courant).
    cols = {c["name"]: c for c in sa.inspect(op.get_bind()).get_columns("user_account")}
    if "has_login" not in cols:
        op.add_column("user_account", sa.Column("has_login", sa.Boolean(), nullable=False, server_default=sa.true()))
    if "deleted_at" not in cols:
        op.add_column("user_account", sa.Column("deleted_at", sa.DateTime(timezone=True)))
    if not cols["email"]["nullable"]:
        op.alter_column("user_account", "email", existing_type=sa.String(254), nullable=True)


def downgrade() -> None:
    op.drop_column("user_account", "deleted_at")
    op.drop_column("user_account", "has_login")
