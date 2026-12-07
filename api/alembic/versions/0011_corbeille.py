"""Corbeille : interventions et tâches supprimées restent restaurables jusqu'à la purge.

Aucune donnée existante n'est touchée : on ajoute une colonne facultative et une table.

Revision ID: 0011_corbeille
Revises: 0010_double_auth_obligatoire
Create Date: 2026-12-07
"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0011_corbeille"
down_revision = "0010_double_auth_obligatoire"
branch_labels = None
depends_on = None


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    cols = {c["name"] for c in inspector.get_columns("project")}
    if "deleted_by" not in cols:
        with op.batch_alter_table("project") as batch:
            batch.add_column(sa.Column("deleted_by", sa.Uuid(), nullable=True))
            batch.create_foreign_key(
                "project_deleted_by_fkey", "user_account", ["deleted_by"], ["id"], ondelete="SET NULL"
            )
    if "node_trash" not in inspector.get_table_names():
        op.create_table(
            "node_trash",
            sa.Column("id", sa.Uuid(), primary_key=True),
            sa.Column("project_id", sa.Uuid(), sa.ForeignKey("project.id", ondelete="CASCADE"), nullable=False),
            sa.Column("root_id", sa.Uuid(), nullable=False),
            sa.Column("title", sa.String(200), nullable=False),
            sa.Column("count", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("payload", sa.JSON().with_variant(postgresql.JSONB(), "postgresql"), nullable=False),
            sa.Column("deleted_by", sa.Uuid(), sa.ForeignKey("user_account.id", ondelete="SET NULL")),
            sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_node_trash_project_id", "node_trash", ["project_id"])
        op.create_index("ix_node_trash_root_id", "node_trash", ["root_id"])
        op.create_index("ix_node_trash_deleted_at", "node_trash", ["deleted_at"])


def downgrade() -> None:
    op.drop_table("node_trash")
    with op.batch_alter_table("project") as batch:
        batch.drop_constraint("project_deleted_by_fkey", type_="foreignkey")
        batch.drop_column("deleted_by")
