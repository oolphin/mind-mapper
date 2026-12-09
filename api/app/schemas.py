import re
import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from .models import AssetKind, IpStatus, NodeKind, NodeStatus, ProjectRole

_EMAIL = re.compile(r"^[A-Za-z0-9._%+'-]{1,64}@[A-Za-z0-9](?:[A-Za-z0-9.-]{0,251}[A-Za-z0-9])?$")


def _email(value: str) -> str:
    """Identifiant de connexion au format adresse. Les domaines internes (.local, .lan, .test) sont acceptés."""
    value = value.strip().lower()
    if not _EMAIL.match(value) or ".." in value:
        raise ValueError("adresse invalide")
    return value


Email = Annotated[str, AfterValidator(_email)]


class LoginIn(BaseModel):
    email: Email
    password: str = Field(min_length=1, max_length=256)
    otp: str | None = Field(default=None, pattern=r"^\d{6}$")
    # Réponse à un second facteur demandé par le serveur RADIUS : le mot de passe contient
    # alors le code saisi, et ce jeton reprend l'échange là où il s'était arrêté.
    challenge: str | None = Field(default=None, max_length=2000)


class Reauth(BaseModel):
    """Ressaisie du mot de passe (et du code TOTP s'il est activé) avant une action sensible."""

    # Vide pour un compte SSO, vérifié par une connexion récente plutôt que par un mot de passe
    password: str = Field(default="", max_length=256)
    otp: str | None = Field(default=None, pattern=r"^\d{6}$")


class MfaCode(BaseModel):
    otp: str = Field(pattern=r"^\d{6}$")


class MfaSetupOut(BaseModel):
    secret: str
    uri: str
    qr_svg: str


class MeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    email: str
    display_name: str
    is_admin: bool
    must_change_password: bool
    mfa_enabled: bool = False
    # Double authentification obligatoire pas encore configurée (premier administrateur)
    mfa_required: bool = False
    theme_mode: Literal["light", "dark", "system"] | None = None
    lang: Literal["fr", "en"] | None = None
    # Déplacement d'une tâche sur la carte : avec ses sous-tâches (bloc) ou seule (tuile)
    drag_mode: Literal["bloc", "tuile"] | None = None
    # local ou radius (compte du domaine : le mot de passe se gère dans l'annuaire)
    auth_source: str = "local"


class Preferences(BaseModel):
    """Seuls les champs envoyés sont modifiés : choisir la langue ne touche pas au mode, et inversement."""

    theme_mode: Literal["light", "dark", "system"] | None = None
    lang: Literal["fr", "en"] | None = None
    # Déplacement d'une tâche sur la carte : avec ses sous-tâches (bloc) ou seule (tuile)
    drag_mode: Literal["bloc", "tuile"] | None = None


class LoginOut(BaseModel):
    user: MeOut
    csrf_token: str


# Couleur de repérage : #rrggbb, rangée en minuscules pour comparer et exporter sans surprise.
Color = Annotated[str, Field(pattern=r"^#[0-9a-fA-F]{6}$"), AfterValidator(str.lower)]


class ProjectBase(BaseModel):
    code: str = Field(min_length=2, max_length=32, pattern=r"^[A-Za-z0-9_-]+$")
    title: str = Field(min_length=2, max_length=200)
    kind: str = Field(default="mixte", pattern=r"^[a-z0-9_-]{2,32}$")
    window_start: datetime | None = None
    window_end: datetime | None = None


class ProjectIn(ProjectBase):
    # Crée la carte de départ proposée pour ce type d'intervention
    with_template: bool = True
    # Équipe qui porte l'intervention (facultatif) : ses membres y ont accès d'office.
    team_id: uuid.UUID | None = None


class ProjectOut(ProjectBase):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    status: NodeStatus
    # Droit de modifier la structure de la carte (déplacer, rattacher, relier)
    can_edit: bool = False
    # Droit de lancer les vérifications automatiques (technicien, chef de projet)
    can_check: bool = False
    color: str | None = None


class ProjectColor(BaseModel):
    # null retire la couleur
    color: Color | None = None


class CheckOut(BaseModel):
    kind: str
    target: str
    port: int | None = None
    expect: str | None = None
    ok: bool | None = None
    at: datetime | None = None
    detail: str | None = None


class ChecklistOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    label: str
    is_done: bool
    is_blocking: bool
    check: CheckOut | None = None
    cells: list[str] | None = None


class AssignmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    team_id: uuid.UUID | None
    user_id: uuid.UUID | None


class AssigneeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    user_id: uuid.UUID
    is_lead: bool


class NodeTeamOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    team_id: uuid.UUID


class AssigneeIn(BaseModel):
    is_lead: bool = False


class AcceptanceBrief(BaseModel):
    """Où en est la recette d'une tâche, pour la pastille affichée dans toutes les vues."""

    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    state: str
    round: int = 1
    reserves_open: int = 0
    reserves_total: int = 0


class NodeIn(BaseModel):
    parent_id: uuid.UUID | None = None
    kind: NodeKind
    title: str = Field(min_length=1, max_length=200)
    due_at: datetime | None = None
    is_key_point: bool = False


# Durées en minutes : jusqu'à 60 jours, largement assez pour une intervention.
Minutes = Annotated[int, Field(ge=0, le=60 * 24 * 60)]


class NodePatch(BaseModel):
    version: int
    title: str | None = Field(default=None, min_length=1, max_length=200)
    status: NodeStatus | None = None
    due_at: datetime | None = None
    is_key_point: bool | None = None
    weight: int | None = Field(default=None, ge=0, le=10)
    start_at: datetime | None = None
    duration_min: Minutes | None = None
    rollback_plan: str | None = Field(default=None, max_length=4000)
    rollback_min: Minutes | None = None
    is_no_return: bool | None = None
    moscow: Literal["must", "should", "could", "wont"] | None = None
    color: Color | None = None
    team_id: uuid.UUID | None = None
    user_id: uuid.UUID | None = None


class NodeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    parent_id: uuid.UUID | None
    position: int
    kind: NodeKind
    title: str
    status: NodeStatus
    due_at: datetime | None
    is_key_point: bool
    weight: int = 1
    start_at: datetime | None = None
    duration_min: int | None = None
    rollback_plan: str | None = None
    rollback_min: int | None = None
    is_no_return: bool = False
    moscow: str | None = None
    color: str | None = None
    version: int
    x: float | None = None
    y: float | None = None
    checklist_columns: list[str] | None = None
    checklist: list[ChecklistOut]
    assignment: AssignmentOut | None  # équipe affectée
    assignees: list[AssigneeOut] = []
    # Équipes à qui la tâche est confiée
    teams: list[NodeTeamOut] = []
    # Recette de la tâche ou de la phase, s'il y en a une
    acceptance: AcceptanceBrief | None = None


class TilePosition(BaseModel):
    id: uuid.UUID
    x: float | None = Field(default=None, ge=-1e6, le=1e6)
    y: float | None = Field(default=None, ge=-1e6, le=1e6)


class LayoutIn(BaseModel):
    positions: list[TilePosition] = Field(max_length=2000)


class MoveIn(BaseModel):
    version: int
    parent_id: uuid.UUID | None = None
    # Rang voulu parmi les tâches sœurs (0 = en premier). Absent : en dernier si le parent change,
    # sinon la place ne bouge pas.
    index: int | None = Field(default=None, ge=0, le=100000)


class DependencyIn(BaseModel):
    node_id: uuid.UUID  # la tâche qui attend
    depends_on_id: uuid.UUID  # celle qui doit être finie avant


class DependencyOut(DependencyIn):
    model_config = ConfigDict(from_attributes=True)


class ChecklistToggle(BaseModel):
    is_done: bool


class ChecklistItemIn(BaseModel):
    label: str = Field(min_length=1, max_length=300)
    is_blocking: bool = False
    # Remise d'un élément supprimé (annuler) : même identifiant, même état, même place.
    id: uuid.UUID | None = None
    is_done: bool = False
    position: int | None = Field(default=None, ge=0, le=10_000)
    cells: list[Annotated[str, Field(max_length=300)]] | None = Field(default=None, max_length=30)


class ChecklistItemPatch(BaseModel):
    label: str | None = Field(default=None, min_length=1, max_length=300)
    is_blocking: bool | None = None


class ChecklistOrder(BaseModel):
    ids: list[uuid.UUID] = Field(max_length=500)


Cell = Annotated[str, Field(max_length=300)]


class ChecklistPasteItem(BaseModel):
    label: str = Field(min_length=1, max_length=300)
    is_blocking: bool = False
    is_done: bool = False
    # Toutes les colonnes de la ligne, quand on garde le tableau collé.
    cells: list[Cell] | None = Field(default=None, max_length=30)


class ChecklistPaste(BaseModel):
    """Liste collée depuis un tableau ou un texte, déjà relue dans l'aperçu."""

    items: list[ChecklistPasteItem] = Field(min_length=1, max_length=500)
    # En-têtes du tableau ; remplacent ceux déjà sur la tâche. Absent = simple liste.
    columns: list[Annotated[str, Field(max_length=80)]] | None = Field(default=None, max_length=30)


class ChecklistColumns(BaseModel):
    columns: list[Annotated[str, Field(max_length=80)]] | None = Field(default=None, max_length=30)


class ChecklistFromTemplate(BaseModel):
    template: str = Field(pattern=r"^[a-z0-9_-]{2,32}$")


class MappingIn(BaseModel):
    hostname: str = Field(min_length=1, max_length=120)
    kind: AssetKind = AssetKind.autre
    subnet_plan_id: uuid.UUID
    old_ip: str = Field(default="", max_length=45)
    new_ip: str = Field(max_length=45)


class PlanIn(BaseModel):
    label: str = Field(min_length=1, max_length=120)
    old_cidr: str | None = Field(default=None, max_length=49)
    new_cidr: str = Field(min_length=9, max_length=49)
    old_vlan: int | None = Field(default=None, ge=1, le=4094)
    new_vlan: int | None = Field(default=None, ge=1, le=4094)
    new_gateway: str | None = Field(default=None, max_length=45)


class PlanOut(PlanIn):
    id: uuid.UUID
    equipments: int
    overlaps: list[str]


class CsvImport(BaseModel):
    csv: str = Field(min_length=1, max_length=1_000_000)


class MappingOut(BaseModel):
    id: uuid.UUID
    hostname: str
    kind: AssetKind
    subnet: str
    subnet_plan_id: uuid.UUID
    old_ip: str
    new_ip: str
    status: IpStatus
    issues: list[str]


class IpStatusPatch(BaseModel):
    status: IpStatus


class PasswordChange(BaseModel):
    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=1, max_length=256)


class UserCreate(BaseModel):
    email: Email
    display_name: str = Field(min_length=2, max_length=120)
    is_admin: bool = False
    # radius : compte du domaine créé à l'avance (pas de mot de passe local)
    auth_source: Literal["local", "radius", "sso"] = "local"


class UserPatch(BaseModel):
    display_name: str | None = Field(default=None, min_length=2, max_length=120)
    is_admin: bool | None = None
    is_active: bool | None = None


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    email: str | None
    display_name: str
    has_login: bool
    is_admin: bool
    is_active: bool
    must_change_password: bool
    locked_until: datetime | None
    last_login_at: datetime | None
    mfa_enabled: bool = False
    auth_source: str = "local"


class UserWithPassword(BaseModel):
    user: UserOut
    temporary_password: str


class DirectoryEntry(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    email: str | None
    display_name: str
    has_login: bool


class PersonIn(BaseModel):
    """Intervenant créé à la volée depuis la carte : un nom, l'adresse est facultative."""

    display_name: str = Field(min_length=2, max_length=120)
    email: Email | None = None


class GrantAccess(BaseModel):
    email: Email | None = None


class MemberIn(BaseModel):
    user_id: uuid.UUID
    role: ProjectRole


class MemberOut(BaseModel):
    user_id: uuid.UUID
    email: str | None
    display_name: str
    role: ProjectRole


class TrashedNode(BaseModel):
    id: uuid.UUID
    root_id: uuid.UUID
    title: str
    count: int
    deleted_at: datetime
    deleted_by: str | None
    purge_at: datetime


class TrashedProject(BaseModel):
    id: uuid.UUID
    code: str
    title: str
    kind: str
    deleted_at: datetime
    deleted_by: str | None
    purge_at: datetime
    can_restore: bool


class RestoreResult(BaseModel):
    restored: int
    notes: list[str] = []
