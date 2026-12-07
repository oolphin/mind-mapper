"""Planning et retour arrière : durée, début au plus tôt, étape de retour arrière, point de non-retour.

Colonnes facultatives seulement : les cartes existantes gardent leurs données telles quelles.

Revision ID: 0013_planning
Revises: 0012_deplacement_bloc
Create Date: 2026-12-07
"""

import sqlalchemy as sa

from alembic import op

revision = "0013_planning"
down_revision = "0012_deplacement_bloc"
branch_labels = None
depends_on = None

COLUMNS = (
    sa.Column("start_at", sa.DateTime(timezone=True), nullable=True),
    sa.Column("duration_min", sa.Integer(), nullable=True),
    sa.Column("rollback_plan", sa.Text(), nullable=True),
    sa.Column("rollback_min", sa.Integer(), nullable=True),
    sa.Column("is_no_return", sa.Boolean(), nullable=False, server_default=sa.false()),
)


def upgrade() -> None:
    existing = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("plan_node")}
    with op.batch_alter_table("plan_node") as batch:
        for col in COLUMNS:
            if col.name not in existing:
                batch.add_column(col.copy())


def downgrade() -> None:
    existing = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("plan_node")}
    with op.batch_alter_table("plan_node") as batch:
        for col in reversed(COLUMNS):
            if col.name in existing:
                batch.drop_column(col.name)
