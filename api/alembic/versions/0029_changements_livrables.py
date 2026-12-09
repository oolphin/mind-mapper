"""Demandes de changement (RFC), fenêtres de maintenance et de gel, livrables documentaires.

Revision ID: 0029_changements_livrables
Revises: 0028_disponibilites_temps
Create Date: 2026-12-08
"""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from alembic import op

revision = "0029_changements_livrables"
down_revision = "0028_disponibilites_temps"
branch_labels = None
depends_on = None


def _stamps() -> list[sa.Column]:
    return [
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
    ]


def _user(name: str) -> sa.Column:
    return sa.Column(name, sa.Uuid(), sa.ForeignKey("user_account.id", ondelete="SET NULL"), nullable=True)


def upgrade() -> None:
    tables = set(sa.inspect(op.get_bind()).get_table_names())
    json = sa.JSON().with_variant(JSONB(), "postgresql")
    if "change_request" not in tables:
        op.create_table(
            "change_request",
            *_stamps(),
            sa.Column("project_id", sa.Uuid(), sa.ForeignKey("project.id", ondelete="CASCADE"), nullable=False),
            sa.Column("number", sa.Integer(), nullable=False),
            sa.Column("title", sa.String(200), nullable=False),
            sa.Column("category", sa.String(16), nullable=False, server_default="normal"),
            sa.Column("state", sa.String(16), nullable=False, server_default="brouillon"),
            sa.Column("description", sa.Text(), nullable=True),
            sa.Column("reason", sa.Text(), nullable=True),
            sa.Column("impact", sa.Text(), nullable=True),
            sa.Column("services", sa.Text(), nullable=True),
            sa.Column("rollback", sa.Text(), nullable=True),
            sa.Column("tests", sa.Text(), nullable=True),
            sa.Column("communication", sa.Text(), nullable=True),
            sa.Column("risk_probability", sa.Integer(), nullable=False, server_default="2"),
            sa.Column("risk_impact", sa.Integer(), nullable=False, server_default="2"),
            sa.Column("downtime_min", sa.Integer(), nullable=True),
            sa.Column("planned_start", sa.DateTime(timezone=True), nullable=True),
            sa.Column("planned_end", sa.DateTime(timezone=True), nullable=True),
            sa.Column("cab_at", sa.DateTime(timezone=True), nullable=True),
            _user("requested_by"),
            sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("round", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("approvers", sa.JSON(), nullable=True),
            sa.Column("approvals", sa.JSON(), nullable=True),
            sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("outcome", sa.String(16), nullable=True),
            sa.Column("review", sa.Text(), nullable=True),
            sa.Column("history", sa.JSON(), nullable=True),
            sa.UniqueConstraint("project_id", "number", name="change_request_project_id_number_key"),
        )
        op.create_index("ix_change_request_project_id", "change_request", ["project_id"])
    if "change_window" not in tables:
        op.create_table(
            "change_window",
            *_stamps(),
            sa.Column("project_id", sa.Uuid(), sa.ForeignKey("project.id", ondelete="CASCADE"), nullable=True),
            sa.Column("kind", sa.String(16), nullable=False),
            sa.Column("title", sa.String(160), nullable=False),
            sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("ends_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("weekly", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("until", sa.DateTime(timezone=True), nullable=True),
            sa.Column("notes", sa.Text(), nullable=True),
            _user("created_by"),
        )
        op.create_index("ix_change_window_project_id", "change_window", ["project_id"])
    if "doc_template" not in tables:
        op.create_table(
            "doc_template",
            *_stamps(),
            sa.Column("kind", sa.String(24), nullable=False),
            sa.Column("name", sa.String(120), nullable=False),
            sa.Column("lang", sa.String(2), nullable=False, server_default="fr"),
            sa.Column("description", sa.String(300), nullable=True),
            sa.Column("body", sa.Text(), nullable=False),
            sa.Column("builtin", sa.String(24), nullable=True),
            _user("created_by"),
            sa.UniqueConstraint("builtin", name="doc_template_builtin_key"),
        )
    if "project_doc" not in tables:
        op.create_table(
            "project_doc",
            *_stamps(),
            sa.Column("project_id", sa.Uuid(), sa.ForeignKey("project.id", ondelete="CASCADE"), nullable=False),
            sa.Column("template_id", sa.Uuid(), sa.ForeignKey("doc_template.id", ondelete="SET NULL"), nullable=True),
            sa.Column("kind", sa.String(24), nullable=False),
            sa.Column("title", sa.String(200), nullable=False),
            sa.Column("lang", sa.String(2), nullable=False, server_default="fr"),
            sa.Column("body", sa.Text(), nullable=False),
            sa.Column("status", sa.String(16), nullable=False, server_default="brouillon"),
            sa.Column("doc_version", sa.String(16), nullable=False, server_default="0.1"),
            sa.Column("change_id", sa.Uuid(), sa.ForeignKey("change_request.id", ondelete="SET NULL"), nullable=True),
            _user("created_by"),
            _user("updated_by"),
        )
        op.create_index("ix_project_doc_project_id", "project_doc", ["project_id"])
    if "project_doc_revision" not in tables:
        op.create_table(
            "project_doc_revision",
            sa.Column("id", sa.Uuid(), primary_key=True),
            sa.Column("doc_id", sa.Uuid(), sa.ForeignKey("project_doc.id", ondelete="CASCADE"), nullable=False),
            sa.Column("number", sa.Integer(), nullable=False),
            sa.Column("doc_version", sa.String(16), nullable=False),
            sa.Column("title", sa.String(200), nullable=False),
            sa.Column("note", sa.Text(), nullable=True),
            sa.Column("blocks", json, nullable=False),
            _user("created_by"),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
            sa.UniqueConstraint("doc_id", "number", name="project_doc_revision_doc_id_number_key"),
        )
        op.create_index("ix_project_doc_revision_doc_id", "project_doc_revision", ["doc_id"])


def downgrade() -> None:
    op.drop_index("ix_project_doc_revision_doc_id", table_name="project_doc_revision")
    op.drop_table("project_doc_revision")
    op.drop_index("ix_project_doc_project_id", table_name="project_doc")
    op.drop_table("project_doc")
    op.drop_table("doc_template")
    op.drop_index("ix_change_window_project_id", table_name="change_window")
    op.drop_table("change_window")
    op.drop_index("ix_change_request_project_id", table_name="change_request")
    op.drop_table("change_request")
