"""Check-list en tableau : en-têtes sur la tâche, cellules sur chaque point.

Revision ID: 0020_checklist_colonnes
Revises: 0019_registres_pilotage
Create Date: 2026-12-07
"""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from alembic import op

revision = "0020_checklist_colonnes"
down_revision = "0019_registres_pilotage"
branch_labels = None
depends_on = None

Json = sa.JSON().with_variant(JSONB(), "postgresql")


def upgrade() -> None:
    insp = sa.inspect(op.get_bind())
    if "checklist_columns" not in {c["name"] for c in insp.get_columns("plan_node")}:
        with op.batch_alter_table("plan_node") as batch:
            batch.add_column(sa.Column("checklist_columns", Json, nullable=True))
    if "cells" not in {c["name"] for c in insp.get_columns("checklist_item")}:
        with op.batch_alter_table("checklist_item") as batch:
            batch.add_column(sa.Column("cells", Json, nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("checklist_item") as batch:
        batch.drop_column("cells")
    with op.batch_alter_table("plan_node") as batch:
        batch.drop_column("checklist_columns")
