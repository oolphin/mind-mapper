"""Schéma initial, créé à partir du modèle SQLAlchemy.

Revision ID: 0001
Revises:
Create Date: 2026-12-05
"""

from alembic import op
from app import models  # noqa: F401  (enregistre les tables)
from app.db import Base

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    Base.metadata.create_all(op.get_bind())


def downgrade() -> None:
    Base.metadata.drop_all(op.get_bind())
