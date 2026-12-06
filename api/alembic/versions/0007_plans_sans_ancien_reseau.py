"""Plans et équipements sans ancienne adresse (segmentation, nouveaux sous-réseaux).

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-06
"""

import sqlalchemy as sa

from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    cols = {c["name"]: c for c in sa.inspect(op.get_bind()).get_columns("subnet_plan")}
    if not cols["old_cidr"]["nullable"]:
        with op.batch_alter_table("subnet_plan") as batch:
            batch.alter_column("old_cidr", existing_type=cols["old_cidr"]["type"], nullable=True)
    cols = {c["name"]: c for c in sa.inspect(op.get_bind()).get_columns("ip_mapping")}
    if not cols["old_ip"]["nullable"]:
        with op.batch_alter_table("ip_mapping") as batch:
            batch.alter_column("old_ip", existing_type=cols["old_ip"]["type"], nullable=True)


def downgrade() -> None:
    pass
