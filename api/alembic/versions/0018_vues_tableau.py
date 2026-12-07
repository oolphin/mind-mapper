"""Réglages partagés de la vue Tableau (limites par colonne de statut).

Une colonne JSON vide par défaut sur l'intervention : tant que personne ne fixe de limite,
le tableau n'en affiche aucune.

Revision ID: 0018_vues_tableau
Revises: 0017_poids_avancement
Create Date: 2026-12-07
"""

import sqlalchemy as sa

from alembic import op

revision = "0018_vues_tableau"
down_revision = "0017_poids_avancement"
branch_labels = None
depends_on = None


def upgrade() -> None:
    cols = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("project")}
    if "board" not in cols:
        with op.batch_alter_table("project") as batch:
            batch.add_column(sa.Column("board", sa.JSON(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("project") as batch:
        batch.drop_column("board")
