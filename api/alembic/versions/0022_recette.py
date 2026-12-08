"""Validation de recette : demande, décision, réserves à lever, sur une tâche, une phase ou
toute l'intervention.

Revision ID: 0022_recette
Revises: 0021_equipes
Create Date: 2026-12-08
"""

import sqlalchemy as sa

from alembic import op

revision = "0022_recette"
down_revision = "0021_equipes"
branch_labels = None
depends_on = None


def upgrade() -> None:
    tables = set(sa.inspect(op.get_bind()).get_table_names())
    if "acceptance" not in tables:
        op.create_table(
            "acceptance",
            sa.Column("id", sa.Uuid(), primary_key=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("project_id", sa.Uuid(), sa.ForeignKey("project.id", ondelete="CASCADE"), nullable=False),
            sa.Column("node_id", sa.Uuid(), sa.ForeignKey("plan_node.id", ondelete="CASCADE"), nullable=True),
            sa.Column("state", sa.String(32), nullable=False, server_default="a_recetter"),
            sa.Column("round", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("requested_by", sa.Uuid(), sa.ForeignKey("user_account.id", ondelete="SET NULL"), nullable=True),
            sa.Column("requested_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("request_note", sa.Text(), nullable=True),
            sa.Column("validators", sa.JSON(), nullable=True),
            sa.Column("decided_by", sa.Uuid(), sa.ForeignKey("user_account.id", ondelete="SET NULL"), nullable=True),
            sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("decision_comment", sa.Text(), nullable=True),
            sa.Column("history", sa.JSON(), nullable=True),
            sa.UniqueConstraint("node_id", name="acceptance_node_id_key"),
        )
        op.create_index("ix_acceptance_project_id", "acceptance", ["project_id"])
    if "acceptance_reserve" not in tables:
        op.create_table(
            "acceptance_reserve",
            sa.Column("id", sa.Uuid(), primary_key=True),
            sa.Column("acceptance_id", sa.Uuid(), sa.ForeignKey("acceptance.id", ondelete="CASCADE"), nullable=False),
            sa.Column("position", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("label", sa.String(300), nullable=False),
            sa.Column("severity", sa.String(16), nullable=False, server_default="mineure"),
            sa.Column("due_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_by", sa.Uuid(), sa.ForeignKey("user_account.id", ondelete="SET NULL"), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("lifted_by", sa.Uuid(), sa.ForeignKey("user_account.id", ondelete="SET NULL"), nullable=True),
            sa.Column("lifted_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("lift_comment", sa.Text(), nullable=True),
        )
        op.create_index("ix_acceptance_reserve_acceptance_id", "acceptance_reserve", ["acceptance_id"])


def downgrade() -> None:
    op.drop_index("ix_acceptance_reserve_acceptance_id", table_name="acceptance_reserve")
    op.drop_table("acceptance_reserve")
    op.drop_index("ix_acceptance_project_id", table_name="acceptance")
    op.drop_table("acceptance")
