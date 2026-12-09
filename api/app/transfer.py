"""Export et import d'une intervention complète, pour la reprendre sur une autre installation.

Le fichier est un JSON lisible. Les identifiants internes n'y figurent pas : chaque tâche,
plan ou équipement reçoit une référence courte (« n1 », « p1 », « a1 »...) qui ne sert qu'à
relier les éléments entre eux dans le fichier. Les personnes sont décrites par leur nom et,
quand on la connaît, leur adresse, pour être retrouvées sur l'installation d'arrivée.

Le champ « version » du fichier suit le format, pas le logiciel. Quand le format évolue,
on ajoute une étape dans UPGRADES pour qu'un ancien fichier reste importable.
"""

import ipaddress
import uuid
from collections.abc import Callable
from datetime import UTC, date, datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from . import custom
from .checks import CheckConfig
from .models import (
    Asset,
    AssetKind,
    ChecklistItem,
    Deliverable,
    DeliverableKind,
    DeliverableStatus,
    Incident,
    IpMapping,
    IpStatus,
    NodeAssignee,
    NodeDependency,
    NodeKind,
    NodeStatus,
    PlanNode,
    Project,
    ProjectEntry,
    ProjectMember,
    ProjectRole,
    Report,
    Severity,
    SubnetPlan,
    TimeEntry,
    User,
)
from .routers.registers import CATEGORIES, STATES
from .routers.registers import Kind as EntryKind
from .routers.views import BoardSettings
from .timesheet import split_minutes

FORMAT = "mind-mapper-projet"
VERSION = 1

# Garde-fous : un fichier hors norme est refusé avant de toucher à la base.
MAX_BYTES = 20 * 1024 * 1024
MAX_NODES = 5000
MAX_ITEMS = 50000
MAX_ROWS = 20000
MAX_TIME = 200000

Ref = Annotated[str, Field(min_length=1, max_length=40, pattern=r"^[A-Za-z0-9_-]+$")]
Text = Annotated[str, Field(max_length=20000)]


class _In(BaseModel):
    # Les champs inconnus (ajoutés par une version plus récente du même format) sont ignorés.
    model_config = ConfigDict(extra="ignore")


class PersonX(_In):
    ref: Ref
    display_name: str = Field(min_length=1, max_length=120)
    email: str | None = Field(default=None, max_length=254)
    role: ProjectRole | None = None  # rôle dans l'intervention, si la personne en était membre

    @field_validator("email")
    @classmethod
    def _email(cls, v: str | None) -> str | None:
        if v is None or not v.strip():
            return None
        v = v.strip().lower()
        return v if "@" in v and " " not in v else None


class ChecklistX(_In):
    label: str = Field(min_length=1, max_length=300)
    is_done: bool = False
    is_blocking: bool = False
    done_at: datetime | None = None
    # Vérification automatique (réglage seulement, pas le dernier résultat)
    check: CheckConfig | None = None
    # Cellules du tableau collé ; absentes des fichiers d'avant les colonnes.
    cells: list[Annotated[str, Field(max_length=300)]] | None = Field(default=None, max_length=30)


class AssigneeX(_In):
    person: Ref
    is_lead: bool = False


# Couleur de repérage (#rrggbb) ; absente des fichiers d'avant les couleurs.
ColorX = Annotated[str, Field(pattern=r"^#[0-9a-fA-F]{6}$")]


COST_FIELDS = ("cost_planned", "cost_actual")


def _num(v):
    return v if isinstance(v, int) else float(v)


class NodeX(_In):
    ref: Ref
    parent: Ref | None = None
    position: int = Field(default=0, ge=0, le=100000)
    kind: NodeKind
    title: str = Field(min_length=1, max_length=200)
    description: Text | None = None
    status: NodeStatus = NodeStatus.a_faire
    due_at: datetime | None = None
    is_key_point: bool = False
    weight: int = Field(default=1, ge=0, le=10)
    start_at: datetime | None = None
    duration_min: int | None = Field(default=None, ge=0, le=60 * 24 * 60)
    rollback_plan: Text | None = None
    rollback_min: int | None = Field(default=None, ge=0, le=60 * 24 * 60)
    is_no_return: bool = False
    # Priorité MoSCoW ; absente des fichiers d'avant les registres.
    moscow: Literal["must", "should", "could", "wont"] | None = None
    color: ColorX | None = None
    # Module Coûts ; absents des fichiers d'avant le module ou quand rien n'est saisi.
    cost_planned: float | None = Field(default=None, ge=0, le=1e9)
    cost_actual: float | None = Field(default=None, ge=0, le=1e9)
    # Temps passé global des fichiers du module Coûts d'avant la feuille de temps : repris en saisies.
    spent_min: int | None = Field(default=None, ge=0, le=60 * 24 * 60)
    x: float | None = Field(default=None, ge=-1e6, le=1e6)
    y: float | None = Field(default=None, ge=-1e6, le=1e6)
    assignees: list[AssigneeX] = Field(default_factory=list, max_length=200)
    checklist: list[ChecklistX] = Field(default_factory=list, max_length=500)
    checklist_columns: list[Annotated[str, Field(max_length=80)]] | None = Field(default=None, max_length=30)


class EntryX(_In):
    """Ligne d'un registre de pilotage (risque, partie prenante, SWOT, changement, application)."""

    ref: Ref
    kind: EntryKind
    title: str = Field(min_length=1, max_length=200)
    notes: Annotated[str, Field(max_length=4000)] | None = None
    owner: Annotated[str, Field(max_length=120)] | None = None
    category: Annotated[str, Field(max_length=24)] | None = None
    state: Annotated[str, Field(max_length=24)] | None = None
    score_a: int | None = Field(default=None, ge=1, le=5)
    score_b: int | None = Field(default=None, ge=1, le=5)
    due_at: datetime | None = None
    links: list[Ref] = Field(default_factory=list, max_length=100)


class DependencyX(_In):
    node: Ref
    depends_on: Ref


class PlanX(_In):
    ref: Ref
    label: str = Field(min_length=1, max_length=120)
    old_cidr: str | None = None
    new_cidr: str
    old_vlan: int | None = Field(default=None, ge=1, le=4094)
    new_vlan: int | None = Field(default=None, ge=1, le=4094)
    new_gateway: str | None = None

    @field_validator("old_cidr", "new_cidr")
    @classmethod
    def _cidr(cls, v: str | None) -> str | None:
        return None if v is None else str(ipaddress.ip_network(v, strict=False))

    @field_validator("new_gateway")
    @classmethod
    def _ip(cls, v: str | None) -> str | None:
        return None if v is None else str(ipaddress.ip_address(v))


class AssetX(_In):
    ref: Ref
    hostname: str = Field(min_length=1, max_length=120)
    kind: AssetKind = AssetKind.autre
    vendor: str | None = Field(default=None, max_length=80)
    model: str | None = Field(default=None, max_length=80)
    serial: str | None = Field(default=None, max_length=80)
    location: str | None = Field(default=None, max_length=160)


class MappingX(_In):
    asset: Ref
    plan: Ref
    old_ip: str | None = None
    new_ip: str
    status: IpStatus = IpStatus.a_faire
    switched_at: datetime | None = None

    @field_validator("old_ip", "new_ip")
    @classmethod
    def _ip(cls, v: str | None) -> str | None:
        return None if v is None else str(ipaddress.ip_address(v))


class DeliverableX(_In):
    kind: DeliverableKind = DeliverableKind.autre
    title: str = Field(min_length=1, max_length=200)
    status: DeliverableStatus = DeliverableStatus.brouillon
    owner: Ref | None = None


class IncidentX(_In):
    node: Ref | None = None
    severity: Severity
    description: Text = Field(min_length=1)
    resolution: Text | None = None
    opened_at: datetime | None = None
    closed_at: datetime | None = None


class ReportX(_In):
    summary: Text | None = None
    deviations: Text | None = None
    recommendations: Text | None = None
    signed_by_client: str | None = Field(default=None, max_length=160)
    signed_at: datetime | None = None
    locked: bool = False


class ProjectX(_In):
    code: str = Field(min_length=2, max_length=32, pattern=r"^[A-Za-z0-9_-]+$")
    title: str = Field(min_length=2, max_length=200)
    kind: str = Field(default="mixte", max_length=32)
    status: NodeStatus = NodeStatus.a_faire
    window_start: datetime | None = None
    window_end: datetime | None = None
    rollback_deadline: datetime | None = None
    # Limites de la vue Tableau ; absentes des fichiers d'avant la vue.
    board: BoardSettings | None = None
    color: ColorX | None = None
    budget: float | None = Field(default=None, ge=0, le=1e9)


class TimeX(_In):
    """Une ligne de la feuille de temps : une personne, une tâche, un jour."""

    node: Ref
    person: Ref
    day: date
    minutes: int = Field(ge=1, le=1440)
    note: Text | None = None


class ExportFile(_In):
    format: str
    version: int
    exported_at: datetime | None = None
    project: ProjectX
    people: list[PersonX] = Field(default_factory=list, max_length=MAX_ROWS)
    nodes: list[NodeX] = Field(default_factory=list, max_length=MAX_NODES)
    dependencies: list[DependencyX] = Field(default_factory=list, max_length=MAX_ROWS)
    plans: list[PlanX] = Field(default_factory=list, max_length=MAX_ROWS)
    assets: list[AssetX] = Field(default_factory=list, max_length=MAX_ROWS)
    mappings: list[MappingX] = Field(default_factory=list, max_length=MAX_ROWS)
    deliverables: list[DeliverableX] = Field(default_factory=list, max_length=MAX_ROWS)
    incidents: list[IncidentX] = Field(default_factory=list, max_length=MAX_ROWS)
    report: ReportX | None = None
    # Registres de pilotage ; absents des fichiers d'avant les registres.
    entries: list[EntryX] = Field(default_factory=list, max_length=MAX_ROWS)
    # Feuille de temps ; absente des fichiers d'avant le temps passé.
    time: list[TimeX] = Field(default_factory=list, max_length=MAX_TIME)

    @model_validator(mode="after")
    def _links(self) -> "ExportFile":
        """Toutes les références doivent exister, être uniques et l'arbre ne doit pas boucler."""
        problems: list[str] = []

        def unique(kind: str, refs: list[str]) -> set[str]:
            seen: set[str] = set()
            for r in refs:
                if r in seen:
                    problems.append(f"{kind} « {r} » présent deux fois")
                seen.add(r)
            return seen

        people = unique("personne", [p.ref for p in self.people])
        nodes = unique("tâche", [n.ref for n in self.nodes])
        plans = unique("plan", [p.ref for p in self.plans])
        assets = unique("équipement", [a.ref for a in self.assets])

        if sum(len(n.checklist) for n in self.nodes) > MAX_ITEMS:
            problems.append(f"plus de {MAX_ITEMS} points de check-list")
        parents: dict[str, str | None] = {}
        for n in self.nodes:
            if n.parent is not None and n.parent not in nodes:
                problems.append(f"tâche « {n.title} » : parent « {n.parent} » inconnu")
            parents[n.ref] = n.parent
            for a in n.assignees:
                if a.person not in people:
                    problems.append(f"tâche « {n.title} » : personne « {a.person} » inconnue")
        for ref in parents:
            seen, cur = set(), ref
            while cur is not None and cur not in seen:
                seen.add(cur)
                cur = parents.get(cur)
            if cur is not None:
                problems.append(f"la tâche « {ref} » est sa propre ancêtre")
                break
        for d in self.dependencies:
            if d.node not in nodes or d.depends_on not in nodes or d.node == d.depends_on:
                problems.append(f"dépendance {d.node} → {d.depends_on} invalide")
        for m in self.mappings:
            if m.asset not in assets or m.plan not in plans:
                problems.append(f"adresse {m.new_ip} : équipement ou plan inconnu")
        for d in self.deliverables:
            if d.owner is not None and d.owner not in people:
                problems.append(f"livrable « {d.title} » : responsable inconnu")
        for i in self.incidents:
            if i.node is not None and i.node not in nodes:
                problems.append("incident rattaché à une tâche inconnue")
        days: set[tuple[str, str, date]] = set()
        for te in self.time:
            if te.node not in nodes or te.person not in people:
                problems.append(f"temps passé du {te.day} : tâche ou personne inconnue")
            elif (te.node, te.person, te.day) in days:
                problems.append(f"temps passé du {te.day} présent deux fois pour la même personne et la même tâche")
            days.add((te.node, te.person, te.day))
        unique("ligne de registre", [e.ref for e in self.entries])
        apps = {e.ref for e in self.entries if e.kind == "application"}
        for e in self.entries:
            cats, steps = CATEGORIES[e.kind], STATES[e.kind]
            if e.category is not None and (cats is None or e.category not in cats):
                problems.append(f"registre « {e.title} » : catégorie « {e.category} » inconnue")
            if e.state is not None and (steps is None or e.state not in steps):
                problems.append(f"registre « {e.title} » : étape « {e.state} » inconnue")
            for link in e.links:
                if link not in apps or link == e.ref or e.kind != "application":
                    problems.append(f"registre « {e.title} » : dépendance « {link} » invalide")
        if problems:
            raise ValueError("; ".join(problems[:20]))
        return self


# Montées de version du format : UPGRADES[n] transforme un fichier en version n en version n + 1.
UPGRADES: dict[int, Callable[[dict[str, Any]], dict[str, Any]]] = {}


class ImportProblem(Exception):
    def __init__(self, problems: list[str]):
        super().__init__("; ".join(problems))
        self.problems = problems


def parse(raw: Any) -> ExportFile:
    """Vérifie le fichier et l'amène au format courant ; lève ImportProblem sinon."""
    if not isinstance(raw, dict) or raw.get("format") != FORMAT:
        raise ImportProblem(["ce fichier n'est pas un export de projet Mind Mapper"])
    version = raw.get("version")
    if not isinstance(version, int) or version < 1:
        raise ImportProblem(["version du fichier illisible"])
    if version > VERSION:
        raise ImportProblem(
            [
                f"fichier au format {version}, plus récent que cette installation (format {VERSION}) : "
                "mettez Mind Mapper à jour avant d'importer"
            ]
        )
    while version < VERSION:
        raw = UPGRADES[version](raw)
        version += 1
        raw["version"] = version
    try:
        return ExportFile.model_validate(raw)
    except ValidationError as exc:
        problems = []
        for err in exc.errors()[:20]:
            where = ".".join(str(p) for p in err["loc"])
            problems.append(f"{where} : {err['msg']}" if where else str(err["msg"]))
        raise ImportProblem(problems) from None


def _iso(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    return (dt if dt.tzinfo else dt.replace(tzinfo=UTC)).isoformat()


async def build(db: AsyncSession, project: Project) -> dict[str, Any]:
    """Construit le contenu du fichier d'export d'une intervention."""
    pid = project.id
    nodes = (
        (await db.execute(select(PlanNode).where(PlanNode.project_id == pid).order_by(PlanNode.position)))
        .scalars()
        .all()
    )
    node_ref = {n.id: f"n{i + 1}" for i, n in enumerate(nodes)}
    q_members = select(ProjectMember.user_id, ProjectMember.role).where(ProjectMember.project_id == pid)
    members = dict((await db.execute(q_members)).all())
    plans = (await db.execute(select(SubnetPlan).where(SubnetPlan.project_id == pid))).scalars().all()
    assets = (await db.execute(select(Asset).where(Asset.project_id == pid))).scalars().all()
    mappings = (await db.execute(select(IpMapping).where(IpMapping.project_id == pid))).scalars().all()
    deliverables = (await db.execute(select(Deliverable).where(Deliverable.project_id == pid))).scalars().all()
    incidents = (await db.execute(select(Incident).where(Incident.project_id == pid))).scalars().all()
    report = (await db.execute(select(Report).where(Report.project_id == pid))).scalar_one_or_none()
    q_entries = select(ProjectEntry).where(ProjectEntry.project_id == pid)
    entries = (await db.execute(q_entries.order_by(ProjectEntry.kind, ProjectEntry.position))).scalars().all()
    entry_ref = {str(e.id): f"e{i + 1}" for i, e in enumerate(entries)}
    deps = []
    if node_ref:
        q_deps = select(NodeDependency).where(NodeDependency.node_id.in_(list(node_ref)))
        deps = [d for d in (await db.execute(q_deps)).scalars() if d.depends_on_id in node_ref]

    times = []
    if node_ref:
        q_time = select(TimeEntry).where(TimeEntry.project_id == pid, TimeEntry.node_id.is_not(None))
        times = [t for t in (await db.execute(q_time.order_by(TimeEntry.day))).scalars() if t.node_id in node_ref]

    # Les personnes utiles : membres, personnes affectées, responsables de livrables, temps saisi.
    wanted = set(members) | {a.user_id for n in nodes for a in n.assignees} | {t.user_id for t in times}
    wanted |= {d.owner_id for d in deliverables if d.owner_id}
    users = (await db.execute(select(User).where(User.id.in_(wanted)))).scalars().all() if wanted else []
    users = sorted((u for u in users if u.deleted_at is None), key=lambda u: u.display_name.lower())
    person_ref = {u.id: f"u{i + 1}" for i, u in enumerate(users)}
    plan_ref = {p.id: f"p{i + 1}" for i, p in enumerate(plans)}
    asset_ref = {a.id: f"a{i + 1}" for i, a in enumerate(assets)}

    return {
        "format": FORMAT,
        "version": VERSION,
        "exported_at": datetime.now(UTC).isoformat(),
        "project": {
            "code": project.code,
            "title": project.title,
            "kind": project.kind,
            "status": project.status.value,
            "window_start": _iso(project.window_start),
            "window_end": _iso(project.window_end),
            "rollback_deadline": _iso(project.rollback_deadline),
            "board": project.board or None,
            **({"color": project.color} if project.color else {}),
            **({"budget": float(project.budget)} if project.budget is not None else {}),
        },
        "people": [
            {
                "ref": person_ref[u.id],
                "display_name": u.display_name,
                "email": u.email,
                "role": members[u.id].value if u.id in members else None,
            }
            for u in users
        ],
        "nodes": [
            {
                "ref": node_ref[n.id],
                "parent": node_ref.get(n.parent_id) if n.parent_id else None,
                "position": n.position,
                "kind": n.kind.value,
                "title": n.title,
                "description": n.description,
                "status": n.status.value,
                "due_at": _iso(n.due_at),
                "is_key_point": n.is_key_point,
                "weight": n.weight,
                "start_at": _iso(n.start_at),
                "duration_min": n.duration_min,
                "rollback_plan": n.rollback_plan,
                "rollback_min": n.rollback_min,
                "is_no_return": n.is_no_return,
                "moscow": n.moscow,
                **({"color": n.color} if n.color else {}),
                **{f: _num(getattr(n, f)) for f in COST_FIELDS if getattr(n, f) is not None},
                "x": n.x,
                "y": n.y,
                "assignees": [
                    {"person": person_ref[a.user_id], "is_lead": a.is_lead}
                    for a in n.assignees
                    if a.user_id in person_ref
                ],
                **({"checklist_columns": n.checklist_columns} if n.checklist_columns else {}),
                "checklist": [
                    {
                        "label": c.label,
                        "is_done": c.is_done,
                        "is_blocking": c.is_blocking,
                        "done_at": _iso(c.done_at),
                        **({"cells": c.cells} if c.cells else {}),
                        **(
                            {
                                "check": {
                                    "kind": c.check_kind,
                                    "target": c.check_target,
                                    "port": c.check_port,
                                    "expect": c.check_expect,
                                }
                            }
                            if c.check_kind
                            else {}
                        ),
                    }
                    for c in sorted(n.checklist, key=lambda c: c.position)
                ],
            }
            for n in nodes
        ],
        "dependencies": [{"node": node_ref[d.node_id], "depends_on": node_ref[d.depends_on_id]} for d in deps],
        "plans": [
            {
                "ref": plan_ref[p.id],
                "label": p.label,
                "old_cidr": str(p.old_cidr) if p.old_cidr else None,
                "new_cidr": str(p.new_cidr),
                "old_vlan": p.old_vlan,
                "new_vlan": p.new_vlan,
                "new_gateway": str(p.new_gateway) if p.new_gateway else None,
            }
            for p in plans
        ],
        "assets": [
            {
                "ref": asset_ref[a.id],
                "hostname": a.hostname,
                "kind": a.kind.value,
                "vendor": a.vendor,
                "model": a.model,
                "serial": a.serial,
                "location": a.location,
            }
            for a in assets
        ],
        "mappings": [
            {
                "asset": asset_ref[m.asset_id],
                "plan": plan_ref[m.subnet_plan_id],
                "old_ip": str(m.old_ip) if m.old_ip else None,
                "new_ip": str(m.new_ip),
                "status": m.status.value,
                "switched_at": _iso(m.switched_at),
            }
            for m in mappings
            if m.asset_id in asset_ref and m.subnet_plan_id in plan_ref
        ],
        "deliverables": [
            {
                "kind": d.kind.value,
                "title": d.title,
                "status": d.status.value,
                "owner": person_ref.get(d.owner_id) if d.owner_id else None,
            }
            for d in deliverables
        ],
        "incidents": [
            {
                "node": node_ref.get(i.node_id) if i.node_id else None,
                "severity": i.severity.value,
                "description": i.description,
                "resolution": i.resolution,
                "opened_at": _iso(i.opened_at),
                "closed_at": _iso(i.closed_at),
            }
            for i in incidents
        ],
        "report": None
        if report is None
        else {
            "summary": report.summary,
            "deviations": report.deviations,
            "recommendations": report.recommendations,
            "signed_by_client": report.signed_by_client,
            "signed_at": _iso(report.signed_at),
            "locked": report.locked,
        },
        "entries": [
            {
                "ref": entry_ref[str(e.id)],
                "kind": e.kind,
                "title": e.title,
                "notes": e.notes,
                "owner": e.owner,
                "category": e.category,
                "state": e.state,
                "score_a": e.score_a,
                "score_b": e.score_b,
                "due_at": _iso(e.due_at),
                "links": [entry_ref[str(x)] for x in (e.links or []) if str(x) in entry_ref],
            }
            for e in entries
        ],
        "time": [
            {
                "node": node_ref[t.node_id],
                "person": person_ref[t.user_id],
                "day": t.day.isoformat(),
                "minutes": t.minutes,
                **({"note": t.note} if t.note else {}),
            }
            for t in times
            if t.user_id in person_ref
        ],
    }


async def _free_code(db: AsyncSession, wanted: str) -> str:
    """Le code d'origine s'il est libre, sinon le même suivi de -2, -3..."""
    taken = set((await db.execute(select(Project.code).where(Project.code.like(f"{wanted[:26]}%")))).scalars())
    if wanted not in taken:
        return wanted
    for i in range(2, 10000):
        code = f"{wanted[:26]}-{i}"
        if code not in taken:
            return code
    return f"IMP-{uuid.uuid4().hex[:8]}"


async def restore(db: AsyncSession, data: ExportFile, importer: User, code: str | None = None) -> tuple[Project, dict]:
    """Crée une nouvelle intervention à partir d'un fichier vérifié. Ne valide pas la transaction."""
    notes: list[str] = []
    p = data.project
    kind = p.kind
    if await custom.kind_tree(db, kind) is None:
        notes.append(f"type d'intervention « {kind} » inconnu ici, remplacé par « mixte »")
        kind = "mixte"
    final_code = await _free_code(db, code or p.code)
    if final_code != p.code:
        notes.append(f"le code {p.code} existe déjà ici, l'intervention importée s'appelle {final_code}")
    project = Project(
        code=final_code,
        title=p.title,
        kind=kind,
        status=p.status,
        window_start=p.window_start,
        window_end=p.window_end,
        rollback_deadline=p.rollback_deadline,
        board={"wip": {k: v for k, v in p.board.wip.items() if v}} if p.board else None,
        color=p.color.lower() if p.color else None,
        budget=p.budget,
    )
    db.add(project)
    await db.flush()

    # Personnes : même adresse d'abord, sinon même nom parmi les intervenants sans adresse,
    # sinon un intervenant est créé (sans connexion, l'admin pourra lui ouvrir un accès).
    users: dict[str, uuid.UUID] = {}
    created = matched = 0
    for person in data.people:
        found = None
        if person.email:
            found = (await db.execute(select(User).where(func.lower(User.email) == person.email))).scalar_one_or_none()
        if found is None:
            found = (
                await db.execute(
                    select(User)
                    .where(User.display_name == person.display_name, User.email.is_(None), User.deleted_at.is_(None))
                    .limit(1)
                )
            ).scalar_one_or_none()
        if found is not None and found.deleted_at is None:
            matched += 1
        else:
            email = person.email if found is None else None
            found = User(email=email, display_name=person.display_name, has_login=False, password_hash=None)
            db.add(found)
            await db.flush()
            created += 1
        users[person.ref] = found.id

    # Membres : l'importateur est chef de projet ; les comptes retrouvés gardent leur rôle.
    roles: dict[uuid.UUID, ProjectRole] = {importer.id: ProjectRole.chef_projet}
    for person in data.people:
        uid = users[person.ref]
        if person.role is not None and uid not in roles:
            account = await db.get(User, uid)
            if account is not None and account.has_login:
                roles[uid] = person.role
    for uid, role in roles.items():
        db.add(ProjectMember(project_id=project.id, user_id=uid, role=role))

    # Tâches : les parents avant les enfants.
    ids: dict[str, uuid.UUID] = {n.ref: uuid.uuid4() for n in data.nodes}
    depth: dict[str, int] = {}
    by_ref = {n.ref: n for n in data.nodes}
    for ref in by_ref:
        cur, d = ref, 0
        while by_ref[cur].parent is not None:
            cur, d = by_ref[cur].parent, d + 1
        depth[ref] = d
    items = 0
    for n in sorted(data.nodes, key=lambda n: depth[n.ref]):
        db.add(
            PlanNode(
                id=ids[n.ref],
                project_id=project.id,
                parent_id=ids[n.parent] if n.parent else None,
                position=n.position,
                kind=n.kind,
                title=n.title,
                description=n.description,
                status=n.status,
                due_at=n.due_at,
                is_key_point=n.is_key_point,
                weight=n.weight,
                start_at=n.start_at,
                duration_min=n.duration_min,
                rollback_plan=n.rollback_plan,
                rollback_min=n.rollback_min,
                is_no_return=n.is_no_return,
                moscow=n.moscow,
                color=n.color.lower() if n.color else None,
                cost_planned=n.cost_planned,
                cost_actual=n.cost_actual,
                checklist_columns=n.checklist_columns,
                x=n.x,
                y=n.y,
            )
        )
        await db.flush()
        seen: set[uuid.UUID] = set()
        lead_done = False
        for a in n.assignees:
            uid = users[a.person]
            if uid in seen:
                continue
            seen.add(uid)
            lead = a.is_lead and not lead_done
            lead_done = lead_done or lead
            db.add(NodeAssignee(node_id=ids[n.ref], user_id=uid, is_lead=lead))
        for i, c in enumerate(n.checklist):
            db.add(
                ChecklistItem(
                    node_id=ids[n.ref],
                    position=i,
                    label=c.label,
                    is_done=c.is_done,
                    is_blocking=c.is_blocking,
                    done_at=c.done_at,
                    check_kind=c.check.kind if c.check else None,
                    check_target=c.check.target if c.check else None,
                    check_port=c.check.port if c.check else None,
                    check_expect=c.check.expect if c.check else None,
                    cells=c.cells,
                )
            )
            items += 1
    seen_deps = set()
    for d in data.dependencies:
        key = (ids[d.node], ids[d.depends_on])
        if key not in seen_deps:
            seen_deps.add(key)
            db.add(NodeDependency(node_id=key[0], depends_on_id=key[1]))

    plan_ids: dict[str, uuid.UUID] = {}
    for pl in data.plans:
        row = SubnetPlan(
            project_id=project.id,
            label=pl.label,
            old_cidr=pl.old_cidr,
            new_cidr=pl.new_cidr,
            old_vlan=pl.old_vlan,
            new_vlan=pl.new_vlan,
            new_gateway=pl.new_gateway,
        )
        db.add(row)
        await db.flush()
        plan_ids[pl.ref] = row.id
    asset_ids: dict[str, uuid.UUID] = {}
    for a in data.assets:
        row = Asset(
            project_id=project.id,
            hostname=a.hostname,
            kind=a.kind,
            vendor=a.vendor,
            model=a.model,
            serial=a.serial,
            location=a.location,
        )
        db.add(row)
        await db.flush()
        asset_ids[a.ref] = row.id
    for m in data.mappings:
        db.add(
            IpMapping(
                project_id=project.id,
                asset_id=asset_ids[m.asset],
                subnet_plan_id=plan_ids[m.plan],
                old_ip=m.old_ip,
                new_ip=m.new_ip,
                status=m.status,
                switched_at=m.switched_at,
            )
        )
    for d in data.deliverables:
        db.add(
            Deliverable(
                project_id=project.id,
                kind=d.kind,
                title=d.title,
                status=d.status,
                owner_id=users[d.owner] if d.owner else None,
            )
        )
    for i in data.incidents:
        db.add(
            Incident(
                project_id=project.id,
                node_id=ids[i.node] if i.node else None,
                severity=i.severity,
                description=i.description,
                resolution=i.resolution,
                opened_at=i.opened_at or datetime.now(UTC),
                closed_at=i.closed_at,
            )
        )
    if data.report is not None:
        r = data.report
        db.add(
            Report(
                project_id=project.id,
                summary=r.summary,
                deviations=r.deviations,
                recommendations=r.recommendations,
                signed_by_client=r.signed_by_client,
                signed_at=r.signed_at,
                locked=r.locked,
            )
        )
    entry_ids = {e.ref: uuid.uuid4() for e in data.entries}
    counters: dict[str, int] = {}
    for e in data.entries:
        pos = counters.get(e.kind, 0)
        counters[e.kind] = pos + 1
        db.add(
            ProjectEntry(
                id=entry_ids[e.ref],
                project_id=project.id,
                kind=e.kind,
                position=pos,
                title=e.title,
                notes=e.notes,
                owner=e.owner,
                category=e.category,
                state=e.state,
                score_a=e.score_a,
                score_b=e.score_b,
                due_at=e.due_at,
                links=[str(entry_ids[x]) for x in dict.fromkeys(e.links)],
            )
        )
    # Temps passé : les lignes de la feuille de temps, puis l'ancien champ global des coûts
    # (fichiers d'avant la feuille de temps), réparti comme à la migration.
    by_ref = {n.ref: n for n in data.nodes}
    for te in data.time:
        db.add(
            TimeEntry(
                project_id=project.id,
                node_id=ids[te.node],
                node_title=by_ref[te.node].title,
                user_id=users[te.person],
                day=te.day,
                minutes=te.minutes,
                note=te.note,
                created_by=importer.id,
            )
        )
    logged = {te.node for te in data.time}
    for n in data.nodes:
        if not n.spent_min or n.ref in logged:
            continue
        who = list(dict.fromkeys(users[a.person] for a in sorted(n.assignees, key=lambda a: not a.is_lead)))
        last = (n.due_at or n.start_at or datetime.now(UTC)).date()
        for uid in who or [importer.id]:
            for day, minutes in split_minutes(n.spent_min, last):
                db.add(
                    TimeEntry(
                        project_id=project.id,
                        node_id=ids[n.ref],
                        node_title=n.title,
                        user_id=uid,
                        day=day,
                        minutes=minutes,
                        created_by=importer.id,
                    )
                )
    await db.flush()
    summary = {
        "code": final_code,
        "tasks": len(data.nodes),
        "checklist_items": items,
        "dependencies": len(seen_deps),
        "people_matched": matched,
        "people_created": created,
        "plans": len(data.plans),
        "assets": len(data.assets),
        "mappings": len(data.mappings),
        "deliverables": len(data.deliverables),
        "incidents": len(data.incidents),
        "entries": len(data.entries),
        "time": len(data.time),
        "notes": notes,
    }
    return project, summary
