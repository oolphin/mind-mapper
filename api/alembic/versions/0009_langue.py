"""Langue de l'interface choisie par chaque utilisateur (français ou anglais).

Revision ID: 0009_langue
Revises: 0008_theme
Create Date: 2026-12-07
"""

import sqlalchemy as sa

from alembic import op

revision = "0009_langue"
down_revision = "0008_theme"
branch_labels = None
depends_on = None


def upgrade() -> None:
    cols = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("user_account")}
    if "lang" not in cols:
        op.add_column("user_account", sa.Column("lang", sa.String(5), nullable=True))


def downgrade() -> None:
    op.drop_column("user_account", "lang")
