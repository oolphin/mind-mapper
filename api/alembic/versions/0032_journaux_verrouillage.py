"""Journaux visibles par l'administrateur et verrouillage des comptes paramétrable.

Revision ID: 0032_journaux_verrouillage
Revises: 0031_dessins_carte
Create Date: 2026-12-09
"""

import sqlalchemy as sa

from alembic import op

revision = "0032_journaux_verrouillage"
down_revision = "0031_dessins_carte"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    tables = insp.get_table_names()
    cols = {c["name"] for c in insp.get_columns("login_attempt")}
    with op.batch_alter_table("login_attempt") as b:
        if "user_agent" not in cols:
            b.add_column(sa.Column("user_agent", sa.String(300), nullable=True))
        if "source" not in cols:
            b.add_column(sa.Column("source", sa.String(16), nullable=True))
    if "account_lock" not in tables:
        op.create_table(
            "account_lock",
            sa.Column("email", sa.String(254), primary_key=True),
            sa.Column("locked_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("ip", sa.String(45), nullable=True),
            sa.Column("failures", sa.Integer(), nullable=False, server_default="0"),
        )
    if "server_log" not in tables:
        op.create_table(
            "server_log",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("at", sa.DateTime(timezone=True), nullable=True, index=True),
            sa.Column("level", sa.String(10), nullable=False),
            sa.Column("logger", sa.String(80), nullable=False),
            sa.Column("message", sa.Text(), nullable=False),
            sa.Column("method", sa.String(8), nullable=True),
            sa.Column("path", sa.String(300), nullable=True),
            sa.Column("ip", sa.String(45), nullable=True),
            sa.Column("trace", sa.Text(), nullable=True),
        )
    if "log_cursor" not in tables:
        op.create_table(
            "log_cursor",
            sa.Column("source", sa.String(16), primary_key=True),
            sa.Column("last_id", sa.Integer(), nullable=False, server_default="0"),
        )
    # Recherche par action et par période dans le journal d'audit
    idx = {i["name"] for i in insp.get_indexes("audit_log")}
    if "ix_audit_log_action" not in idx:
        op.create_index("ix_audit_log_action", "audit_log", ["action"])


def downgrade() -> None:
    op.drop_index("ix_audit_log_action", table_name="audit_log")
    op.drop_table("log_cursor")
    op.drop_table("server_log")
    op.drop_table("account_lock")
    with op.batch_alter_table("login_attempt") as b:
        b.drop_column("source")
        b.drop_column("user_agent")
