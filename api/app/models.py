"""Modèle de données. Voir la page Architecture du wiki, section 4."""

import enum
import uuid
from datetime import UTC, date, datetime

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Integer,
    LargeBinary,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.dialects.postgresql import CIDR, INET, JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base

Inet = String(45).with_variant(INET(), "postgresql")
Cidr = String(49).with_variant(CIDR(), "postgresql")
Json = JSON().with_variant(JSONB(), "postgresql")
# Montants (module Coûts) : deux décimales en base, rendus en float côté Python.
Money = Numeric(14, 2, asdecimal=False)


def now() -> datetime:
    return datetime.now(UTC)


def E(enum_cls: type[enum.Enum]) -> Enum:
    return Enum(enum_cls, native_enum=False, length=32, validate_strings=True)


class ProjectRole(enum.StrEnum):
    chef_projet = "chef_projet"
    technicien = "technicien"
    lecteur = "lecteur"


class NodeKind(enum.StrEnum):
    phase = "phase"
    jalon = "jalon"
    tache = "tache"


class NodeStatus(enum.StrEnum):
    a_faire = "a_faire"
    en_cours = "en_cours"
    termine = "termine"
    bloque = "bloque"


class AssetKind(enum.StrEnum):
    switch = "switch"
    routeur = "routeur"
    firewall = "firewall"
    borne_wifi = "borne_wifi"
    serveur = "serveur"
    poste = "poste"
    imprimante = "imprimante"
    autre = "autre"


class IpStatus(enum.StrEnum):
    a_faire = "a_faire"
    bascule = "bascule"
    valide = "valide"
    rollback = "rollback"


class MonitoringState(enum.StrEnum):
    non_configure = "non_configure"
    en_attente = "en_attente"
    ok = "ok"
    alerte = "alerte"


class DeliverableKind(enum.StrEnum):
    plan_reseau = "plan_reseau"
    plan_adressage = "plan_adressage"
    matrice_flux = "matrice_flux"
    dat = "dat"
    procedure = "procedure"
    backup_config = "backup_config"
    pv_recette = "pv_recette"
    autre = "autre"


class DeliverableStatus(enum.StrEnum):
    brouillon = "brouillon"
    relecture = "relecture"
    valide = "valide"
    livre = "livre"


class Severity(enum.StrEnum):
    mineur = "mineur"
    majeur = "majeur"
    critique = "critique"


class Timestamped:
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)


# --- Accès -------------------------------------------------------------------


class User(Timestamped, Base):
    __tablename__ = "user_account"
    # Vide pour un intervenant créé à la volée sans adresse
    email: Mapped[str | None] = mapped_column(String(254), unique=True, index=True)
    display_name: Mapped[str] = mapped_column(String(120))
    # False : intervenant affectable aux tâches, sans accès à l'application
    has_login: Mapped[bool] = mapped_column(Boolean, default=True, server_default="1")
    # Compte supprimé : anonymisé et masqué, la ligne reste pour le journal d'audit
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    auth_source: Mapped[str] = mapped_column(String(16), default="local")
    password_hash: Mapped[str | None] = mapped_column(String(255))
    mfa_secret: Mapped[str | None] = mapped_column(String(255))
    # Secret proposé pendant l'activation du TOTP, confirmé par un premier code
    mfa_pending: Mapped[str | None] = mapped_column(String(255))
    # Dernier pas de temps TOTP accepté : un code déjà utilisé est refusé (rejeu)
    mfa_last_step: Mapped[int | None] = mapped_column(Integer)
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False)
    must_change_password: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    password_changed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # True : la double authentification doit être configurée avant d'accéder à l'application
    # (premier administrateur créé par l'installation). Remis à False dès qu'elle est active.
    must_enroll_mfa: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    failed_logins: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Mode d'affichage choisi par l'utilisateur (light, dark, system) ; vide = celui de l'installation
    theme_mode: Mapped[str | None] = mapped_column(String(8))
    # Langue de l'interface choisie par l'utilisateur (fr, en) ; vide = celle du navigateur
    lang: Mapped[str | None] = mapped_column(String(5))
    # Déplacement sur la carte (bloc, tuile) ; vide = réglage par défaut de l'installation
    drag_mode: Mapped[str | None] = mapped_column(String(8))
    # Module Coûts : taux horaire de la personne (devise de l'installation) ; vide = taux par défaut
    cost_rate: Mapped[float | None] = mapped_column(Money)
    # Caractères appris par « Apprendre mon écriture » (dessin sur la carte) : [{"ch", "strokes"}]
    ink_samples: Mapped[list | None] = mapped_column(Json)
    # Service de reconnaissance personnel (clé chiffrée), voir ink_engine.py.
    ink_engine: Mapped[dict | None] = mapped_column(Json)

    @property
    def mfa_enabled(self) -> bool:
        return bool(self.mfa_secret)

    @property
    def mfa_required(self) -> bool:
        """La double authentification reste à configurer avant de pouvoir travailler."""
        return bool(self.must_enroll_mfa) and not self.mfa_secret


class UserSession(Base):
    """Session côté serveur. Seule l'empreinte SHA-256 du jeton est stockée."""

    __tablename__ = "user_session"
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("user_account.id", ondelete="CASCADE"), index=True)
    csrf_token: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ip: Mapped[str | None] = mapped_column(String(45))
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Navigateur annoncé à la connexion, pour que la personne reconnaisse ses appareils
    user_agent: Mapped[str | None] = mapped_column(String(300))
    # Moment et moyen de la dernière vraie authentification de CETTE session (mot de passe,
    # SSO, clé d'accès) : la ressaisie d'un compte SSO s'appuie dessus, pas sur le compte.
    auth_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    auth_method: Mapped[str | None] = mapped_column(String(16))
    # Jeton renouvelé : l'ancien reste accepté quelques secondes (requêtes déjà parties)
    replaced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    user: Mapped[User] = relationship(lazy="joined")


class LoginAttempt(Base):
    """Tentatives de connexion, pour bloquer la force brute par identifiant et par adresse IP.

    L'identifiant est gardé tel que saisi (en minuscules), qu'un compte existe ou non : un
    attaquant ne peut pas savoir si une adresse existe en observant le verrouillage.
    Ce n'est pas le journal d'audit : les lignes de plus de 30 jours sont effacées.
    """

    __tablename__ = "login_attempt"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, index=True)
    ip: Mapped[str | None] = mapped_column(String(45), index=True)
    email: Mapped[str] = mapped_column(String(254), index=True)
    # ok, failed, blocked (refusée sans vérifier le mot de passe), reset (déblocage)
    result: Mapped[str] = mapped_column(String(16))
    # Navigateur annoncé et voie de connexion (local, radius, sso, portail, ressaisie), pour l'onglet Journaux
    user_agent: Mapped[str | None] = mapped_column(String(300))
    source: Mapped[str | None] = mapped_column(String(16))


class AccountLock(Base):
    """Verrouillage qui ne se lève pas tout seul : seul un administrateur (ou le brise-glace) l'enlève.

    Posé quand un identifiant enchaîne assez de séries d'échecs (réglage « verrouillage
    permanent » de l'écran Sécurité). Comme pour login_attempt, l'identifiant peut ne
    correspondre à aucun compte : la réponse reste la même pour un compte inexistant.
    """

    __tablename__ = "account_lock"
    email: Mapped[str] = mapped_column(String(254), primary_key=True)
    locked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    ip: Mapped[str | None] = mapped_column(String(45))
    failures: Mapped[int] = mapped_column(Integer, default=0)


class ServerLog(Base):
    """Erreurs et avertissements de l'API, gardés en base pour l'onglet Journaux.

    Alimentée par un gestionnaire de journalisation (app/logs.py) : les lignes sont mises en
    file puis écrites par paquets, jamais pendant la requête qui a échoué.
    """

    __tablename__ = "server_log"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, index=True)
    level: Mapped[str] = mapped_column(String(10))
    logger: Mapped[str] = mapped_column(String(80))
    message: Mapped[str] = mapped_column(Text)
    method: Mapped[str | None] = mapped_column(String(8))
    path: Mapped[str | None] = mapped_column(String(300))
    ip: Mapped[str | None] = mapped_column(String(45))
    trace: Mapped[str | None] = mapped_column(Text)


class LogCursor(Base):
    """Dernière ligne envoyée au syslog / SIEM, par source. Avancée par un UPDATE conditionnel :
    quand plusieurs processus tournent, un seul envoie chaque ligne."""

    __tablename__ = "log_cursor"
    source: Mapped[str] = mapped_column(String(16), primary_key=True)
    last_id: Mapped[int] = mapped_column(Integer, default=0)


class TeamRole(enum.StrEnum):
    # Responsable de l'équipe : gère ses membres, voit leur travail, pilote ses interventions.
    manager = "manager"
    membre = "membre"


class Team(Timestamped, Base):
    """Équipe autonome : ses membres (comptes et intervenants sans connexion), ses interventions
    et les tâches qu'on lui confie. Voir app/teams.py pour les droits qu'elle donne."""

    __tablename__ = "team"
    name: Mapped[str] = mapped_column(String(120), unique=True)
    description: Mapped[str | None] = mapped_column(Text)
    # Couleur de la pastille (#rrggbb) ; vide = couleur calculée à partir du nom.
    color: Mapped[str | None] = mapped_column(String(16))
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("user_account.id", ondelete="SET NULL"))


class TeamMember(Base):
    __tablename__ = "team_member"
    team_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("team.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("user_account.id", ondelete="CASCADE"), primary_key=True)
    role: Mapped[str] = mapped_column(String(16), default=TeamRole.membre, server_default="membre")
    added_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=now)


class TeamInvitation(Base):
    """Invitation dans une équipe, en attente de la personne invitée.

    Un manager qui n'est pas administrateur n'ajoute pas directement un compte qui se connecte :
    être manager d'une équipe donne des droits sur ses membres (temps, absences, fiche complète),
    la personne doit donc accepter. Les intervenants sans connexion, eux, sont ajoutés tout de suite.
    """

    __tablename__ = "team_invitation"
    team_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("team.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("user_account.id", ondelete="CASCADE"), primary_key=True)
    role: Mapped[str] = mapped_column(String(16), default=TeamRole.membre)
    invited_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("user_account.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Passkey(Base):
    """Clé d'accès (WebAuthn) d'un compte : seule la clé publique est gardée."""

    __tablename__ = "passkey"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("user_account.id", ondelete="CASCADE"), index=True)
    # Identifiant de la clé, en base64url (au plus 1023 octets bruts selon WebAuthn)
    credential_id: Mapped[str] = mapped_column(String(1400), unique=True)
    public_key: Mapped[bytes] = mapped_column(LargeBinary)
    sign_count: Mapped[int] = mapped_column(Integer, default=0)
    transports: Mapped[list] = mapped_column(JSON, default=list)
    name: Mapped[str] = mapped_column(String(80))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Client(Timestamped, Base):
    __tablename__ = "client"
    name: Mapped[str] = mapped_column(String(160))
    notes: Mapped[str | None] = mapped_column(Text)


class Site(Timestamped, Base):
    __tablename__ = "site"
    client_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("client.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(160))
    address: Mapped[str | None] = mapped_column(Text)
    access_notes: Mapped[str | None] = mapped_column(Text)


# --- Intervention et plan ----------------------------------------------------------


class Project(Timestamped, Base):
    __tablename__ = "project"
    code: Mapped[str] = mapped_column(String(32), unique=True)
    title: Mapped[str] = mapped_column(String(200))
    client_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("client.id"))
    site_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("site.id"))
    kind: Mapped[str] = mapped_column(String(32), default="mixte")
    status: Mapped[NodeStatus] = mapped_column(E(NodeStatus), default=NodeStatus.a_faire)
    window_start: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    window_end: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    rollback_deadline: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Intervention mise à la corbeille : masquée partout, restaurable jusqu'à la purge.
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deleted_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("user_account.id", ondelete="SET NULL"))
    # Réglages partagés de la vue Tableau : limite de tâches par colonne de statut ({"wip": {"en_cours": 4}}).
    board: Mapped[dict | None] = mapped_column(JSON)
    # Couleur de repérage de l'intervention (#rrggbb), dans les listes et en tête de carte.
    color: Mapped[str | None] = mapped_column(String(7))
    # Module Coûts : budget alloué à l'intervention ou au projet (devise de l'installation)
    budget: Mapped[float | None] = mapped_column(Money)


class ProjectEntry(Timestamped, Base):
    """Registres de pilotage d'une intervention : risques, parties prenantes, SWOT,
    changements (circuit ITIL) et applications avec leurs dépendances.

    Une seule table pour les cinq registres ; le sens des champs génériques dépend du type :
    - risque : score_a = probabilité, score_b = impact (1 à 5), state = ouvert/surveille/traite/clos,
      owner = responsable, notes = parade ;
    - partie_prenante : score_a = pouvoir, score_b = intérêt, category = attitude, owner = rôle ;
    - swot : category = quadrant ;
    - changement : category = standard/normal/urgent, state = étape du circuit, owner = demandeur,
      due_at = date prévue, score_a = niveau de risque ;
    - application : category = nature, score_a = criticité, owner = propriétaire, links = applications
      dont elle dépend.
    """

    __tablename__ = "project_entry"
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("project.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(24))
    position: Mapped[int] = mapped_column(Integer, default=0)
    title: Mapped[str] = mapped_column(String(200))
    notes: Mapped[str | None] = mapped_column(Text)
    owner: Mapped[str | None] = mapped_column(String(120))
    category: Mapped[str | None] = mapped_column(String(24))
    state: Mapped[str | None] = mapped_column(String(24))
    score_a: Mapped[int | None] = mapped_column(Integer)
    score_b: Mapped[int | None] = mapped_column(Integer)
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    links: Mapped[list | None] = mapped_column(JSON)


class ProjectTeam(Base):
    """Équipe rattachée à une intervention. Une intervention peut avoir plusieurs équipes :
    celle qui la porte (owner) et celles qui y collaborent.

    Les membres de l'équipe reçoivent le rôle « role » sur l'intervention. Les managers d'une
    équipe propriétaire la pilotent (chef de projet) ; ceux d'une équipe associée ont le même
    rôle que leurs membres. Un rôle donné directement dans « Membres » reste valable s'il est
    plus élevé.
    """

    __tablename__ = "project_team"
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("project.id", ondelete="CASCADE"), primary_key=True)
    team_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("team.id", ondelete="CASCADE"), primary_key=True)
    owner: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    role: Mapped[ProjectRole] = mapped_column(E(ProjectRole), default=ProjectRole.technicien)


class ProjectMember(Base):
    __tablename__ = "project_member"
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("project.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("user_account.id", ondelete="CASCADE"), primary_key=True)
    role: Mapped[ProjectRole] = mapped_column(E(ProjectRole))


class PlanNode(Timestamped, Base):
    __tablename__ = "plan_node"
    __table_args__ = (CheckConstraint("weight BETWEEN 0 AND 10", name="plan_node_weight_range"),)
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("project.id", ondelete="CASCADE"), index=True)
    parent_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("plan_node.id", ondelete="CASCADE"))
    position: Mapped[int] = mapped_column(Integer, default=0)
    # Position choisie à la main sur la carte ; vide = placée automatiquement près de son parent.
    x: Mapped[float | None] = mapped_column(Float)
    y: Mapped[float | None] = mapped_column(Float)
    kind: Mapped[NodeKind] = mapped_column(E(NodeKind))
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(Text)
    status: Mapped[NodeStatus] = mapped_column(E(NodeStatus), default=NodeStatus.a_faire)
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    is_key_point: Mapped[bool] = mapped_column(Boolean, default=False)
    # Poids de la tâche dans l'avancement de son parent (0 = ne compte pas, 1 par défaut).
    weight: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    # Planning : début au plus tôt (facultatif) et durée prévue en minutes (vide = valeur par défaut).
    start_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    duration_min: Mapped[int | None] = mapped_column(Integer)
    # Retour arrière : ce qu'on fait pour revenir à l'état d'avant, et combien de temps ça prend.
    rollback_plan: Mapped[str | None] = mapped_column(Text)
    rollback_min: Mapped[int | None] = mapped_column(Integer)
    # Une fois cette tâche commencée, on ne peut plus revenir en arrière.
    is_no_return: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0", nullable=False)
    # Priorité MoSCoW (must, should, could, wont) ; vide = pas encore classée.
    moscow: Mapped[str | None] = mapped_column(String(8))
    # En-têtes du tableau collé dans la check-list (« Server Name », « IP »…) ; vide = simple liste.
    checklist_columns: Mapped[list[str] | None] = mapped_column(Json)
    # Couleur de repérage choisie par l'équipe (#rrggbb) ; vide = pas de couleur, la tâche prend
    # alors à l'écran celle de son parent le plus proche qui en a une.
    color: Mapped[str | None] = mapped_column(String(7))
    # Module Coûts : dépenses hors main-d'œuvre (matériel, licences, sous-traitance), prévues et réelles.
    # La main-d'œuvre se calcule avec les taux ; le temps passé vient de time_entry (feuille de temps).
    cost_planned: Mapped[float | None] = mapped_column(Money)
    cost_actual: Mapped[float | None] = mapped_column(Money)
    checklist: Mapped[list["ChecklistItem"]] = relationship(
        cascade="all, delete-orphan", order_by="ChecklistItem.position", lazy="selectin"
    )
    assignment: Mapped["Assignment | None"] = relationship(cascade="all, delete-orphan", lazy="selectin")
    assignees: Mapped[list["NodeAssignee"]] = relationship(
        cascade="all, delete-orphan", lazy="selectin", order_by="NodeAssignee.is_lead.desc()"
    )
    # Équipes à qui la tâche est confiée (partage entre équipes)
    teams: Mapped[list["NodeTeam"]] = relationship(cascade="all, delete-orphan", lazy="selectin")
    # Recette de la tâche ou de la phase (voir app/acceptance.py). Lecture seule ici : elle se
    # modifie par ses propres routes.
    acceptance: Mapped["Acceptance | None"] = relationship(viewonly=True, lazy="selectin", uselist=False)


class Assignment(Base):
    __tablename__ = "assignment"
    __table_args__ = (CheckConstraint("(team_id IS NULL) <> (user_id IS NULL)", name="assignment_team_xor_user"),)
    node_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("plan_node.id", ondelete="CASCADE"), primary_key=True)
    team_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("team.id"))
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("user_account.id"))


class NodeAssignee(Base):
    """Personnes affectées à une tâche (plusieurs possibles), dont un responsable facultatif."""

    __tablename__ = "node_assignee"
    node_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("plan_node.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("user_account.id", ondelete="CASCADE"), primary_key=True)
    is_lead: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class NodeTeam(Base):
    """Équipe à qui une tâche est confiée, en plus des intervenants nommés. Une tâche peut être
    partagée entre plusieurs équipes."""

    __tablename__ = "node_team"
    node_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("plan_node.id", ondelete="CASCADE"), primary_key=True)
    team_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("team.id", ondelete="CASCADE"), primary_key=True, index=True)


class ChecklistItem(Timestamped, Base):
    __tablename__ = "checklist_item"
    node_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("plan_node.id", ondelete="CASCADE"), index=True)
    position: Mapped[int] = mapped_column(Integer, default=0)
    label: Mapped[str] = mapped_column(String(300))
    is_done: Mapped[bool] = mapped_column(Boolean, default=False)
    is_blocking: Mapped[bool] = mapped_column(Boolean, default=False)
    done_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("user_account.id"))
    done_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Vérification automatique facultative (voir checks.py) : coche l'élément quand elle passe.
    check_kind: Mapped[str | None] = mapped_column(String(8))  # ping, tcp, http, dns
    check_target: Mapped[str | None] = mapped_column(String(300))
    check_port: Mapped[int | None] = mapped_column(Integer)
    check_expect: Mapped[str | None] = mapped_column(String(120))
    # Dernier résultat
    check_ok: Mapped[bool | None] = mapped_column(Boolean)
    check_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    check_detail: Mapped[str | None] = mapped_column(String(300))
    # Cellules de la ligne collée, dans l'ordre de checklist_columns de la tâche.
    cells: Mapped[list[str] | None] = mapped_column(Json)

    @property
    def check(self) -> dict | None:
        if not self.check_kind:
            return None
        return {
            "kind": self.check_kind,
            "target": self.check_target,
            "port": self.check_port,
            "expect": self.check_expect,
            "ok": self.check_ok,
            "at": self.check_at,
            "detail": self.check_detail,
        }


class NodeDependency(Base):
    __tablename__ = "node_dependency"
    node_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("plan_node.id", ondelete="CASCADE"), primary_key=True)
    depends_on_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("plan_node.id", ondelete="CASCADE"), primary_key=True)


class NodeTrash(Base):
    """Tâche supprimée de la carte, avec tout son sous-arbre, gardée pour pouvoir la restaurer.

    payload contient les lignes telles qu'elles étaient (tâches, check-lists, personnes,
    dépendances, incidents liés), avec leurs identifiants d'origine : une restauration remet
    exactement la même tâche, et l'historique annuler/rétablir de la carte reste valable.
    """

    __tablename__ = "node_trash"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("project.id", ondelete="CASCADE"), index=True)
    root_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    title: Mapped[str] = mapped_column(String(200))
    count: Mapped[int] = mapped_column(Integer, default=1)
    payload: Mapped[dict] = mapped_column(Json)
    deleted_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("user_account.id", ondelete="SET NULL"))
    deleted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, index=True)


class Template(Timestamped, Base):
    """Modèle d'intervention de la bibliothèque (voir app/library.py)."""

    __tablename__ = "template"
    name: Mapped[str] = mapped_column(String(160), unique=True)
    description: Mapped[str | None] = mapped_column(Text)
    # Contenu du modèle, au format d'export d'intervention remis à zéro
    tree: Mapped[dict] = mapped_column(Json, default=dict)
    kind: Mapped[str | None] = mapped_column(String(32))
    # Code de l'intervention d'où vient le modèle, pour mémoire
    source_code: Mapped[str | None] = mapped_column(String(32))
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("user_account.id", ondelete="SET NULL"))


# --- Équipements et adressage ----------------------------------------------------


class Asset(Timestamped, Base):
    __tablename__ = "asset"
    __table_args__ = (UniqueConstraint("project_id", "hostname"),)
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("project.id", ondelete="CASCADE"), index=True)
    hostname: Mapped[str] = mapped_column(String(120))
    kind: Mapped[AssetKind] = mapped_column(E(AssetKind))
    vendor: Mapped[str | None] = mapped_column(String(80))
    model: Mapped[str | None] = mapped_column(String(80))
    serial: Mapped[str | None] = mapped_column(String(80))
    location: Mapped[str | None] = mapped_column(String(160))
    netbox_id: Mapped[int | None] = mapped_column(Integer)


class SubnetPlan(Timestamped, Base):
    __tablename__ = "subnet_plan"
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("project.id", ondelete="CASCADE"), index=True)
    label: Mapped[str] = mapped_column(String(120))
    old_cidr: Mapped[str | None] = mapped_column(Cidr, nullable=True)
    new_cidr: Mapped[str] = mapped_column(Cidr)
    old_vlan: Mapped[int | None] = mapped_column(Integer)
    new_vlan: Mapped[int | None] = mapped_column(Integer)
    new_gateway: Mapped[str | None] = mapped_column(Inet)


class IpMapping(Timestamped, Base):
    __tablename__ = "ip_mapping"
    __table_args__ = (UniqueConstraint("project_id", "new_ip", name="ip_mapping_new_ip_unique"),)
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("project.id", ondelete="CASCADE"), index=True)
    asset_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("asset.id", ondelete="CASCADE"))
    subnet_plan_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("subnet_plan.id"))
    old_ip: Mapped[str | None] = mapped_column(Inet, nullable=True)
    new_ip: Mapped[str] = mapped_column(Inet)
    status: Mapped[IpStatus] = mapped_column(E(IpStatus), default=IpStatus.a_faire)
    switched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    switched_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("user_account.id"))


# --- Supervision ----------------------------------------------------------------


class MonitoringSource(Timestamped, Base):
    __tablename__ = "monitoring_source"
    name: Mapped[str] = mapped_column(String(120))
    kind: Mapped[str] = mapped_column(String(16))  # zabbix, centreon, librenms, prtg
    base_url: Mapped[str] = mapped_column(String(300))
    credential_ref: Mapped[str] = mapped_column(String(160))  # nom du secret dans le coffre, jamais la valeur


class MonitoringCheck(Timestamped, Base):
    __tablename__ = "monitoring_check"
    asset_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("asset.id", ondelete="CASCADE"), index=True)
    source_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("monitoring_source.id"))
    check_type: Mapped[str] = mapped_column(String(32))
    external_id: Mapped[str | None] = mapped_column(String(120))
    state: Mapped[MonitoringState] = mapped_column(E(MonitoringState), default=MonitoringState.non_configure)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    validated_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("user_account.id"))
    validated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


# --- Livrables, incidents, rapport, audit ----------------------------------------


class Deliverable(Timestamped, Base):
    __tablename__ = "deliverable"
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("project.id", ondelete="CASCADE"), index=True)
    kind: Mapped[DeliverableKind] = mapped_column(E(DeliverableKind))
    title: Mapped[str] = mapped_column(String(200))
    owner_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("user_account.id"))
    status: Mapped[DeliverableStatus] = mapped_column(E(DeliverableStatus), default=DeliverableStatus.brouillon)


class DeliverableVersion(Timestamped, Base):
    __tablename__ = "deliverable_version"
    __table_args__ = (UniqueConstraint("deliverable_id", "number"),)
    deliverable_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("deliverable.id", ondelete="CASCADE"))
    number: Mapped[int] = mapped_column(Integer)
    object_key: Mapped[str] = mapped_column(String(300))
    sha256: Mapped[str] = mapped_column(String(64))
    size: Mapped[int] = mapped_column(Integer)
    mime: Mapped[str] = mapped_column(String(120))
    scan_status: Mapped[str] = mapped_column(String(16), default="pending")
    uploaded_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("user_account.id"))


class Incident(Timestamped, Base):
    __tablename__ = "incident"
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("project.id", ondelete="CASCADE"), index=True)
    node_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("plan_node.id", ondelete="SET NULL"))
    severity: Mapped[Severity] = mapped_column(E(Severity))
    description: Mapped[str] = mapped_column(Text)
    resolution: Mapped[str | None] = mapped_column(Text)
    opened_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Report(Timestamped, Base):
    __tablename__ = "report"
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("project.id", ondelete="CASCADE"), unique=True)
    summary: Mapped[str | None] = mapped_column(Text)
    deviations: Mapped[str | None] = mapped_column(Text)
    recommendations: Mapped[str | None] = mapped_column(Text)
    generated_pdf_key: Mapped[str | None] = mapped_column(String(300))
    signed_by_client: Mapped[str | None] = mapped_column(String(160))
    signed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    locked: Mapped[bool] = mapped_column(Boolean, default=False)


class AcceptanceState(enum.StrEnum):
    a_recetter = "a_recetter"
    valide = "valide"
    # Validé avec réserves : accepté, mais des points restent à corriger. Quand la dernière
    # réserve est levée, la recette passe d'elle-même à « valide ».
    reserves = "reserves"
    refuse = "refuse"


class Acceptance(Timestamped, Base):
    """Recette d'une tâche, d'une phase ou de toute l'intervention (node_id vide).

    Une seule recette par élément : une nouvelle demande après un refus ou une réouverture
    repart sur la même ligne avec un numéro de passage (round) incrémenté. Chaque étape est
    gardée dans history pour le procès-verbal, en plus du journal d'audit.
    """

    __tablename__ = "acceptance"
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("project.id", ondelete="CASCADE"), index=True)
    node_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("plan_node.id", ondelete="CASCADE"), unique=True, nullable=True
    )
    state: Mapped[AcceptanceState] = mapped_column(E(AcceptanceState), default=AcceptanceState.a_recetter)
    round: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    requested_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("user_account.id", ondelete="SET NULL"))
    requested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    request_note: Mapped[str | None] = mapped_column(Text)
    # Valideurs désignés (identifiants de comptes). Vide : les chefs de projet de l'intervention.
    validators: Mapped[list[str]] = mapped_column(JSON, default=list)
    decided_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("user_account.id", ondelete="SET NULL"))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decision_comment: Mapped[str | None] = mapped_column(Text)
    # Signée depuis le portail client : l'accès invité et le nom saisi à la signature
    decided_by_portal: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("portal_access.id", ondelete="SET NULL"))
    signed_name: Mapped[str | None] = mapped_column(String(160))
    # [{"at", "by", "action", "state", "round", "comment"}], du plus ancien au plus récent
    history: Mapped[list[dict]] = mapped_column(JSON, default=list)
    reserves: Mapped[list["AcceptanceReserve"]] = relationship(
        cascade="all, delete-orphan", order_by="AcceptanceReserve.position", lazy="selectin"
    )

    @property
    def reserves_open(self) -> int:
        return sum(1 for r in self.reserves if r.lifted_at is None)

    @property
    def reserves_total(self) -> int:
        return len(self.reserves)


class AcceptanceReserve(Base):
    """Réserve émise à la recette : un point à corriger, levé ensuite par un valideur."""

    __tablename__ = "acceptance_reserve"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    acceptance_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("acceptance.id", ondelete="CASCADE"), index=True)
    position: Mapped[int] = mapped_column(Integer, default=0)
    label: Mapped[str] = mapped_column(String(300))
    # mineure (n'empêche pas l'exploitation), majeure (à lever vite)
    severity: Mapped[str] = mapped_column(String(16), default="mineure", server_default="mineure")
    # Date à laquelle la réserve doit être levée (facultative)
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("user_account.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    lifted_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("user_account.id", ondelete="SET NULL"))
    lifted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    lift_comment: Mapped[str | None] = mapped_column(Text)


class ChangeRequest(Timestamped, Base):
    """Demande de changement (RFC) d'une intervention, avec son circuit d'approbation.

    Le cycle et les règles (qui approuve, fenêtres de maintenance, périodes de gel) sont décrits
    dans app/changes.py. Une intervention peut porter plusieurs demandes : une par lot de
    bascule, par exemple. Chaque étape est gardée dans history, en plus du journal d'audit.
    """

    __tablename__ = "change_request"
    __table_args__ = (UniqueConstraint("project_id", "number"),)
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("project.id", ondelete="CASCADE"), index=True)
    # Numéro dans l'intervention (RFC-001, RFC-002…)
    number: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(String(200))
    # standard (pré-approuvé), normal, urgent
    category: Mapped[str] = mapped_column(String(16), default="normal")
    # brouillon, soumis, approuve, refuse, en_cours, termine, annule
    state: Mapped[str] = mapped_column(String(16), default="brouillon")
    description: Mapped[str | None] = mapped_column(Text)
    reason: Mapped[str | None] = mapped_column(Text)
    impact: Mapped[str | None] = mapped_column(Text)
    services: Mapped[str | None] = mapped_column(Text)
    rollback: Mapped[str | None] = mapped_column(Text)
    tests: Mapped[str | None] = mapped_column(Text)
    communication: Mapped[str | None] = mapped_column(Text)
    # Analyse de risque : probabilité et impact de 1 à 5
    risk_probability: Mapped[int] = mapped_column(Integer, default=2, server_default="2")
    risk_impact: Mapped[int] = mapped_column(Integer, default=2, server_default="2")
    # Coupure de service prévue, en minutes (0 = sans coupure)
    downtime_min: Mapped[int | None] = mapped_column(Integer)
    planned_start: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    planned_end: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Date du passage en comité (CAB), facultative
    cab_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    requested_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("user_account.id", ondelete="SET NULL"))
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    round: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    # Approbateurs désignés (identifiants de comptes). Vide : CAB de la Personnalisation, sinon chefs de projet.
    approvers: Mapped[list[str]] = mapped_column(JSON, default=list)
    # Avis du passage en cours : [{"by", "decision": "approuve"|"refuse", "comment", "at"}]
    approvals: Mapped[list[dict]] = mapped_column(JSON, default=list)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # succes, partiel, echec, retour_arriere
    outcome: Mapped[str | None] = mapped_column(String(16))
    review: Mapped[str | None] = mapped_column(Text)
    history: Mapped[list[dict]] = mapped_column(JSON, default=list)


class ChangeWindow(Timestamped, Base):
    """Fenêtre de maintenance (créneau où l'on a le droit d'intervenir) ou période de gel
    (aucun changement, sauf urgence). Sans intervention : vaut pour toutes."""

    __tablename__ = "change_window"
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("project.id", ondelete="CASCADE"), index=True, nullable=True
    )
    # maintenance, gel
    kind: Mapped[str] = mapped_column(String(16))
    title: Mapped[str] = mapped_column(String(160))
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # Répétée chaque semaine au même créneau, jusqu'à « until » (vide = sans fin)
    weekly: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0", nullable=False)
    until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    notes: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("user_account.id", ondelete="SET NULL"))


class DocTemplate(Timestamped, Base):
    """Modèle de livrable (DAT, DEX, procédure de retour arrière, fiche de changement…).

    Le texte est écrit en Markdown simple avec des champs {{…}} remplis depuis l'intervention
    (voir app/deliverables). Les modèles d'origine (builtin) se modifient et se rétablissent.
    """

    __tablename__ = "doc_template"
    kind: Mapped[str] = mapped_column(String(24))
    name: Mapped[str] = mapped_column(String(120))
    lang: Mapped[str] = mapped_column(String(2), default="fr")
    description: Mapped[str | None] = mapped_column(String(300))
    body: Mapped[str] = mapped_column(Text)
    # Clé du modèle d'origine dont celui-ci est la version (« dat:fr »), vide pour un modèle ajouté
    builtin: Mapped[str | None] = mapped_column(String(24), unique=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("user_account.id", ondelete="SET NULL"))


class ProjectDoc(Timestamped, Base):
    """Livrable d'une intervention, créé depuis un modèle puis retouché pour elle."""

    __tablename__ = "project_doc"
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("project.id", ondelete="CASCADE"), index=True)
    template_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("doc_template.id", ondelete="SET NULL"))
    kind: Mapped[str] = mapped_column(String(24))
    title: Mapped[str] = mapped_column(String(200))
    lang: Mapped[str] = mapped_column(String(2), default="fr")
    body: Mapped[str] = mapped_column(Text)
    # brouillon, relecture, valide, livre
    status: Mapped[str] = mapped_column(String(16), default="brouillon")
    # Numéro affiché dans le cartouche (« 0.1 », « 1.0 »)
    doc_version: Mapped[str] = mapped_column(String(16), default="0.1")
    # Demande de changement concernée (fiche RFC), facultative
    change_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("change_request.id", ondelete="SET NULL"))
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("user_account.id", ondelete="SET NULL"))
    updated_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("user_account.id", ondelete="SET NULL"))


class ProjectDocRevision(Base):
    """Version figée d'un livrable, gardée à chaque livraison : on retélécharge exactement ce qui
    a été remis, même si la carte a bougé depuis."""

    __tablename__ = "project_doc_revision"
    __table_args__ = (UniqueConstraint("doc_id", "number"),)
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    doc_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("project_doc.id", ondelete="CASCADE"), index=True)
    number: Mapped[int] = mapped_column(Integer)
    doc_version: Mapped[str] = mapped_column(String(16))
    title: Mapped[str] = mapped_column(String(200))
    note: Mapped[str | None] = mapped_column(Text)
    # Document rendu : liste de blocs (voir app/deliverables/render.py)
    blocks: Mapped[list] = mapped_column(Json)
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("user_account.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class NodeLive(Base):
    """Suivi du jour J d'une tâche : début et fin réels, blocage signalé et sa raison.

    Gardé à part de plan_node : la carte reste la même, et ces horodatages ne servent qu'au
    suivi en direct, aux notifications et, plus tard, au rapport.
    """

    __tablename__ = "node_live"
    node_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("plan_node.id", ondelete="CASCADE"), primary_key=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    blocked_reason: Mapped[str | None] = mapped_column(Text)
    blocked_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("user_account.id", ondelete="SET NULL"))
    blocked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Notification(Base):
    """Notification affichée dans l'application (la cloche). Toujours créée, même sans canal externe."""

    __tablename__ = "notification"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("user_account.id", ondelete="CASCADE"), index=True)
    project_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("project.id", ondelete="CASCADE"))
    node_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    # assigned, dependency_done, blocked, test
    event: Mapped[str] = mapped_column(String(32))
    title: Mapped[str] = mapped_column(String(300))
    body: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, index=True)
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class NotifyPref(Base):
    """Réglages de notification d'une personne : canaux voulus et événements suivis."""

    __tablename__ = "notify_pref"
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("user_account.id", ondelete="CASCADE"), primary_key=True)
    email: Mapped[bool] = mapped_column(Boolean, default=True)
    teams_url: Mapped[str | None] = mapped_column(String(1000))
    webhook_url: Mapped[str | None] = mapped_column(String(1000))
    # {"assigned": true, "dependency_done": true, "blocked": true}
    events: Mapped[dict] = mapped_column(JSON, default=dict)


class ExportTemplate(Timestamped, Base):
    """Modèle PowerPoint d'une société (.potx ou .pptx), importé par l'administrateur.

    Les présentations exportées sont construites dessus : masques, dispositions, polices et
    couleurs du thème, logo. Le fichier est gardé tel qu'il a été envoyé, après contrôle.
    """

    __tablename__ = "export_template"
    name: Mapped[str] = mapped_column(String(80))
    filename: Mapped[str] = mapped_column(String(200))
    content: Mapped[bytes] = mapped_column(LargeBinary)
    size: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64))
    # Ce que l'import a lu : format, dispositions, couleurs et polices du thème (voir exports/templates.py)
    info: Mapped[dict] = mapped_column(Json, default=dict)
    thumbnail: Mapped[bytes | None] = mapped_column(LargeBinary)
    # Rang des dispositions retenues pour la couverture et les autres diapositives (vide : choix automatique)
    cover_layout: Mapped[int | None] = mapped_column(Integer)
    content_layout: Mapped[int | None] = mapped_column(Integer)
    # Poser tableaux et graphiques sur un panneau clair (modèle à fond sombre)
    panel: Mapped[bool] = mapped_column(Boolean, default=False)
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("user_account.id", ondelete="SET NULL"))


class SsoIdentity(Base):
    """Lien entre un compte et son identité chez un fournisseur SSO (OIDC ou SAML).

    La personne est reconnue par le couple (fournisseur, sujet) : le « sub » OIDC ou le NameID
    SAML, qui ne changent pas quand l'adresse e-mail change. Voir app/sso/.
    """

    __tablename__ = "sso_identity"
    __table_args__ = (UniqueConstraint("provider", "subject"),)
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("user_account.id", ondelete="CASCADE"), index=True)
    provider: Mapped[str] = mapped_column(String(40))
    subject: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SsoFlow(Base):
    """Connexion SSO en cours : ce que le navigateur doit rapporter du fournisseur.

    La clé est l'empreinte du jeton gardé dans un cookie du navigateur ; state (OIDC) et
    RelayState (SAML) valent ce même jeton. Une réponse qui n'a pas son flux, ou dont le flux a
    déjà servi, est refusée : pas de rejeu, pas de connexion imposée par un autre site.
    """

    __tablename__ = "sso_flow"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    provider: Mapped[str] = mapped_column(String(40))
    # login (vraie connexion) ou test (essai de l'administrateur, aucun compte touché)
    purpose: Mapped[str] = mapped_column(String(8), default="login")
    data: Mapped[dict] = mapped_column(JSON, default=dict)
    result: Mapped[dict | None] = mapped_column(JSON)
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("user_account.id", ondelete="CASCADE"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, index=True)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PortalAccess(Base):
    """Accès invité au portail client d'une intervention, en lecture seule.

    Le lien remis au client porte un jeton dont seule l'empreinte est gardée. Un mot de passe
    facultatif s'y ajoute (à transmettre par un autre canal). L'accès expire toujours.
    """

    __tablename__ = "portal_access"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("project.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    email: Mapped[str | None] = mapped_column(String(254))
    company: Mapped[str | None] = mapped_column(String(120))
    password_hash: Mapped[str | None] = mapped_column(String(255))
    # Peut trancher les recettes de l'intervention (signature du client)
    can_sign: Mapped[bool] = mapped_column(Boolean, default=False)
    show_phases: Mapped[bool] = mapped_column(Boolean, default=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("user_account.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    failed: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Augmenté à chaque changement de mot de passe, révocation ou déconnexion : les cookies
    # portail déjà remis portent l'ancien numéro et ne valent plus rien.
    session_version: Mapped[int] = mapped_column(Integer, default=0, server_default="0")


class PortalDocument(Base):
    """Document publié sur le portail client (DAT, plan réseau, procédure…), gardé en base."""

    __tablename__ = "portal_document"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("project.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    filename: Mapped[str] = mapped_column(String(200))
    mime: Mapped[str] = mapped_column(String(120))
    size: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64))
    content: Mapped[bytes] = mapped_column(LargeBinary)
    published: Mapped[bool] = mapped_column(Boolean, default=True)
    uploaded_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("user_account.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class AvailabilityKind(enum.StrEnum):
    # Absences : la personne ne travaille pas sur la période.
    conge = "conge"
    absence = "absence"
    formation = "formation"
    # Astreinte : la personne est joignable hors heures ouvrées ; elle reste disponible.
    astreinte = "astreinte"


ABSENT_KINDS = {AvailabilityKind.conge, AvailabilityKind.absence, AvailabilityKind.formation}


class Availability(Base):
    """Période de congé, d'absence, de formation ou d'astreinte d'une personne.

    Saisie par la personne elle-même, par un manager d'une de ses équipes, par un administrateur
    ou, pour un intervenant sans connexion, par un chef de projet d'une intervention où il travaille.
    Voir app/availability.py.
    """

    __tablename__ = "person_availability"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("user_account.id", ondelete="CASCADE"), index=True)
    kind: Mapped[AvailabilityKind] = mapped_column(E(AvailabilityKind))
    start_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    end_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    label: Mapped[str | None] = mapped_column(String(160))
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("user_account.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)


class WorkPattern(Base):
    """Rythme de travail d'une personne : heures par jour et jours travaillés (temps partiel).

    Absent : la personne suit les réglages de la vue Charge (7 h, du lundi au vendredi).
    """

    __tablename__ = "work_pattern"
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("user_account.id", ondelete="CASCADE"), primary_key=True)
    hours_per_day: Mapped[float | None] = mapped_column(Float)
    # Jours travaillés, 1 = lundi … 7 = dimanche
    work_days: Mapped[list[int] | None] = mapped_column(JSON)
    note: Mapped[str | None] = mapped_column(String(200))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)


class TimeEntry(Base):
    """Temps passé par une personne sur une tâche, un jour donné : une ligne par personne, tâche et jour.

    La tâche peut partir à la corbeille : node_id passe alors à vide, le temps reste compté sur
    l'intervention (node_title garde l'intitulé) et revient sur la tâche si on la restaure.
    """

    __tablename__ = "time_entry"
    __table_args__ = (
        UniqueConstraint("node_id", "user_id", "day", name="time_entry_node_user_day_key"),
        CheckConstraint("minutes > 0 AND minutes <= 1440", name="time_entry_minutes_range"),
    )
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("project.id", ondelete="CASCADE"), index=True)
    node_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("plan_node.id", ondelete="SET NULL"), index=True)
    node_title: Mapped[str] = mapped_column(String(200))
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("user_account.id", ondelete="CASCADE"), index=True)
    day: Mapped[date] = mapped_column(Date)
    minutes: Mapped[int] = mapped_column(Integer)
    note: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("user_account.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)


class Baseline(Base):
    """Planning de référence : la chronologie figée à un moment, pour mesurer les glissements.

    items garde, pour chaque ligne de la chronologie, son intitulé, son parent, son type, son
    début, sa fin et sa durée au moment où l'on a figé. Une seule référence est « principale » :
    c'est elle que la Chronologie compare par défaut.
    """

    __tablename__ = "baseline"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("project.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    note: Mapped[str | None] = mapped_column(Text)
    is_primary: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    start_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    end_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    window_start: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    window_end: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    items: Mapped[list[dict]] = mapped_column(Json, default=list)
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("user_account.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class AppSetting(Base):
    """Personnalisation de l'application (nom, couleurs, statuts, types d'intervention)."""

    __tablename__ = "app_setting"
    key: Mapped[str] = mapped_column(String(32), primary_key=True)
    value: Mapped[dict | list] = mapped_column(JSON)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC))


class AuditLog(Base):
    """Journal en ajout seul : le rôle applicatif n'a ni UPDATE ni DELETE sur cette table."""

    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, index=True)
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("user_account.id"))
    ip: Mapped[str | None] = mapped_column(String(45))
    action: Mapped[str] = mapped_column(String(64))
    object_type: Mapped[str] = mapped_column(String(64))
    object_id: Mapped[str | None] = mapped_column(String(64))
    before: Mapped[dict | None] = mapped_column(Json)
    after: Mapped[dict | None] = mapped_column(Json)


# --- Rapports planifiés, commentaires, agenda --------------------------------------


class ScheduledReport(Timestamped, Base):
    """Point d'avancement envoyé tout seul (chaque jour, semaine ou mois) aux destinataires choisis.

    Le contenu est recalculé à chaque envoi : résumé dans le corps du message, et les fichiers
    d'export voulus en pièces jointes du mail. Voir app/scheduled.py.
    """

    __tablename__ = "scheduled_report"
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("project.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    # daily, weekly, monthly
    frequency: Mapped[str] = mapped_column(String(8), default="weekly")
    # Lundi = 0 (hebdomadaire) ; jour du mois de 1 à 28 (mensuel)
    weekday: Mapped[int] = mapped_column(Integer, default=0)
    monthday: Mapped[int] = mapped_column(Integer, default=1)
    hour: Mapped[int] = mapped_column(Integer, default=8)
    minute: Mapped[int] = mapped_column(Integer, default=0)
    timezone: Mapped[str] = mapped_column(String(64), default="Europe/Paris")
    # Jours ouvrés seulement (quotidien) : pas d'envoi le samedi ni le dimanche
    workdays: Mapped[bool] = mapped_column(Boolean, default=True)
    lang: Mapped[str] = mapped_column(String(2), default="fr")
    # {"sections": [...], "formats": [...]} (voir scheduled.SECTIONS et FORMATS)
    content: Mapped[dict] = mapped_column(JSON, default=dict)
    # Clé d'un thème des exports, ou modele:<id> ; vide = choix par défaut de la Personnalisation
    theme: Mapped[str | None] = mapped_column(String(60))
    # {"users": [ids], "roles": [...], "emails": [...], "teams_url": str|None, "webhook_url": str|None}
    recipients: Mapped[dict] = mapped_column(JSON, default=dict)
    next_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # ok, partiel, echec
    last_status: Mapped[str | None] = mapped_column(String(8))
    last_detail: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("user_account.id", ondelete="SET NULL"))


class NodeComment(Base):
    """Commentaire sur une tâche, avec mentions @ et pièces jointes.

    node_id n'a pas de clé étrangère : une tâche mise à la corbeille puis restaurée garde le même
    identifiant, et retrouve donc ses commentaires. Ils partent quand la corbeille est vidée.
    """

    __tablename__ = "node_comment"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("project.id", ondelete="CASCADE"), index=True)
    node_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    author_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("user_account.id", ondelete="SET NULL"))
    body: Mapped[str] = mapped_column(Text, default="")
    # Comptes mentionnés (identifiants), prévenus à la publication
    mentions: Mapped[list[str]] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, index=True)
    edited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    attachments: Mapped[list["CommentAttachment"]] = relationship(
        cascade="all, delete-orphan", order_by="CommentAttachment.created_at", lazy="selectin"
    )


class CommentAttachment(Base):
    """Fichier joint à un commentaire. Gardé en base (sauvegardé avec elle), jamais sur le disque."""

    __tablename__ = "comment_attachment"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    comment_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("node_comment.id", ondelete="CASCADE"), index=True)
    filename: Mapped[str] = mapped_column(String(200))
    # Type reconnu au contrôle (jamais celui annoncé par le navigateur)
    mime: Mapped[str] = mapped_column(String(120))
    size: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64))
    content: Mapped[bytes] = mapped_column(LargeBinary)
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("user_account.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class CalendarFeed(Base):
    """Abonnement d'agenda (ICS) d'une personne : ses tâches, ou toute une intervention.

    Le jeton est dans l'adresse (les agendas ne savent pas ouvrir de session) : seule son
    empreinte est gardée. Le révoquer, c'est supprimer la ligne.
    """

    __tablename__ = "calendar_feed"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("user_account.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    # mine : mes tâches dans toutes mes interventions ; project : une intervention entière
    scope: Mapped[str] = mapped_column(String(8), default="mine")
    project_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("project.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(80))
    # {"tasks": bool, "milestones": bool, "done": bool, "window": bool}
    options: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class MapAnnotation(Timestamped, Base):
    """Annotation posée sur la carte d'une intervention.

    - ink : dessin à main levée gardé tel quel ; data = {"strokes": [{"p": [x0, y0, x1, y1…],
      "c": couleur, "w": épaisseur}]}, points relatifs au coin (x, y) ;
    - note : bulle de texte (idée, pensée) ; data = {"text": …, "shape": "bubble" | "rect"}.
    Position et taille en coordonnées de la carte, comme les tuiles.
    """

    __tablename__ = "map_annotation"
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("project.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(8))
    x: Mapped[float] = mapped_column(Float)
    y: Mapped[float] = mapped_column(Float)
    w: Mapped[float] = mapped_column(Float)
    h: Mapped[float] = mapped_column(Float)
    data: Mapped[dict] = mapped_column(Json)
    color: Mapped[str | None] = mapped_column(String(9))
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("user_account.id", ondelete="SET NULL"))
