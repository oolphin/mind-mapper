"""Couleurs de repérage : sur les tâches, sous-tâches, jalons, phases et sur l'intervention.

Revision ID: 0023_couleurs
Revises: 0022_recette
Create Date: 2026-12-08
"""

import sqlalchemy as sa

from alembic import op

revision = "0023_couleurs"
down_revision = "0022_recette"
branch_labels = None
depends_on = None


def upgrade() -> None:
    insp = sa.inspect(op.get_bind())
    for table in ("plan_node", "project"):
        if "color" not in {c["name"] for c in insp.get_columns(table)}:
            with op.batch_alter_table(table) as batch:
                batch.add_column(sa.Column("color", sa.String(7), nullable=True))


def downgrade() -> None:
    for table in ("project", "plan_node"):
        with op.batch_alter_table(table) as batch:
            batch.drop_column("color")
