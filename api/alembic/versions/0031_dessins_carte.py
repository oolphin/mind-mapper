"""Dessin sur la carte : annotations (dessin gardé, bulles de texte) et écriture apprise.

Revision ID: 0031_dessins_carte
Revises: 0030_sso_portail
Create Date: 2026-12-09
"""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from alembic import op

revision = "0031_dessins_carte"
down_revision = "0030_sso_portail"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    json = sa.JSON().with_variant(JSONB(), "postgresql")
    if "map_annotation" not in insp.get_table_names():
        op.create_table(
            "map_annotation",
            sa.Column("id", sa.Uuid(), primary_key=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("project_id", sa.Uuid(), sa.ForeignKey("project.id", ondelete="CASCADE"), nullable=False),
            sa.Column("kind", sa.String(8), nullable=False),
            sa.Column("x", sa.Float(), nullable=False),
            sa.Column("y", sa.Float(), nullable=False),
            sa.Column("w", sa.Float(), nullable=False),
            sa.Column("h", sa.Float(), nullable=False),
            sa.Column("data", json, nullable=False),
            sa.Column("color", sa.String(9), nullable=True),
            sa.Column("created_by", sa.Uuid(), sa.ForeignKey("user_account.id", ondelete="SET NULL"), nullable=True),
        )
        op.create_index("ix_map_annotation_project_id", "map_annotation", ["project_id"])
    cols = {c["name"] for c in insp.get_columns("user_account")}
    if "ink_samples" not in cols:
        op.add_column("user_account", sa.Column("ink_samples", json, nullable=True))


def downgrade() -> None:
    insp = sa.inspect(op.get_bind())
    if "ink_samples" in {c["name"] for c in insp.get_columns("user_account")}:
        op.drop_column("user_account", "ink_samples")
    if "map_annotation" in insp.get_table_names():
        op.drop_index("ix_map_annotation_project_id", table_name="map_annotation")
        op.drop_table("map_annotation")
