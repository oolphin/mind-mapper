"""Plusieurs personnes par tâche.

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-06
"""

import sqlalchemy as sa

from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if "node_assignee" not in sa.inspect(bind).get_table_names():
        op.create_table(
            "node_assignee",
            sa.Column("node_id", sa.Uuid(), sa.ForeignKey("plan_node.id", ondelete="CASCADE"), primary_key=True),
            sa.Column("user_id", sa.Uuid(), sa.ForeignKey("user_account.id", ondelete="CASCADE"), primary_key=True),
            sa.Column("is_lead", sa.Boolean(), nullable=False, server_default=sa.false()),
        )
    # La personne affectée jusqu'ici devient la responsable de la tâche ; « assignment » ne garde que les équipes.
    op.execute(
        "INSERT INTO node_assignee (node_id, user_id, is_lead) "
        "SELECT a.node_id, a.user_id, true FROM assignment a WHERE a.user_id IS NOT NULL "
        "AND NOT EXISTS (SELECT 1 FROM node_assignee n WHERE n.node_id = a.node_id AND n.user_id = a.user_id)"
    )
    op.execute("DELETE FROM assignment WHERE user_id IS NOT NULL")


def downgrade() -> None:
    op.drop_table("node_assignee")
