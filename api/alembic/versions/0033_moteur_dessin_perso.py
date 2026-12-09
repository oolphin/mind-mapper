"""Dessin sur la carte : service de reconnaissance personnel de chaque utilisateur.

Revision ID: 0033_moteur_dessin_perso
Revises: 0032_journaux_verrouillage
Create Date: 2026-12-09
"""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from alembic import op

revision = "0033_moteur_dessin_perso"
down_revision = "0032_journaux_verrouillage"
branch_labels = None
depends_on = None


def upgrade() -> None:
    insp = sa.inspect(op.get_bind())
    if "ink_engine" not in {c["name"] for c in insp.get_columns("user_account")}:
        json = sa.JSON().with_variant(JSONB(), "postgresql")
        op.add_column("user_account", sa.Column("ink_engine", json, nullable=True))


def downgrade() -> None:
    insp = sa.inspect(op.get_bind())
    if "ink_engine" in {c["name"] for c in insp.get_columns("user_account")}:
        with op.batch_alter_table("user_account") as b:
            b.drop_column("ink_engine")
