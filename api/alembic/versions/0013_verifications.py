"""Vérifications automatiques sur les éléments de check-list (ping, port TCP, page web, DNS).

Colonnes facultatives seulement : les check-lists existantes ne changent pas.

Revision ID: 0013_verifications
Revises: 0012_deplacement_bloc
Create Date: 2026-12-07
"""

import sqlalchemy as sa

from alembic import op

revision = "0013_verifications"
down_revision = "0012_deplacement_bloc"
branch_labels = None
depends_on = None

COLUMNS = (
    ("check_kind", sa.String(8)),
    ("check_target", sa.String(300)),
    ("check_port", sa.Integer()),
    ("check_expect", sa.String(120)),
    ("check_ok", sa.Boolean()),
    ("check_at", sa.DateTime(timezone=True)),
    ("check_detail", sa.String(300)),
)


def upgrade() -> None:
    present = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("checklist_item")}
    with op.batch_alter_table("checklist_item") as batch:
        for name, type_ in COLUMNS:
            if name not in present:
                batch.add_column(sa.Column(name, type_, nullable=True))


def downgrade() -> None:
    present = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("checklist_item")}
    with op.batch_alter_table("checklist_item") as batch:
        for name, _ in reversed(COLUMNS):
            if name in present:
                batch.drop_column(name)
