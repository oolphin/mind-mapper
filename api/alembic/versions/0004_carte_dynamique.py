"""Carte dynamique : position des tuiles choisie à la main.

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-06
"""

import sqlalchemy as sa

from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Une installation neuve a déjà les colonnes (0001 crée le schéma depuis le modèle courant).
    cols = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("plan_node")}
    if "x" not in cols:
        op.add_column("plan_node", sa.Column("x", sa.Float()))
    if "y" not in cols:
        op.add_column("plan_node", sa.Column("y", sa.Float()))


def downgrade() -> None:
    op.drop_column("plan_node", "y")
    op.drop_column("plan_node", "x")
