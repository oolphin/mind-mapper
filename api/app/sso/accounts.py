"""Compte ouvert par une connexion SSO : à qui la réponse correspond, ce qu'on lui donne.

La décision (decide) ne touche à rien : elle sert aussi à l'essai de l'administrateur, qui
voit ce qu'une vraie connexion ferait. apply() l'applique ensuite.

Correspondance d'une identité avec un compte :

1. le lien déjà fait (fournisseur, sujet) ;
2. sinon l'adresse e-mail, si le fournisseur la donne (et la dit vérifiée en OIDC), mais
   seulement vers un compte SSO ou un intervenant sans connexion : un compte local ou RADIUS
   n'est jamais pris par le SSO, sinon un fournisseur mal réglé ouvrirait le compte de secours ;
3. sinon un nouveau compte, si la création automatique est permise.
"""

import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import audit
from .. import teams as teams_mod
from ..models import SsoIdentity, Team, TeamMember, TeamRole, User
from .settings import Identity, Provider, admin_from_groups, allowed, teams_from_groups

# Raisons de refus, reprises telles quelles par l'écran de connexion (?sso_error=…)
REFUSALS = {
    "group": "Votre compte n'appartient à aucun groupe autorisé à utiliser l'application",
    "local_conflict": "Un compte local existe déjà avec cette adresse : connectez-vous avec son mot de passe",
    "unknown": "Aucun compte ne correspond et la création automatique est désactivée",
    "inactive": "Ce compte est désactivé",
    "no_email": "Le fournisseur ne transmet pas d'adresse e-mail vérifiée",
    "linked_elsewhere": "Cette adresse est déjà reliée à un autre fournisseur d'identité",
}


@dataclass
class TeamChange:
    team_id: uuid.UUID
    name: str
    role: str | None  # None : retiré de l'équipe
    before: str | None


@dataclass
class Decision:
    ok: bool
    reason: str = ""
    user: User | None = None
    action: str = ""  # existing, link, create
    admin: bool | None = None
    teams: list[TeamChange] = field(default_factory=list)

    def summary(self) -> dict:
        return {
            "ok": self.ok,
            "reason": self.reason,
            "message": REFUSALS.get(self.reason, ""),
            "action": self.action,
            "account": self.user.email if self.user is not None else None,
            "admin": self.admin,
            "teams": [{"name": t.name, "role": t.role, "before": t.before} for t in self.teams],
        }


async def _team_changes(db: AsyncSession, p: Provider, ident: Identity, user: User | None) -> list[TeamChange]:
    wanted, managed = teams_from_groups(p, ident.groups)
    if not managed:
        return []
    names = dict((await db.execute(select(Team.id, Team.name).where(Team.id.in_(managed)))).all())
    current: dict[uuid.UUID, str] = {}
    if user is not None and user.id is not None:
        rows = await db.execute(
            select(TeamMember.team_id, TeamMember.role).where(
                TeamMember.user_id == user.id, TeamMember.team_id.in_(managed)
            )
        )
        current = dict(rows.all())
    out = []
    for tid in managed:
        if tid not in names:
            continue  # équipe supprimée depuis : la règle ne fait plus rien
        want, have = wanted.get(tid), current.get(tid)
        if want and want != have:
            out.append(TeamChange(tid, names[tid], want, have))
        elif not want and have and p.remove_from_teams:
            out.append(TeamChange(tid, names[tid], None, have))
    return out


async def decide(db: AsyncSession, p: Provider, ident: Identity) -> Decision:
    if not allowed(p, ident.groups):
        return Decision(False, "group")
    link = (
        await db.execute(select(SsoIdentity).where(SsoIdentity.provider == p.id, SsoIdentity.subject == ident.subject))
    ).scalar_one_or_none()
    user: User | None = None
    action = "existing"
    if link is not None:
        user = await db.get(User, link.user_id)
    if user is None:
        email = ident.email if ident.email and ident.email_verified else None
        if email is None:
            return Decision(False, "no_email")
        user = (await db.execute(select(User).where(func.lower(User.email) == email))).scalar_one_or_none()
        if user is None:
            if not p.auto_create:
                return Decision(False, "unknown")
            action = "create"
        elif user.deleted_at is not None or (user.has_login and user.auth_source in ("local", "radius")):
            return Decision(False, "local_conflict", user=user)
        elif user.auth_source != "sso" and not p.auto_create:
            # Intervenant sans connexion : lui ouvrir un accès revient à créer un compte
            return Decision(False, "unknown")
        elif not user.is_active:
            return Decision(False, "inactive", user=user)
        elif await _linked(db, user.id):
            # Compte déjà relié à un fournisseur : un second fournisseur qui annonce la même
            # adresse ne le récupère pas (sinon un annuaire moins sûr prendrait le compte, admin compris).
            return Decision(False, "linked_elsewhere", user=user)
        else:
            action = "link"
    if user is not None and (not user.is_active or user.deleted_at is not None):
        # Compte désactivé par un administrateur : aucune connexion SSO ne le réactive.
        return Decision(False, "inactive", user=user)
    admin = admin_from_groups(p, ident.groups)
    if action == "create" and admin is None:
        admin = p.default_admin
    return Decision(True, user=user, action=action, admin=admin, teams=await _team_changes(db, p, ident, user))


async def _linked(db: AsyncSession, user_id) -> bool:
    q = select(SsoIdentity.user_id).where(SsoIdentity.user_id == user_id).limit(1)
    return (await db.execute(q)).first() is not None


async def apply(db: AsyncSession, p: Provider, ident: Identity, d: Decision, ip: str | None) -> User:
    now = datetime.now(UTC)
    user = d.user
    if d.action == "create":
        user = User(
            email=ident.email,
            display_name=(ident.name or (ident.email or "").split("@")[0] or ident.subject)[:120],
            auth_source="sso",
            password_hash=None,
            is_admin=bool(d.admin),
            must_enroll_mfa=p.require_app_totp,
        )
        db.add(user)
        await db.flush()
        await audit.record(
            db,
            user_id=user.id,
            ip=ip,
            action="user_create",
            object_type="user",
            object_id=user.id,
            after={"email": user.email, "source": f"sso:{p.id}", "is_admin": user.is_admin},
        )
    if user is None:
        raise ValueError("décision sans compte")
    if d.action == "link":
        # Intervenant ou compte SSO créé à l'avance par l'administrateur : il devient un compte SSO
        gains_login = not user.has_login
        user.auth_source, user.has_login, user.password_hash = "sso", True, None
        if gains_login:
            # L'intervenant devient un compte : les équipes où un manager l'avait placé
            # deviennent des invitations qu'il accepte lui-même (voir app/teams.py).
            await teams_mod.memberships_to_invitations(db, user.id)
        await audit.record(
            db,
            user_id=user.id,
            ip=ip,
            action="sso_link",
            object_type="user",
            object_id=user.id,
            after={"provider": p.id, "subject": ident.subject},
        )
    if d.action in ("create", "link"):
        db.add(SsoIdentity(user_id=user.id, provider=p.id, subject=ident.subject, created_at=now))
    link = (
        await db.execute(select(SsoIdentity).where(SsoIdentity.provider == p.id, SsoIdentity.subject == ident.subject))
    ).scalar_one_or_none()
    if link is not None:
        link.last_login_at = now
    if ident.name and ident.name != user.display_name:
        user.display_name = ident.name[:120]
    if p.require_app_totp and not user.mfa_secret:
        user.must_enroll_mfa = True
    if d.admin is not None and d.admin != user.is_admin and d.action != "create":
        await audit.record(
            db,
            user_id=user.id,
            ip=ip,
            action="sso_role",
            object_type="user",
            object_id=user.id,
            before={"is_admin": user.is_admin},
            after={"is_admin": d.admin, "groups": ident.groups[:10], "provider": p.id},
        )
        user.is_admin = d.admin
    for change in d.teams:
        await _apply_team(db, user, change)
    if d.teams:
        await audit.record(
            db,
            user_id=user.id,
            ip=ip,
            action="sso_teams",
            object_type="user",
            object_id=user.id,
            after={"provider": p.id, "teams": [{"team": c.name, "role": c.role} for c in d.teams]},
        )
    return user


async def _apply_team(db: AsyncSession, user: User, change: TeamChange) -> None:
    row = await db.get(TeamMember, (change.team_id, user.id))
    if change.role is None:
        if row is None:
            return
        if row.role == TeamRole.manager:
            managers = (
                await db.execute(
                    select(func.count())
                    .select_from(TeamMember)
                    .where(TeamMember.team_id == change.team_id, TeamMember.role == TeamRole.manager)
                )
            ).scalar_one()
            if managers <= 1:
                return  # une équipe garde toujours au moins un manager
        await db.delete(row)
        return
    if row is None:
        db.add(TeamMember(team_id=change.team_id, user_id=user.id, role=change.role, added_at=datetime.now(UTC)))
    else:
        row.role = change.role
