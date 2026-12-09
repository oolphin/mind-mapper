"""Ce que l'intervention met à disposition des modèles de livrables.

Trois sortes de champs :
- les valeurs simples, remplacées dans le texte : {{projet.titre}}, {{date}}… ;
- les textes longs, qui peuvent faire plusieurs paragraphes : {{changement.description}}… ;
- les blocs, seuls sur leur ligne : {{tableau:adressage}}, {{carte}}…

La liste FIELDS sert aussi d'aide dans l'éditeur : chaque champ y a sa description, en français
et en anglais. Tout est lu en une fois ; le rendu ne refait aucune requête.
"""

import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import changes as change_rules
from .. import custom, schedule
from ..acceptance import project_people
from ..models import (
    Acceptance,
    Asset,
    ChangeRequest,
    IpMapping,
    NodeDependency,
    PlanNode,
    Project,
    ProjectEntry,
    ProjectRole,
    Report,
    SubnetPlan,
    User,
)


@dataclass
class Table:
    headers: list[str]
    rows: list[list[str]]
    # Largeurs relatives des colonnes (facultatives)
    widths: list[int] | None = None


@dataclass
class Ctx:
    lang: str
    values: dict[str, str] = field(default_factory=dict)
    texts: dict[str, str] = field(default_factory=dict)
    tables: dict[str, Table] = field(default_factory=dict)
    # Carte : (profondeur, titre, statut)
    outline: list[tuple[int, str, str]] = field(default_factory=list)


# (clé, sorte, description FR, description EN). sorte : valeur, texte, bloc.
FIELDS: list[tuple[str, str, str, str]] = [
    ("projet.titre", "valeur", "Titre de l'intervention", "Intervention title"),
    ("projet.code", "valeur", "Code de l'intervention", "Intervention code"),
    ("projet.type", "valeur", "Type d'intervention", "Intervention type"),
    ("projet.debut", "valeur", "Début de la fenêtre d'intervention", "Intervention window start"),
    ("projet.fin", "valeur", "Fin de la fenêtre d'intervention", "Intervention window end"),
    ("projet.limite_retour", "valeur", "Heure limite pour décider d'un retour arrière", "Rollback decision deadline"),
    ("projet.chefs", "valeur", "Chefs de projet", "Project leads"),
    ("projet.point_de_non_retour", "valeur", "Tâches marquées point de non-retour", "Point-of-no-return tasks"),
    ("projet.avancement", "valeur", "Avancement en %", "Progress in %"),
    ("projet.taches", "valeur", "Nombre de tâches", "Number of tasks"),
    ("projet.recette", "valeur", "État de la recette de l'intervention", "Intervention acceptance state"),
    ("document.titre", "valeur", "Titre du livrable", "Deliverable title"),
    ("document.version", "valeur", "Version du livrable", "Deliverable version"),
    ("document.statut", "valeur", "Statut du livrable", "Deliverable status"),
    ("document.auteur", "valeur", "Auteur du livrable", "Deliverable author"),
    ("date", "valeur", "Date du jour", "Today's date"),
    ("application", "valeur", "Nom de l'application (Personnalisation)", "Application name (Customisation)"),
    ("retour_arriere.duree", "valeur", "Durée totale du retour arrière", "Total rollback time"),
    (
        "retour_arriere.decision",
        "valeur",
        "Dernière heure pour décider du retour arrière",
        "Last time to decide to roll back",
    ),
    (
        "retour_arriere.debut_non_retour",
        "valeur",
        "Heure prévue du point de non-retour",
        "Planned point-of-no-return time",
    ),
    ("changement.ref", "valeur", "Numéro de la demande de changement", "Change request number"),
    ("changement.titre", "valeur", "Titre de la demande de changement", "Change request title"),
    ("changement.categorie", "valeur", "Standard, normal ou urgent", "Standard, normal or emergency"),
    ("changement.etat", "valeur", "Où en est la demande", "Change request state"),
    ("changement.risque", "valeur", "Niveau de risque (probabilité × impact)", "Risk level (likelihood × impact)"),
    ("changement.debut", "valeur", "Début prévu du changement", "Planned change start"),
    ("changement.fin", "valeur", "Fin prévue du changement", "Planned change end"),
    ("changement.coupure", "valeur", "Coupure de service prévue", "Planned service outage"),
    ("changement.demandeur", "valeur", "Demandeur", "Requester"),
    ("changement.cab", "valeur", "Date du passage en comité", "CAB meeting date"),
    ("changement.description", "texte", "Description du changement", "Change description"),
    ("changement.motif", "texte", "Justification", "Justification"),
    ("changement.impact", "texte", "Analyse d'impact", "Impact analysis"),
    ("changement.services", "texte", "Services et équipements touchés", "Affected services and devices"),
    ("changement.retour_arriere", "texte", "Plan de retour arrière de la demande", "Change rollback plan"),
    ("changement.tests", "texte", "Tests et contrôles", "Tests and checks"),
    ("changement.communication", "texte", "Communication prévue", "Planned communication"),
    ("changement.bilan", "texte", "Bilan après le changement", "Post-change review"),
    ("rapport.synthese", "texte", "Synthèse du rapport d'intervention", "Intervention report summary"),
    ("carte", "bloc", "La carte en liste à niveaux", "The map as a nested list"),
    ("tableau:phases", "bloc", "Phases et avancement", "Phases and progress"),
    ("tableau:taches", "bloc", "Toutes les tâches (phase, responsable, statut)", "All tasks (phase, owner, status)"),
    ("tableau:chronologie", "bloc", "Déroulé horaire calculé", "Computed timeline"),
    (
        "tableau:intervenants",
        "bloc",
        "Personnes de l'intervention et leur rôle",
        "People on the intervention and their role",
    ),
    ("tableau:checklists", "bloc", "Points de contrôle des check-lists", "Checklist checkpoints"),
    (
        "tableau:adressage",
        "bloc",
        "Plans d'adressage (ancien et nouveau réseau)",
        "Addressing plans (old and new network)",
    ),
    ("tableau:equipements", "bloc", "Équipements et adresses", "Devices and addresses"),
    ("tableau:retour_arriere", "bloc", "Étapes du retour arrière, dans l'ordre", "Rollback steps, in order"),
    ("tableau:risques", "bloc", "Registre des risques", "Risk register"),
    ("tableau:applications", "bloc", "Applications et dépendances", "Applications and dependencies"),
    ("tableau:changements", "bloc", "Demandes de changement de l'intervention", "Change requests of the intervention"),
    (
        "tableau:approbations",
        "bloc",
        "Avis donnés sur la demande de changement",
        "Opinions given on the change request",
    ),
    ("tableau:recette", "bloc", "Recettes et réserves", "Acceptances and reservations"),
    ("saut_de_page", "bloc", "Saut de page", "Page break"),
]

T = {
    "fr": {
        "status": {"a_faire": "À faire", "en_cours": "En cours", "termine": "Terminé", "bloque": "Bloqué"},
        "role": {"chef_projet": "Chef de projet", "technicien": "Technicien", "lecteur": "Lecteur"},
        "ip": {"a_faire": "À faire", "bascule": "Basculé", "valide": "Validé", "rollback": "Retour arrière"},
        "cat": {"standard": "Standard", "normal": "Normal", "urgent": "Urgent"},
        "state": {
            "brouillon": "Brouillon",
            "soumis": "Soumis",
            "approuve": "Approuvé",
            "refuse": "Refusé",
            "en_cours": "En cours",
            "termine": "Terminé",
            "annule": "Annulé",
        },
        "risk": {"faible": "Faible", "moyen": "Moyen", "eleve": "Élevé", "critique": "Critique"},
        "acc": {
            "a_recetter": "À recetter",
            "valide": "Validée",
            "reserves": "Validée avec réserves",
            "refuse": "Refusée",
        },
        "decision": {"approuve": "Favorable", "refuse": "Défavorable"},
        "docstatus": {"brouillon": "Brouillon", "relecture": "En relecture", "valide": "Validé", "livre": "Livré"},
        "none": "—",
        "yes": "Oui",
        "no": "Non",
        "min": "{n} min",
        "hours": "{h} h {m:02d}",
        "no_acceptance": "Pas encore demandée",
        "whole": "Toute l'intervention",
        "h_phase": ["Phase", "Tâches", "Terminées", "Avancement"],
        "h_tasks": ["Phase", "Tâche", "Responsable", "Début", "Durée", "Statut"],
        "h_chrono": ["Début", "Fin", "Tâche", "Durée", "Critique"],
        "h_people": ["Nom", "Rôle", "Tâches"],
        "h_check": ["Tâche", "Point de contrôle", "Bloquant", "Fait"],
        "h_plans": ["Réseau", "Ancien", "Nouveau", "VLAN", "Passerelle"],
        "h_assets": ["Équipement", "Type", "Réseau", "Ancienne IP", "Nouvelle IP", "État"],
        "h_rollback": ["Ordre", "Tâche à défaire", "Action de retour", "Durée"],
        "h_risks": ["Risque", "Probabilité", "Impact", "Niveau", "État", "Responsable", "Parade"],
        "h_apps": ["Application", "Nature", "Criticité", "Propriétaire", "Dépend de"],
        "h_changes": ["Réf.", "Changement", "Catégorie", "État", "Début", "Fin"],
        "h_approvals": ["Date", "Approbateur", "Avis", "Commentaire"],
        "h_acceptance": ["Élément", "État", "Réserves ouvertes"],
        "rollback_missing": "Plan de retour arrière à écrire",
    },
    "en": {
        "status": {"a_faire": "To do", "en_cours": "In progress", "termine": "Done", "bloque": "Blocked"},
        "role": {"chef_projet": "Project lead", "technicien": "Technician", "lecteur": "Viewer"},
        "ip": {"a_faire": "To do", "bascule": "Switched", "valide": "Validated", "rollback": "Rolled back"},
        "cat": {"standard": "Standard", "normal": "Normal", "urgent": "Emergency"},
        "state": {
            "brouillon": "Draft",
            "soumis": "Submitted",
            "approuve": "Approved",
            "refuse": "Refused",
            "en_cours": "In progress",
            "termine": "Done",
            "annule": "Cancelled",
        },
        "risk": {"faible": "Low", "moyen": "Medium", "eleve": "High", "critique": "Critical"},
        "acc": {
            "a_recetter": "To review",
            "valide": "Accepted",
            "reserves": "Accepted with reservations",
            "refuse": "Refused",
        },
        "decision": {"approuve": "Approve", "refuse": "Reject"},
        "docstatus": {"brouillon": "Draft", "relecture": "In review", "valide": "Approved", "livre": "Delivered"},
        "none": "—",
        "yes": "Yes",
        "no": "No",
        "min": "{n} min",
        "hours": "{h} h {m:02d}",
        "no_acceptance": "Not requested yet",
        "whole": "Whole intervention",
        "h_phase": ["Phase", "Tasks", "Done", "Progress"],
        "h_tasks": ["Phase", "Task", "Owner", "Start", "Duration", "Status"],
        "h_chrono": ["Start", "End", "Task", "Duration", "Critical"],
        "h_people": ["Name", "Role", "Tasks"],
        "h_check": ["Task", "Checkpoint", "Blocking", "Done"],
        "h_plans": ["Network", "Old", "New", "VLAN", "Gateway"],
        "h_assets": ["Device", "Type", "Network", "Old IP", "New IP", "State"],
        "h_rollback": ["Order", "Task to undo", "Rollback action", "Duration"],
        "h_risks": ["Risk", "Likelihood", "Impact", "Level", "State", "Owner", "Response"],
        "h_apps": ["Application", "Kind", "Criticality", "Owner", "Depends on"],
        "h_changes": ["Ref.", "Change", "Category", "State", "Start", "End"],
        "h_approvals": ["Date", "Approver", "Opinion", "Comment"],
        "h_acceptance": ["Item", "State", "Open reservations"],
        "rollback_missing": "Rollback plan to write",
    },
}


def tr(lang: str) -> dict[str, Any]:
    return T.get(lang, T["fr"])


def duration(minutes: int | None, lang: str) -> str:
    L = tr(lang)
    if not minutes:
        return L["none"]
    if minutes < 60:
        return L["min"].format(n=minutes)
    return L["hours"].format(h=minutes // 60, m=minutes % 60)


def fmt(dt: datetime | None, lang: str, tz: ZoneInfo | None, with_time: bool = True) -> str:
    dt = schedule.aware(dt)
    if dt is None:
        return tr(lang)["none"]
    dt = dt.astimezone(tz or ZoneInfo("UTC"))
    if lang == "en":
        return dt.strftime("%d/%m/%Y %H:%M" if with_time else "%d/%m/%Y")
    return dt.strftime("%d/%m/%Y à %H:%M" if with_time else "%d/%m/%Y")


async def gather(
    db: AsyncSession,
    project: Project,
    lang: str,
    tz: ZoneInfo | None,
    *,
    doc: dict[str, str] | None = None,
    change: ChangeRequest | None = None,
    now: datetime | None = None,
) -> Ctx:
    L = tr(lang)
    none = L["none"]
    now = now or datetime.now(UTC)
    pid = project.id
    ctx = Ctx(lang=lang)

    nodes = list((await db.execute(select(PlanNode).where(PlanNode.project_id == pid))).scalars())
    by_id = {n.id: n for n in nodes}
    deps = [
        tuple(d)
        for d in (
            await db.execute(
                select(NodeDependency.node_id, NodeDependency.depends_on_id)
                .join(PlanNode, PlanNode.id == NodeDependency.node_id)
                .where(PlanNode.project_id == pid)
            )
        ).all()
    ]
    sched = schedule.compute(project, nodes, deps, now=now)
    plan = {it["id"]: it for it in sched["items"]}
    children: dict = {}
    for n in nodes:
        children.setdefault(n.parent_id if n.parent_id in by_id else None, []).append(n)
    ordered: list[tuple[PlanNode, int]] = []

    def walk(parent, depth: int) -> None:
        for n in sorted(children.get(parent, []), key=lambda n: (n.position, n.title)):
            ordered.append((n, depth))
            walk(n.id, depth + 1)

    walk(None, 0)
    leaves = [n for n, _ in ordered if n.id not in children]

    # Personnes
    roles = await project_people(db, pid)
    wanted = set(roles) | {a.user_id for n in nodes for a in n.assignees}
    if change is not None:
        wanted |= {change.requested_by} if change.requested_by else set()
        wanted |= {uuid.UUID(a["by"]) for a in change.approvals or [] if a.get("by")}
    names: dict[uuid.UUID, str] = {}
    if wanted:
        names = dict((await db.execute(select(User.id, User.display_name).where(User.id.in_(wanted)))).all())

    # Phase de chaque tâche : son ancêtre de premier niveau (ou de deuxième, sous une racine unique)
    tops = children.get(None, [])
    while len(tops) == 1 and len(children.get(tops[0].id, [])) >= 2:
        tops = children[tops[0].id]
    top_ids = {t.id for t in tops}

    def top_of(n: PlanNode) -> PlanNode | None:
        cur = n
        while cur.parent_id and cur.id not in top_ids and cur.parent_id in by_id:
            cur = by_id[cur.parent_id]
        return cur if cur.id in top_ids else None

    def phase_of(n: PlanNode) -> str:
        top = top_of(n)
        return top.title if top is not None and top.id != n.id else ""

    # --- Valeurs simples --------------------------------------------------------------------
    kind_label = project.kind
    for k in (await custom.load(db, "kinds")).items:
        if k.key == project.kind:
            kind_label = k.label_for(lang)
    done = sum(1 for n in leaves if n.status.value == "termine")
    lead_names = sorted(names[u] for u, r in roles.items() if r == ProjectRole.chef_projet and u in names)
    acc_project = (
        await db.execute(select(Acceptance).where(Acceptance.project_id == pid, Acceptance.node_id.is_(None)))
    ).scalar_one_or_none()
    no_return = sched["no_return"]
    v = ctx.values
    v["projet.titre"] = project.title
    v["projet.code"] = project.code
    v["projet.type"] = kind_label
    v["projet.debut"] = fmt(project.window_start, lang, tz)
    v["projet.fin"] = fmt(project.window_end, lang, tz)
    v["projet.limite_retour"] = fmt(project.rollback_deadline, lang, tz)
    v["projet.chefs"] = ", ".join(lead_names) or none
    v["projet.point_de_non_retour"] = ", ".join(n.title for n, _ in ordered if n.is_no_return) or none
    v["projet.avancement"] = f"{round(100 * done / len(leaves)) if leaves else 0} %"
    v["projet.taches"] = str(len(leaves))
    v["projet.recette"] = L["acc"][acc_project.state.value] if acc_project else L["no_acceptance"]
    v["date"] = fmt(now, lang, tz, with_time=False)
    v["application"] = (await custom.load(db, "branding")).app_name
    v["retour_arriere.duree"] = duration(no_return.get("rollback_min"), lang)
    v["retour_arriere.decision"] = fmt(no_return.get("decision_limit"), lang, tz)
    v["retour_arriere.debut_non_retour"] = fmt(no_return.get("at"), lang, tz)
    for key, value in (doc or {}).items():
        v[f"document.{key}"] = value

    # --- Demande de changement liée -----------------------------------------------------------
    rep = await db.execute(select(Report).where(Report.project_id == pid))
    rep_row = rep.scalar_one_or_none()
    ctx.texts["rapport.synthese"] = (rep_row.summary if rep_row else None) or ""
    if change is not None:
        v["changement.ref"] = change_rules.ref(change)
        v["changement.titre"] = change.title
        v["changement.categorie"] = L["cat"].get(change.category, change.category)
        v["changement.etat"] = L["state"].get(change.state, change.state)
        level = change_rules.risk_level(change.risk_probability, change.risk_impact)
        v["changement.risque"] = f"{L['risk'][level]} ({change.risk_probability} × {change.risk_impact})"
        v["changement.debut"] = fmt(change.planned_start, lang, tz)
        v["changement.fin"] = fmt(change.planned_end, lang, tz)
        v["changement.coupure"] = duration(change.downtime_min, lang)
        v["changement.demandeur"] = names.get(change.requested_by, none) if change.requested_by else none
        v["changement.cab"] = fmt(change.cab_at, lang, tz)
        for key, attr in (
            ("description", "description"),
            ("motif", "reason"),
            ("impact", "impact"),
            ("services", "services"),
            ("retour_arriere", "rollback"),
            ("tests", "tests"),
            ("communication", "communication"),
            ("bilan", "review"),
        ):
            ctx.texts[f"changement.{key}"] = getattr(change, attr) or ""
        ctx.tables["tableau:approbations"] = Table(
            L["h_approvals"],
            [
                [
                    fmt(datetime.fromisoformat(a["at"]), lang, tz),
                    names.get(uuid.UUID(a["by"]), none) if a.get("by") else none,
                    L["decision"].get(a["decision"], a["decision"]),
                    a.get("comment") or "",
                ]
                for a in change.approvals or []
            ],
            [2, 2, 1, 4],
        )
    else:
        ctx.tables["tableau:approbations"] = Table(L["h_approvals"], [])

    # --- Carte et tâches ------------------------------------------------------------------------
    ctx.outline = [(d, n.title, L["status"][n.status.value]) for n, d in ordered]

    def lead_of(n: PlanNode) -> str:
        people = sorted(n.assignees, key=lambda a: not a.is_lead)
        return ", ".join(names[a.user_id] for a in people if a.user_id in names) or none

    phases = []
    for top in sorted(tops, key=lambda n: (n.position, n.title)):
        sub = [n for n in leaves if (t := top_of(n)) is not None and t.id == top.id]
        ok = sum(1 for n in sub if n.status.value == "termine")
        phases.append([top.title, str(len(sub)), str(ok), f"{round(100 * ok / len(sub)) if sub else 0} %"])
    ctx.tables["tableau:phases"] = Table(L["h_phase"], phases, [4, 1, 1, 1])
    ctx.tables["tableau:taches"] = Table(
        L["h_tasks"],
        [
            [
                phase_of(n),
                n.title,
                lead_of(n),
                fmt(plan.get(n.id, {}).get("start"), lang, tz),
                duration(plan.get(n.id, {}).get("duration_min"), lang),
                L["status"][n.status.value],
            ]
            for n in leaves
        ],
        [2, 4, 2, 2, 1, 1],
    )
    ctx.tables["tableau:chronologie"] = Table(
        L["h_chrono"],
        [
            [
                fmt(plan[n.id]["start"], lang, tz),
                fmt(plan[n.id]["end"], lang, tz),
                n.title,
                duration(plan[n.id]["duration_min"], lang),
                L["yes"] if plan[n.id]["critical"] else "",
            ]
            for n in sorted(leaves, key=lambda n: plan.get(n.id, {}).get("start") or now)
            if n.id in plan
        ],
        [2, 2, 4, 1, 1],
    )
    counts: dict[uuid.UUID, int] = {}
    for n in leaves:
        for a in n.assignees:
            counts[a.user_id] = counts.get(a.user_id, 0) + 1
    everyone = set(roles) | set(counts)
    ctx.tables["tableau:intervenants"] = Table(
        L["h_people"],
        sorted(
            (
                [names.get(u, none), L["role"][roles[u].value] if u in roles else none, str(counts.get(u, 0))]
                for u in everyone
                if u in names
            ),
            key=lambda r: r[0].lower(),
        ),
        [3, 2, 1],
    )
    ctx.tables["tableau:checklists"] = Table(
        L["h_check"],
        [
            [n.title, c.label, L["yes"] if c.is_blocking else "", "☑" if c.is_done else "☐"]
            for n, _ in ordered
            for c in sorted(n.checklist, key=lambda c: c.position)
        ],
        [3, 5, 1, 1],
    )

    # --- Adressage ----------------------------------------------------------------------------
    plans = list((await db.execute(select(SubnetPlan).where(SubnetPlan.project_id == pid))).scalars())
    plans.sort(key=lambda p: p.label.lower())
    ctx.tables["tableau:adressage"] = Table(
        L["h_plans"],
        [
            [
                p.label,
                str(p.old_cidr) if p.old_cidr else none,
                str(p.new_cidr),
                f"{p.old_vlan or none} → {p.new_vlan or none}" if p.old_vlan or p.new_vlan else none,
                str(p.new_gateway) if p.new_gateway else none,
            ]
            for p in plans
        ],
        [3, 2, 2, 1, 2],
    )
    assets = {a.id: a for a in (await db.execute(select(Asset).where(Asset.project_id == pid))).scalars()}
    plan_label = {p.id: p.label for p in plans}
    mappings = [
        m
        for m in (await db.execute(select(IpMapping).where(IpMapping.project_id == pid))).scalars()
        if m.asset_id in assets
    ]
    mappings.sort(key=lambda m: (plan_label.get(m.subnet_plan_id, ""), assets[m.asset_id].hostname.lower()))
    ctx.tables["tableau:equipements"] = Table(
        L["h_assets"],
        [
            [
                assets[m.asset_id].hostname,
                assets[m.asset_id].kind.value.replace("_", " "),
                plan_label.get(m.subnet_plan_id, ""),
                str(m.old_ip) if m.old_ip else none,
                str(m.new_ip),
                L["ip"][m.status.value],
            ]
            for m in mappings
        ],
        [3, 2, 2, 2, 2, 1],
    )

    # --- Retour arrière -----------------------------------------------------------------------
    steps = no_return.get("rollback") or []
    if not steps:
        # Sans point de non-retour : toutes les tâches qui ont un plan de retour, de la dernière à la première
        steps = [
            {"title": n.title, "rollback_plan": n.rollback_plan.strip(), "rollback_min": n.rollback_min}
            for n, _ in reversed(ordered)
            if (n.rollback_plan or "").strip()
        ]
    ctx.tables["tableau:retour_arriere"] = Table(
        L["h_rollback"],
        [
            [str(i), s["title"], s.get("rollback_plan") or L["rollback_missing"], duration(s.get("rollback_min"), lang)]
            for i, s in enumerate(steps, 1)
        ],
        [1, 3, 6, 1],
    )

    # --- Registres ----------------------------------------------------------------------------
    entries = list(
        (
            await db.execute(select(ProjectEntry).where(ProjectEntry.project_id == pid).order_by(ProjectEntry.position))
        ).scalars()
    )
    risks = [e for e in entries if e.kind == "risque"]
    ctx.tables["tableau:risques"] = Table(
        L["h_risks"],
        [
            [
                e.title,
                str(e.score_a or none),
                str(e.score_b or none),
                L["risk"][change_rules.risk_level(e.score_a or 1, e.score_b or 1)],
                e.state or none,
                e.owner or none,
                e.notes or "",
            ]
            for e in risks
        ],
        [3, 1, 1, 1, 1, 2, 4],
    )
    apps = [e for e in entries if e.kind == "application"]
    app_name = {str(e.id): e.title for e in apps}
    ctx.tables["tableau:applications"] = Table(
        L["h_apps"],
        [
            [
                e.title,
                e.category or none,
                str(e.score_a or none),
                e.owner or none,
                ", ".join(app_name[str(x)] for x in e.links or [] if str(x) in app_name) or none,
            ]
            for e in apps
        ],
        [3, 2, 1, 2, 3],
    )
    changes = await change_rules.project_changes(db, pid)
    ctx.tables["tableau:changements"] = Table(
        L["h_changes"],
        [
            [
                change_rules.ref(c),
                c.title,
                L["cat"].get(c.category, c.category),
                L["state"].get(c.state, c.state),
                fmt(c.planned_start, lang, tz),
                fmt(c.planned_end, lang, tz),
            ]
            for c in changes
        ],
        [1, 4, 1, 1, 2, 2],
    )
    accs = list((await db.execute(select(Acceptance).where(Acceptance.project_id == pid))).scalars())
    order = {n.id: i for i, (n, _) in enumerate(ordered)}
    accs.sort(key=lambda a: (a.node_id is not None, order.get(a.node_id, 0)))
    ctx.tables["tableau:recette"] = Table(
        L["h_acceptance"],
        [
            [
                by_id[a.node_id].title if a.node_id in by_id else L["whole"],
                L["acc"][a.state.value],
                str(a.reserves_open),
            ]
            for a in accs
            if a.node_id is None or a.node_id in by_id
        ],
        [4, 2, 1],
    )
    return ctx
