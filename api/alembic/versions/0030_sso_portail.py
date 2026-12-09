"""Connexion SSO (OIDC, SAML) et portail client.

Revision ID: 0030_sso_portail
Revises: 0029_changements_livrables
Create Date: 2026-12-08
"""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from alembic import op

revision = "0030_sso_portail"
down_revision = "0029_changements_livrables"
branch_labels = None
depends_on = None

Json = sa.JSON().with_variant(JSONB(), "postgresql")


def upgrade() -> None:
    tables = sa.inspect(op.get_bind()).get_table_names()
    if "sso_identity" not in tables:
        op.create_table(
            "sso_identity",
            sa.Column("id", sa.Uuid(), primary_key=True),
            sa.Column(
                "user_id", sa.Uuid(), sa.ForeignKey("user_account.id", ondelete="CASCADE"), nullable=False, index=True
            ),
            sa.Column("provider", sa.String(40), nullable=False),
            sa.Column("subject", sa.String(255), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True),
            sa.UniqueConstraint("provider", "subject"),
        )
    if "sso_flow" not in tables:
        op.create_table(
            "sso_flow",
            sa.Column("id", sa.String(64), primary_key=True),
            sa.Column("provider", sa.String(40), nullable=False),
            sa.Column("purpose", sa.String(8), nullable=False, server_default="login"),
            sa.Column("data", Json, nullable=True),
            sa.Column("result", Json, nullable=True),
            sa.Column("created_by", sa.Uuid(), sa.ForeignKey("user_account.id", ondelete="CASCADE"), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=True, index=True),
            sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        )
    if "portal_access" not in tables:
        op.create_table(
            "portal_access",
            sa.Column("id", sa.Uuid(), primary_key=True),
            sa.Column(
                "project_id", sa.Uuid(), sa.ForeignKey("project.id", ondelete="CASCADE"), nullable=False, index=True
            ),
            sa.Column("token_hash", sa.String(64), nullable=False, unique=True),
            sa.Column("name", sa.String(120), nullable=False),
            sa.Column("email", sa.String(254), nullable=True),
            sa.Column("company", sa.String(120), nullable=True),
            sa.Column("password_hash", sa.String(255), nullable=True),
            sa.Column("can_sign", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("show_phases", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_by", sa.Uuid(), sa.ForeignKey("user_account.id", ondelete="SET NULL"), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("failed", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("locked_until", sa.DateTime(timezone=True), nullable=True),
        )
    if "portal_document" not in tables:
        op.create_table(
            "portal_document",
            sa.Column("id", sa.Uuid(), primary_key=True),
            sa.Column(
                "project_id", sa.Uuid(), sa.ForeignKey("project.id", ondelete="CASCADE"), nullable=False, index=True
            ),
            sa.Column("title", sa.String(200), nullable=False),
            sa.Column("filename", sa.String(200), nullable=False),
            sa.Column("mime", sa.String(120), nullable=False),
            sa.Column("size", sa.Integer(), nullable=False),
            sa.Column("sha256", sa.String(64), nullable=False),
            sa.Column("content", sa.LargeBinary(), nullable=False),
            sa.Column("published", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("uploaded_by", sa.Uuid(), sa.ForeignKey("user_account.id", ondelete="SET NULL"), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
        )
    columns = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("acceptance")}
    with op.batch_alter_table("acceptance") as batch:
        if "decided_by_portal" not in columns:
            batch.add_column(sa.Column("decided_by_portal", sa.Uuid(), nullable=True))
            batch.create_foreign_key(
                "fk_acceptance_portal", "portal_access", ["decided_by_portal"], ["id"], ondelete="SET NULL"
            )
        if "signed_name" not in columns:
            batch.add_column(sa.Column("signed_name", sa.String(160), nullable=True))


def downgrade() -> None:
    # La contrainte vers portal_access part avec la colonne (son nom dépend de la façon dont la
    # table a été créée : par cette migration ou d'un bloc par la première).
    with op.batch_alter_table("acceptance") as batch:
        batch.drop_column("decided_by_portal")
        batch.drop_column("signed_name")
    op.drop_table("portal_document")
    op.drop_table("portal_access")
    op.drop_table("sso_flow")
    op.drop_table("sso_identity")
