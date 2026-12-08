"""Rapports planifiés, commentaires et pièces jointes des tâches, abonnements d'agenda.

Revision ID: 0025_rapports_commentaires_agenda
Revises: 0024_modeles_powerpoint
Create Date: 2026-12-08
"""

import sqlalchemy as sa

from alembic import op

revision = "0025_rapports_commentaires_agenda"
down_revision = "0024_modeles_powerpoint"
branch_labels = None
depends_on = None


def upgrade() -> None:
    existing = set(sa.inspect(op.get_bind()).get_table_names())
    if "scheduled_report" not in existing:
        op.create_table(
            "scheduled_report",
            sa.Column("id", sa.Uuid(), primary_key=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("project_id", sa.Uuid(), sa.ForeignKey("project.id", ondelete="CASCADE"), nullable=False),
            sa.Column("name", sa.String(120), nullable=False),
            sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("frequency", sa.String(8), nullable=False, server_default="weekly"),
            sa.Column("weekday", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("monthday", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("hour", sa.Integer(), nullable=False, server_default="8"),
            sa.Column("minute", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("timezone", sa.String(64), nullable=False, server_default="Europe/Paris"),
            sa.Column("workdays", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("lang", sa.String(2), nullable=False, server_default="fr"),
            sa.Column("content", sa.JSON(), nullable=True),
            sa.Column("theme", sa.String(60), nullable=True),
            sa.Column("recipients", sa.JSON(), nullable=True),
            sa.Column("next_run_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("last_run_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("last_status", sa.String(8), nullable=True),
            sa.Column("last_detail", sa.Text(), nullable=True),
            sa.Column("created_by", sa.Uuid(), sa.ForeignKey("user_account.id", ondelete="SET NULL"), nullable=True),
        )
        op.create_index("ix_scheduled_report_project_id", "scheduled_report", ["project_id"])
        op.create_index("ix_scheduled_report_next_run_at", "scheduled_report", ["next_run_at"])
    if "node_comment" not in existing:
        op.create_table(
            "node_comment",
            sa.Column("id", sa.Uuid(), primary_key=True),
            sa.Column("project_id", sa.Uuid(), sa.ForeignKey("project.id", ondelete="CASCADE"), nullable=False),
            sa.Column("node_id", sa.Uuid(), nullable=False),
            sa.Column("author_id", sa.Uuid(), sa.ForeignKey("user_account.id", ondelete="SET NULL"), nullable=True),
            sa.Column("body", sa.Text(), nullable=False, server_default=""),
            sa.Column("mentions", sa.JSON(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("edited_at", sa.DateTime(timezone=True), nullable=True),
        )
        op.create_index("ix_node_comment_project_id", "node_comment", ["project_id"])
        op.create_index("ix_node_comment_node_id", "node_comment", ["node_id"])
        op.create_index("ix_node_comment_created_at", "node_comment", ["created_at"])
    if "comment_attachment" not in existing:
        op.create_table(
            "comment_attachment",
            sa.Column("id", sa.Uuid(), primary_key=True),
            sa.Column("comment_id", sa.Uuid(), sa.ForeignKey("node_comment.id", ondelete="CASCADE"), nullable=False),
            sa.Column("filename", sa.String(200), nullable=False),
            sa.Column("mime", sa.String(120), nullable=False),
            sa.Column("size", sa.Integer(), nullable=False),
            sa.Column("sha256", sa.String(64), nullable=False),
            sa.Column("content", sa.LargeBinary(), nullable=False),
            sa.Column("created_by", sa.Uuid(), sa.ForeignKey("user_account.id", ondelete="SET NULL"), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_comment_attachment_comment_id", "comment_attachment", ["comment_id"])
    if "calendar_feed" not in existing:
        op.create_table(
            "calendar_feed",
            sa.Column("id", sa.Uuid(), primary_key=True),
            sa.Column("user_id", sa.Uuid(), sa.ForeignKey("user_account.id", ondelete="CASCADE"), nullable=False),
            sa.Column("token_hash", sa.String(64), nullable=False, unique=True),
            sa.Column("scope", sa.String(8), nullable=False, server_default="mine"),
            sa.Column("project_id", sa.Uuid(), sa.ForeignKey("project.id", ondelete="CASCADE"), nullable=True),
            sa.Column("name", sa.String(80), nullable=False),
            sa.Column("options", sa.JSON(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
        )
        op.create_index("ix_calendar_feed_user_id", "calendar_feed", ["user_id"])


def downgrade() -> None:
    op.drop_table("calendar_feed")
    op.drop_table("comment_attachment")
    op.drop_table("node_comment")
    op.drop_table("scheduled_report")
