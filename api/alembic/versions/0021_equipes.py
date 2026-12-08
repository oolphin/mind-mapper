"""Équipes autonomes : rôle manager, équipes rattachées aux interventions, tâches partagées.

Les tables team et team_member existent depuis le schéma initial ; on leur ajoute ce qui
manque, puis on crée project_team et node_team.

Revision ID: 0021_equipes
Revises: 0020_checklist_colonnes
Create Date: 2026-12-08
"""

import sqlalchemy as sa

from alembic import op

revision = "0021_equipes"
down_revision = "0020_checklist_colonnes"
branch_labels = None
depends_on = None


def _cols(insp, table: str) -> set[str]:
    return {c["name"] for c in insp.get_columns(table)}


def upgrade() -> None:
    insp = sa.inspect(op.get_bind())
    team = _cols(insp, "team")
    with op.batch_alter_table("team") as batch:
        if "color" not in team:
            batch.add_column(sa.Column("color", sa.String(16), nullable=True))
        if "created_by" not in team:
            batch.add_column(sa.Column("created_by", sa.Uuid(), nullable=True))
            batch.create_foreign_key(
                "team_created_by_fkey", "user_account", ["created_by"], ["id"], ondelete="SET NULL"
            )
    member = _cols(insp, "team_member")
    with op.batch_alter_table("team_member") as batch:
        if "role" not in member:
            batch.add_column(sa.Column("role", sa.String(16), nullable=False, server_default="membre"))
        if "added_at" not in member:
            batch.add_column(sa.Column("added_at", sa.DateTime(timezone=True), nullable=True))
    tables = set(insp.get_table_names())
    if "project_team" not in tables:
        op.create_table(
            "project_team",
            sa.Column("project_id", sa.Uuid(), sa.ForeignKey("project.id", ondelete="CASCADE"), primary_key=True),
            sa.Column("team_id", sa.Uuid(), sa.ForeignKey("team.id", ondelete="CASCADE"), primary_key=True),
            sa.Column("owner", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("role", sa.String(32), nullable=False, server_default="technicien"),
        )
    if "node_team" not in tables:
        op.create_table(
            "node_team",
            sa.Column("node_id", sa.Uuid(), sa.ForeignKey("plan_node.id", ondelete="CASCADE"), primary_key=True),
            sa.Column("team_id", sa.Uuid(), sa.ForeignKey("team.id", ondelete="CASCADE"), primary_key=True),
        )
        op.create_index("ix_node_team_team_id", "node_team", ["team_id"])


def downgrade() -> None:
    op.drop_index("ix_node_team_team_id", table_name="node_team")
    op.drop_table("node_team")
    op.drop_table("project_team")
    with op.batch_alter_table("team_member") as batch:
        batch.drop_column("added_at")
        batch.drop_column("role")
    with op.batch_alter_table("team") as batch:
        batch.drop_constraint("team_created_by_fkey", type_="foreignkey")
        batch.drop_column("created_by")
        batch.drop_column("color")
