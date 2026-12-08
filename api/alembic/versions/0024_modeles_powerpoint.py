"""Modèles PowerPoint de société pour les présentations exportées.

Revision ID: 0024_modeles_powerpoint
Revises: 0023_couleurs
Create Date: 2026-12-08
"""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from alembic import op

revision = "0024_modeles_powerpoint"
down_revision = "0023_couleurs"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if "export_template" in sa.inspect(op.get_bind()).get_table_names():
        return
    op.create_table(
        "export_template",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("filename", sa.String(200), nullable=False),
        sa.Column("content", sa.LargeBinary(), nullable=False),
        sa.Column("size", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("info", sa.JSON().with_variant(JSONB(), "postgresql"), nullable=True),
        sa.Column("thumbnail", sa.LargeBinary(), nullable=True),
        sa.Column("cover_layout", sa.Integer(), nullable=True),
        sa.Column("content_layout", sa.Integer(), nullable=True),
        sa.Column("panel", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_by", sa.Uuid(), sa.ForeignKey("user_account.id", ondelete="SET NULL"), nullable=True),
    )


def downgrade() -> None:
    op.drop_table("export_template")
