"""Registres de pilotage (risques, parties prenantes, SWOT, changements, applications)
et priorité MoSCoW des tâches.

Revision ID: 0019_registres_pilotage
Revises: 0018_vues_tableau
Create Date: 2026-12-07
"""

import sqlalchemy as sa

from alembic import op

revision = "0019_registres_pilotage"
down_revision = "0018_vues_tableau"
branch_labels = None
depends_on = None


def upgrade() -> None:
    insp = sa.inspect(op.get_bind())
    if "moscow" not in {c["name"] for c in insp.get_columns("plan_node")}:
        with op.batch_alter_table("plan_node") as batch:
            batch.add_column(sa.Column("moscow", sa.String(8), nullable=True))
    if not insp.has_table("project_entry"):
        op.create_table(
            "project_entry",
            sa.Column("id", sa.Uuid(), primary_key=True),
            sa.Column("project_id", sa.Uuid(), sa.ForeignKey("project.id", ondelete="CASCADE"), nullable=False),
            sa.Column("kind", sa.String(24), nullable=False),
            sa.Column("position", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("title", sa.String(200), nullable=False),
            sa.Column("notes", sa.Text(), nullable=True),
            sa.Column("owner", sa.String(120), nullable=True),
            sa.Column("category", sa.String(24), nullable=True),
            sa.Column("state", sa.String(24), nullable=True),
            sa.Column("score_a", sa.Integer(), nullable=True),
            sa.Column("score_b", sa.Integer(), nullable=True),
            sa.Column("due_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("links", sa.JSON(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        )
        op.create_index("ix_project_entry_project_id", "project_entry", ["project_id"])


def downgrade() -> None:
    op.drop_index("ix_project_entry_project_id", table_name="project_entry")
    op.drop_table("project_entry")
    with op.batch_alter_table("plan_node") as batch:
        batch.drop_column("moscow")
