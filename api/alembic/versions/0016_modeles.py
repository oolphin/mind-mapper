"""Bibliothèque de modèles : type, origine et auteur d'un modèle d'intervention.

La table « template » existe depuis le schéma initial mais ne servait pas encore. On lui ajoute
trois colonnes facultatives ; aucune donnée existante n'est touchée.

Revision ID: 0016_modeles
Revises: 0015_jour_j_notifications
Create Date: 2026-12-07
"""

import sqlalchemy as sa

from alembic import op

revision = "0016_modeles"
down_revision = "0015_jour_j_notifications"
branch_labels = None
depends_on = None


def upgrade() -> None:
    cols = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("template")}
    with op.batch_alter_table("template") as batch:
        if "kind" not in cols:
            batch.add_column(sa.Column("kind", sa.String(32), nullable=True))
        if "source_code" not in cols:
            batch.add_column(sa.Column("source_code", sa.String(32), nullable=True))
        if "created_by" not in cols:
            batch.add_column(sa.Column("created_by", sa.Uuid(), nullable=True))
            batch.create_foreign_key(
                "template_created_by_fkey", "user_account", ["created_by"], ["id"], ondelete="SET NULL"
            )


def downgrade() -> None:
    with op.batch_alter_table("template") as batch:
        batch.drop_constraint("template_created_by_fkey", type_="foreignkey")
        batch.drop_column("created_by")
        batch.drop_column("source_code")
        batch.drop_column("kind")
