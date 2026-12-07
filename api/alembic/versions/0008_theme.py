"""Mode d'affichage choisi par chaque utilisateur (clair, sombre ou système).

Revision ID: 0008_theme
Revises: 0007
Create Date: 2026-12-06
"""

import sqlalchemy as sa

from alembic import op

revision = "0008_theme"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    cols = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("user_account")}
    if "theme_mode" not in cols:
        op.add_column("user_account", sa.Column("theme_mode", sa.String(8), nullable=True))


def downgrade() -> None:
    op.drop_column("user_account", "theme_mode")
