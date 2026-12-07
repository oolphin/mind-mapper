"""Jour J et notifications : suivi en direct des tâches, notifications et réglages par personne.

Trois tables nouvelles, aucune donnée existante n'est touchée.

Revision ID: 0015_jour_j_notifications
Revises: 0012_deplacement_bloc
Create Date: 2026-12-07
"""

import sqlalchemy as sa

from alembic import op

revision = "0015_jour_j_notifications"
down_revision = "0012_deplacement_bloc"
branch_labels = None
depends_on = None


def upgrade() -> None:
    tables = set(sa.inspect(op.get_bind()).get_table_names())
    if "node_live" not in tables:
        op.create_table(
            "node_live",
            sa.Column("node_id", sa.Uuid(), sa.ForeignKey("plan_node.id", ondelete="CASCADE"), primary_key=True),
            sa.Column("started_at", sa.DateTime(timezone=True)),
            sa.Column("finished_at", sa.DateTime(timezone=True)),
            sa.Column("blocked_reason", sa.Text()),
            sa.Column("blocked_by", sa.Uuid(), sa.ForeignKey("user_account.id", ondelete="SET NULL")),
            sa.Column("blocked_at", sa.DateTime(timezone=True)),
        )
    if "notification" not in tables:
        op.create_table(
            "notification",
            sa.Column("id", sa.Uuid(), primary_key=True),
            sa.Column("user_id", sa.Uuid(), sa.ForeignKey("user_account.id", ondelete="CASCADE"), nullable=False),
            sa.Column("project_id", sa.Uuid(), sa.ForeignKey("project.id", ondelete="CASCADE")),
            sa.Column("node_id", sa.Uuid()),
            sa.Column("event", sa.String(32), nullable=False),
            sa.Column("title", sa.String(300), nullable=False),
            sa.Column("body", sa.Text()),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("read_at", sa.DateTime(timezone=True)),
        )
        op.create_index("ix_notification_user_id", "notification", ["user_id"])
        op.create_index("ix_notification_created_at", "notification", ["created_at"])
    if "notify_pref" not in tables:
        op.create_table(
            "notify_pref",
            sa.Column("user_id", sa.Uuid(), sa.ForeignKey("user_account.id", ondelete="CASCADE"), primary_key=True),
            sa.Column("email", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("teams_url", sa.String(1000)),
            sa.Column("webhook_url", sa.String(1000)),
            sa.Column("events", sa.JSON(), nullable=False, server_default="{}"),
        )


def downgrade() -> None:
    op.drop_table("notify_pref")
    op.drop_table("notification")
    op.drop_table("node_live")
