"""Déplacement des tâches sur la carte choisi par chaque utilisateur : en bloc ou tuile seule.

Revision ID: 0012_deplacement_bloc
Revises: 0011_corbeille
Create Date: 2026-12-07
"""

import sqlalchemy as sa

from alembic import op

revision = "0012_deplacement_bloc"
down_revision = "0011_corbeille"
branch_labels = None
depends_on = None


def upgrade() -> None:
    cols = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("user_account")}
    if "drag_mode" not in cols:
        op.add_column("user_account", sa.Column("drag_mode", sa.String(8), nullable=True))


def downgrade() -> None:
    op.drop_column("user_account", "drag_mode")
