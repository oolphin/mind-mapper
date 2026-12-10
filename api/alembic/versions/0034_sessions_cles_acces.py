"""Sécurité des sessions : invitations d'équipe, clés d'accès (WebAuthn), renouvellement du
jeton de session, ressaisie SSO liée à la session et révocation des cookies du portail.

Revision ID: 0034_sessions_cles_acces
Revises: 0033_moteur_dessin_perso
Create Date: 2026-12-10
"""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from alembic import op

revision = "0034_sessions_cles_acces"
down_revision = "0033_moteur_dessin_perso"
branch_labels = None
depends_on = None


def _columns(insp, table: str) -> set[str]:
    return {c["name"] for c in insp.get_columns(table)}


def upgrade() -> None:
    insp = sa.inspect(op.get_bind())
    tables = set(insp.get_table_names())
    json = sa.JSON().with_variant(JSONB(), "postgresql")

    if "team_invitation" not in tables:
        op.create_table(
            "team_invitation",
            sa.Column("team_id", sa.Uuid(), sa.ForeignKey("team.id", ondelete="CASCADE"), primary_key=True),
            sa.Column("user_id", sa.Uuid(), sa.ForeignKey("user_account.id", ondelete="CASCADE"), primary_key=True),
            sa.Column("role", sa.String(16), nullable=False, server_default="membre"),
            sa.Column("invited_by", sa.Uuid(), sa.ForeignKey("user_account.id", ondelete="SET NULL"), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        )

    if "passkey" not in tables:
        op.create_table(
            "passkey",
            sa.Column("id", sa.Uuid(), primary_key=True),
            sa.Column("user_id", sa.Uuid(), sa.ForeignKey("user_account.id", ondelete="CASCADE"), nullable=False),
            sa.Column("credential_id", sa.String(1400), nullable=False, unique=True),
            sa.Column("public_key", sa.LargeBinary(), nullable=False),
            sa.Column("sign_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("transports", json, nullable=True),
            sa.Column("name", sa.String(80), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
        )
        op.create_index("ix_passkey_user_id", "passkey", ["user_id"])

    have = _columns(insp, "user_session")
    for name, col in (
        ("auth_at", sa.Column("auth_at", sa.DateTime(timezone=True), nullable=True)),
        ("auth_method", sa.Column("auth_method", sa.String(16), nullable=True)),
        ("replaced_at", sa.Column("replaced_at", sa.DateTime(timezone=True), nullable=True)),
    ):
        if name not in have:
            op.add_column("user_session", col)

    if "session_version" not in _columns(insp, "portal_access"):
        op.add_column(
            "portal_access", sa.Column("session_version", sa.Integer(), nullable=False, server_default="0")
        )


def downgrade() -> None:
    insp = sa.inspect(op.get_bind())
    tables = set(insp.get_table_names())
    if "session_version" in _columns(insp, "portal_access"):
        with op.batch_alter_table("portal_access") as b:
            b.drop_column("session_version")
    have = _columns(insp, "user_session")
    with op.batch_alter_table("user_session") as b:
        for name in ("replaced_at", "auth_method", "auth_at"):
            if name in have:
                b.drop_column(name)
    if "passkey" in tables:
        op.drop_index("ix_passkey_user_id", table_name="passkey")
        op.drop_table("passkey")
    if "team_invitation" in tables:
        op.drop_table("team_invitation")
