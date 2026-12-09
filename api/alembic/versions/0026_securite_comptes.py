"""Sécurité des comptes : navigateur de chaque session, secrets TOTP chiffrés en base.

- user_session.user_agent : affiché dans « Mes sessions » pour reconnaître chaque appareil ;
- les secrets TOTP déjà enregistrés sont chiffrés avec MM_SECRET_KEY (préfixe « v1: »).
  Sans clé disponible, ils restent tels quels et seront chiffrés à la prochaine connexion.
  Le retour arrière remet les secrets en clair, pour qu'une version précédente les lise.

Revision ID: 0026_securite_comptes
Revises: 0025_couts
Create Date: 2026-12-09
"""

import sqlalchemy as sa

from alembic import op

revision = "0026_securite_comptes"
down_revision = "0025_couts"
branch_labels = None
depends_on = None

USERS = sa.table("user_account", sa.column("id"), sa.column("mfa_secret"), sa.column("mfa_pending"))


def _rewrite(convert) -> None:
    bind = op.get_bind()
    rows = bind.execute(sa.select(USERS.c.id, USERS.c.mfa_secret, USERS.c.mfa_pending)).all()
    for uid, secret, pending in rows:
        new_secret, new_pending = convert(secret), convert(pending)
        if (new_secret, new_pending) != (secret, pending):
            bind.execute(USERS.update().where(USERS.c.id == uid).values(mfa_secret=new_secret, mfa_pending=new_pending))


def upgrade() -> None:
    insp = sa.inspect(op.get_bind())
    if "user_agent" not in {c["name"] for c in insp.get_columns("user_session")}:
        with op.batch_alter_table("user_session") as batch:
            batch.add_column(sa.Column("user_agent", sa.String(300), nullable=True))

    from app import secretbox
    from app.security import seal_totp, totp_is_sealed

    if not secretbox.available():
        return

    def seal(v):
        if not v or totp_is_sealed(v):
            return v
        return seal_totp(v)

    _rewrite(seal)


def downgrade() -> None:
    from app.security import open_totp, totp_is_sealed

    def unseal(v):
        if not v or not totp_is_sealed(v):
            return v
        return open_totp(v) or v

    _rewrite(unseal)
    with op.batch_alter_table("user_session") as batch:
        batch.drop_column("user_agent")
