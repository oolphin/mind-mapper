"""Poids des tâches dans le calcul de l'avancement.

Une seule colonne ajoutée, à 1 pour toutes les tâches existantes : l'avancement affiché
reste celui d'une moyenne simple tant que personne ne change un poids.

Revision ID: 0017_poids_avancement
Revises: 0015_jour_j_notifications
Create Date: 2026-12-07
"""

import sqlalchemy as sa

from alembic import op

revision = "0017_poids_avancement"
down_revision = "0015_jour_j_notifications"
branch_labels = None
depends_on = None


def upgrade() -> None:
    cols = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("plan_node")}
    if "weight" not in cols:
        with op.batch_alter_table("plan_node") as batch:
            batch.add_column(sa.Column("weight", sa.Integer(), nullable=False, server_default="1"))
            batch.create_check_constraint("plan_node_weight_range", "weight BETWEEN 0 AND 10")


def downgrade() -> None:
    with op.batch_alter_table("plan_node") as batch:
        batch.drop_constraint("plan_node_weight_range", type_="check")
        batch.drop_column("weight")
