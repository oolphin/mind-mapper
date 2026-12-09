"""Module Coûts (optionnel) : budget de l'intervention, dépenses prévues et réelles et temps passé
sur les tâches, taux horaire des personnes.

Revision ID: 0025_couts
Revises: 0024_modeles_powerpoint
Create Date: 2026-12-09
"""

import sqlalchemy as sa

from alembic import op

revision = "0025_couts"
down_revision = "0024_modeles_powerpoint"
branch_labels = None
depends_on = None

COLUMNS = {
    "project": [("budget", sa.Numeric(14, 2))],
    "plan_node": [("cost_planned", sa.Numeric(14, 2)), ("cost_actual", sa.Numeric(14, 2)), ("spent_min", sa.Integer())],
    "user_account": [("cost_rate", sa.Numeric(14, 2))],
}


def upgrade() -> None:
    insp = sa.inspect(op.get_bind())
    for table, cols in COLUMNS.items():
        present = {c["name"] for c in insp.get_columns(table)}
        missing = [(name, kind) for name, kind in cols if name not in present]
        if missing:
            with op.batch_alter_table(table) as batch:
                for name, kind in missing:
                    batch.add_column(sa.Column(name, kind, nullable=True))


def downgrade() -> None:
    for table, cols in COLUMNS.items():
        with op.batch_alter_table(table) as batch:
            for name, _ in reversed(cols):
                batch.drop_column(name)
