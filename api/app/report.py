"""Rapport post-intervention : collecte des données puis mise en page PDF.

Le rapport se construit en deux temps. collect() rassemble tout ce qu'il faut savoir sur une
intervention (avancement, écarts, check-lists avec qui a coché quoi, plan d'adressage, journal)
dans un dictionnaire simple, que l'interface affiche aussi en aperçu. render_html() met ce
dictionnaire en page aux couleurs de la Personnalisation, et render_pdf() le passe à WeasyPrint.

WeasyPrint ne va jamais chercher de ressource extérieure : seules les images data: (le logo)
sont acceptées, tout autre lien est refusé. Le texte saisi par les utilisateurs est échappé.
"""

import html
import uuid
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from . import acceptance as acceptance_rules
from . import custom, kinds
from .models import (
    Acceptance,
    Asset,
    AuditLog,
    ChecklistItem,
    Incident,
    IpMapping,
    IpStatus,
    NodeStatus,
    PlanNode,
    Project,
    ProjectMember,
    ProjectRole,
    Report,
    SubnetPlan,
    User,
)

# Au-delà, le journal du rapport ne garde que les entrées les plus récentes.
MAX_JOURNAL = 400

# --- Textes du rapport ----------------------------------------------------------------

TEXT: dict[str, dict[str, str]] = {
    "fr": {
        "title": "Rapport d'intervention",
        "generated": "Rapport généré le {date}",
        "times": "heures de {zone}",
        "page": "Page",
        "of": "sur",
        "kind": "Type",
        "status": "État",
        "window": "Fenêtre d'intervention",
        "rollback": "Point de non-retour",
        "lead": "Chef(s) de projet",
        "progress": "Avancement",
        "tasks_done": "tâches terminées",
        "costs": "Coûts",
        "budget": "Budget",
        "planned_cost": "Prévu",
        "actual_cost": "Réel",
        "forecast": "Prévision à terminaison",
        "variance": "Écart réel - prévu",
        "remaining": "Reste sur le budget",
        "consumed": "du budget dépensé",
        "no_budget": "aucun budget saisi",
        "fixed_costs": "Dépenses (matériel, licences, sous-traitance)",
        "labour": "Main-d'œuvre",
        "by_person_cost": "Main-d'œuvre par personne",
        "hours_planned": "Heures prévues",
        "hours_actual": "Heures passées",
        "person": "Personne",
        "missing_rates": "Sans taux horaire : {names}",
        "cost_state_ok": "Dans le budget",
        "cost_state_attention": "À surveiller",
        "cost_state_depasse": "Budget dépassé",
        "cost_state_sans_budget": "Sans budget",
        "items_done": "points de check-list cochés",
        "by_phase": "Avancement par phase",
        "phase": "Phase",
        "tasks": "Tâches",
        "done": "Terminées",
        "blocked": "Bloquées",
        "summary": "Synthèse",
        "deviations": "Écarts",
        "deviations_none": "Aucun écart relevé.",
        "deviations_noted": "Écarts notés par l'équipe",
        "auto_blocked": "Tâches bloquées",
        "auto_late": "Tâches en retard sur leur échéance",
        "auto_keypoints": "Points clés non terminés",
        "auto_blocking_items": "Points bloquants de check-list non cochés",
        "auto_rollback": "Équipements revenus à l'ancienne adresse",
        "incidents": "Incidents",
        "severity": "Gravité",
        "description": "Description",
        "resolution": "Résolution",
        "opened": "Ouvert le",
        "closed": "Clos le",
        "open": "en cours",
        "recommendations": "Recommandations",
        "checklists": "Check-lists",
        "checklists_none": "Aucune check-list sur cette intervention.",
        "item": "Point",
        "checked_by": "Coché par",
        "checked_at": "Le",
        "blocking": "bloquant",
        "not_done": "non coché",
        "addressing": "Plan d'adressage",
        "addressing_none": "Aucun plan d'adressage sur cette intervention.",
        "network": "Réseau",
        "old_net": "Ancien réseau",
        "new_net": "Nouveau réseau",
        "vlan": "VLAN",
        "gateway": "Passerelle",
        "equipment": "Équipement",
        "old_ip": "Ancienne IP",
        "new_ip": "Nouvelle IP",
        "switched": "Basculé le",
        "journal": "Journal",
        "journal_none": "Aucune action enregistrée.",
        "journal_cut": "Le journal compte {total} entrées : seules les {kept} plus récentes figurent ici.",
        "when": "Date",
        "who": "Qui",
        "what": "Action",
        "signatures": "Validation",
        "client": "Pour le client",
        "provider": "Pour l'équipe d'intervention",
        "signed_on": "Signé le {date}",
        "signature": "Signature",
        "locked": "Rapport verrouillé",
        "nobody": "personne",
        "unknown": "inconnu",
        "not_recorded": "non renseigné",
        "deleted": "élément supprimé",
        "a_faire": "À faire",
        "en_cours": "En cours",
        "termine": "Terminé",
        "bloque": "Bloqué",
        "ip_a_faire": "À faire",
        "ip_bascule": "Basculé",
        "ip_valide": "Validé",
        "ip_rollback": "Retour arrière",
        "mineur": "Mineur",
        "majeur": "Majeur",
        "critique": "Critique",
        "pv": "Procès-verbal de recette",
        "pv_title": "Procès-verbal de recette",
        "pv_generated": "Document généré le {date}",
        "pv_note": "Demande",
        "pv_comment": "Décision",
        "pv_none": "Aucune recette demandée sur cette intervention.",
        "pv_scope": "Élément recetté",
        "pv_whole": "Toute l'intervention",
        "pv_state": "Décision",
        "pv_round": "Passage {n}",
        "pv_requested": "Demandée par {who} le {date}",
        "pv_decided": "Tranchée par {who} le {date}",
        "pv_validators": "Valideurs",
        "pv_validators_default": "chefs de projet",
        "pv_reserves": "Réserves",
        "pv_reserve": "Réserve",
        "pv_severity": "Gravité",
        "pv_due": "À lever avant",
        "pv_lifted": "Levée",
        "pv_open": "à lever",
        "pv_counts": "{valide} validée(s), {reserves} avec réserves, {refuse} refusée(s), {a_recetter} en attente",
        "pv_reserves_open": "{n} réserve(s) encore à lever",
        "acc_a_recetter": "À recetter",
        "acc_valide": "Validé",
        "acc_reserves": "Validé avec réserves",
        "acc_refuse": "Refusé",
        "acc_mineure": "Mineure",
        "acc_majeure": "Majeure",
        "acc_projet": "Intervention",
        "acc_phase": "Phase",
        "acc_tache": "Tâche",
        "acc_jalon": "Jalon",
    },
    "en": {
        "title": "Intervention report",
        "generated": "Report generated on {date}",
        "times": "times in {zone}",
        "page": "Page",
        "of": "of",
        "kind": "Type",
        "status": "Status",
        "window": "Intervention window",
        "rollback": "Point of no return",
        "lead": "Project lead(s)",
        "progress": "Progress",
        "tasks_done": "tasks done",
        "costs": "Costs",
        "budget": "Budget",
        "planned_cost": "Planned",
        "actual_cost": "Actual",
        "forecast": "Forecast at completion",
        "variance": "Variance (actual - planned)",
        "remaining": "Budget left",
        "consumed": "of the budget spent",
        "no_budget": "no budget set",
        "fixed_costs": "Expenses (hardware, licences, subcontracting)",
        "labour": "Labour",
        "by_person_cost": "Labour by person",
        "hours_planned": "Planned hours",
        "hours_actual": "Hours spent",
        "person": "Person",
        "missing_rates": "No hourly rate: {names}",
        "cost_state_ok": "Within budget",
        "cost_state_attention": "Watch",
        "cost_state_depasse": "Over budget",
        "cost_state_sans_budget": "No budget",
        "items_done": "checklist items ticked",
        "by_phase": "Progress by phase",
        "phase": "Phase",
        "tasks": "Tasks",
        "done": "Done",
        "blocked": "Blocked",
        "summary": "Summary",
        "deviations": "Deviations",
        "deviations_none": "No deviation recorded.",
        "deviations_noted": "Deviations noted by the team",
        "auto_blocked": "Blocked tasks",
        "auto_late": "Tasks past their due date",
        "auto_keypoints": "Key points not done",
        "auto_blocking_items": "Blocking checklist items not ticked",
        "auto_rollback": "Equipment rolled back to its old address",
        "incidents": "Incidents",
        "severity": "Severity",
        "description": "Description",
        "resolution": "Resolution",
        "opened": "Opened",
        "closed": "Closed",
        "open": "ongoing",
        "recommendations": "Recommendations",
        "checklists": "Checklists",
        "checklists_none": "No checklist on this intervention.",
        "item": "Item",
        "checked_by": "Ticked by",
        "checked_at": "On",
        "blocking": "blocking",
        "not_done": "not ticked",
        "addressing": "Addressing plan",
        "addressing_none": "No addressing plan on this intervention.",
        "network": "Network",
        "old_net": "Old network",
        "new_net": "New network",
        "vlan": "VLAN",
        "gateway": "Gateway",
        "equipment": "Equipment",
        "old_ip": "Old IP",
        "new_ip": "New IP",
        "switched": "Switched on",
        "journal": "Log",
        "journal_none": "No action recorded.",
        "journal_cut": "The log holds {total} entries: only the {kept} most recent appear here.",
        "when": "Date",
        "who": "Who",
        "what": "Action",
        "signatures": "Sign-off",
        "client": "For the client",
        "provider": "For the intervention team",
        "signed_on": "Signed on {date}",
        "signature": "Signature",
        "locked": "Report locked",
        "nobody": "nobody",
        "unknown": "unknown",
        "not_recorded": "not recorded",
        "deleted": "deleted item",
        "a_faire": "To do",
        "en_cours": "In progress",
        "termine": "Done",
        "bloque": "Blocked",
        "ip_a_faire": "To do",
        "ip_bascule": "Switched",
        "ip_valide": "Validated",
        "ip_rollback": "Rolled back",
        "mineur": "Minor",
        "majeur": "Major",
        "critique": "Critical",
        "pv": "Acceptance record",
        "pv_title": "Acceptance record",
        "pv_generated": "Document generated on {date}",
        "pv_note": "Request",
        "pv_comment": "Decision",
        "pv_none": "No acceptance requested on this intervention.",
        "pv_scope": "Accepted item",
        "pv_whole": "The whole intervention",
        "pv_state": "Decision",
        "pv_round": "Round {n}",
        "pv_requested": "Requested by {who} on {date}",
        "pv_decided": "Decided by {who} on {date}",
        "pv_validators": "Approvers",
        "pv_validators_default": "project leads",
        "pv_reserves": "Reservations",
        "pv_reserve": "Reservation",
        "pv_severity": "Severity",
        "pv_due": "Lift by",
        "pv_lifted": "Lifted",
        "pv_open": "open",
        "pv_counts": "{valide} accepted, {reserves} with reservations, {refuse} refused, {a_recetter} pending",
        "pv_reserves_open": "{n} reservation(s) still open",
        "acc_a_recetter": "To review",
        "acc_valide": "Accepted",
        "acc_reserves": "Accepted with reservations",
        "acc_refuse": "Refused",
        "acc_mineure": "Minor",
        "acc_majeure": "Major",
        "acc_projet": "Intervention",
        "acc_phase": "Phase",
        "acc_tache": "Task",
        "acc_jalon": "Milestone",
    },
}

# Libellés du journal : (type d'objet, action) -> (français, anglais)
JOURNAL: dict[tuple[str, str], tuple[str, str]] = {
    ("project", "create"): ("Intervention créée", "Intervention created"),
    ("project", "import"): ("Intervention importée", "Intervention imported"),
    ("project", "export"): ("Intervention exportée", "Intervention exported"),
    ("project", "trash"): ("Intervention mise à la corbeille", "Intervention moved to the bin"),
    ("project", "restore"): ("Intervention restaurée", "Intervention restored"),
    ("project", "reset_layout"): ("Carte réorganisée", "Map rearranged"),
    ("project", "report_update"): ("Rapport modifié", "Report edited"),
    ("project", "report_pdf"): ("Rapport PDF généré", "PDF report generated"),
    ("project", "acceptance_pdf"): ("Procès-verbal de recette généré", "Acceptance record generated"),
    ("project", "template_save"): ("Enregistrée comme modèle", "Saved as a template"),
    ("project", "export_xlsx"): ("Classeur de pilotage exporté", "Steering workbook exported"),
    ("project", "export_pdf"): ("Dossier de pilotage exporté", "Steering pack exported"),
    ("project", "export_pptx"): ("Présentation de pilotage exportée", "Steering slides exported"),
    ("project", "export_csv"): ("Tâches exportées en CSV", "Tasks exported as CSV"),
    ("plan_node", "create"): ("Tâche ajoutée", "Task added"),
    ("plan_node", "update"): ("Tâche modifiée", "Task edited"),
    ("plan_node", "delete"): ("Tâche supprimée", "Task deleted"),
    ("plan_node", "restore"): ("Tâche restaurée", "Task restored"),
    ("plan_node", "purge"): ("Tâche effacée de la corbeille", "Task purged from the bin"),
    ("plan_node", "assign"): ("Personne affectée", "Person assigned"),
    ("plan_node", "unassign"): ("Personne retirée", "Person removed"),
    ("plan_node", "move"): ("Tâche déplacée", "Task moved"),
    ("plan_node", "add_dependency"): ("Dépendance ajoutée", "Dependency added"),
    ("plan_node", "remove_dependency"): ("Dépendance retirée", "Dependency removed"),
    ("checklist_item", "check"): ("Case cochée", "Item ticked"),
    ("checklist_item", "uncheck"): ("Case décochée", "Item unticked"),
    ("checklist_item", "create"): ("Point de check-list ajouté", "Checklist item added"),
    ("checklist_item", "update"): ("Point de check-list modifié", "Checklist item edited"),
    ("checklist_item", "delete"): ("Point de check-list supprimé", "Checklist item deleted"),
    ("checklist_item", "template"): ("Modèle de check-list appliqué", "Checklist template applied"),
    ("subnet_plan", "create"): ("Plan d'adressage ajouté", "Addressing plan added"),
    ("subnet_plan", "update"): ("Plan d'adressage modifié", "Addressing plan edited"),
    ("subnet_plan", "delete"): ("Plan d'adressage supprimé", "Addressing plan deleted"),
    ("ip_mapping", "create"): ("Équipement ajouté au plan", "Equipment added to the plan"),
    ("ip_mapping", "update"): ("Adresse modifiée", "Address edited"),
    ("ip_mapping", "delete"): ("Équipement retiré du plan", "Equipment removed from the plan"),
    ("ip_mapping", "import"): ("Import CSV du plan d'adressage", "Addressing plan CSV import"),
    ("acceptance", "request"): ("Recette demandée", "Acceptance requested"),
    ("acceptance", "rerequest"): ("Recette demandée à nouveau", "Acceptance requested again"),
    ("acceptance", "validators"): ("Valideurs de la recette modifiés", "Acceptance approvers changed"),
    ("acceptance", "cancel"): ("Demande de recette retirée", "Acceptance request withdrawn"),
    ("acceptance", "valide"): ("Recette validée", "Acceptance granted"),
    ("acceptance", "reserves"): ("Recette validée avec réserves", "Accepted with reservations"),
    ("acceptance", "refuse"): ("Recette refusée", "Acceptance refused"),
    ("acceptance", "reopen"): ("Recette rouverte", "Acceptance reopened"),
    ("acceptance", "reserve_add"): ("Réserve ajoutée", "Reservation added"),
    ("acceptance", "reserve_update"): ("Réserve modifiée", "Reservation edited"),
    ("acceptance", "reserve_lift"): ("Réserve levée", "Reservation lifted"),
    ("acceptance", "reserve_unlift"): ("Réserve remise", "Reservation reinstated"),
    ("acceptance", "reserve_delete"): ("Réserve retirée", "Reservation removed"),
}


def css_text(value: str) -> str:
    """Texte placé dans une chaîne CSS (content: "…") : tout ce qui n'est pas lettre, chiffre ou
    ponctuation courante devient un échappement CSS. Un nom d'application ou un code
    d'intervention ne peut ainsi ni fermer la chaîne, ni la balise <style>, ni ajouter de règle."""
    safe = set(" ·-_.,'()/:&+#%@")
    out = []
    for c in value.replace("\n", " ")[:300]:
        out.append(c if c.isalnum() or c in safe else f"\\{ord(c):x} ")
    return "".join(out)


def tr(lang: str, key: str, **values: Any) -> str:
    text = TEXT.get(lang, TEXT["fr"]).get(key, key)
    return text.format(**values) if values else text


def _aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def _client_signer(a) -> str | None:
    """Recette signée sur le portail client : le nom saisi par le client, marqué comme tel
    (« client » s'écrit de la même façon en français et en anglais)."""
    if not getattr(a, "signed_name", None):
        return None
    return f"{a.signed_name} (client)"


def _iso(dt: datetime | None) -> str | None:
    dt = _aware(dt)
    return dt.isoformat() if dt else None


def _pct(done: int, total: int) -> int:
    return round(100 * done / total) if total else 0


# --- Collecte ----------------------------------------------------------------------------


async def collect(db: AsyncSession, project: Project, lang: str = "fr") -> dict[str, Any]:
    """Tout ce que le rapport affiche, sous forme de données simples (JSON)."""
    pid = project.id
    now = datetime.now(UTC)
    nodes = list(
        (await db.execute(select(PlanNode).where(PlanNode.project_id == pid).order_by(PlanNode.position)))
        .scalars()
        .all()
    )
    children: dict[uuid.UUID | None, list[PlanNode]] = {}
    for n in nodes:
        children.setdefault(n.parent_id, []).append(n)
    # Ordre de lecture de la carte : chaque phase suivie de ses tâches, en profondeur.
    ordered: list[tuple[PlanNode, int]] = []

    def walk(parent: uuid.UUID | None, depth: int) -> None:
        for n in sorted(children.get(parent, []), key=lambda n: (n.position, n.title)):
            ordered.append((n, depth))
            walk(n.id, depth + 1)

    walk(None, 0)
    leaves = [n for n in nodes if n.id not in children]

    plans = (await db.execute(select(SubnetPlan).where(SubnetPlan.project_id == pid))).scalars().all()
    assets = {a.id: a for a in (await db.execute(select(Asset).where(Asset.project_id == pid))).scalars()}
    mappings = (await db.execute(select(IpMapping).where(IpMapping.project_id == pid))).scalars().all()
    incidents = (
        (await db.execute(select(Incident).where(Incident.project_id == pid).order_by(Incident.opened_at)))
        .scalars()
        .all()
    )
    report = (await db.execute(select(Report).where(Report.project_id == pid))).scalar_one_or_none()
    acceptances = list((await db.execute(select(Acceptance).where(Acceptance.project_id == pid))).scalars())

    # Journal : les actions sur l'intervention et sur tout ce qui lui appartient encore.
    items: list[ChecklistItem] = [c for n in nodes for c in n.checklist]
    names: dict[str, str] = {str(pid): project.code}
    names |= {str(n.id): n.title for n in nodes}
    names |= {str(c.id): c.label for c in items}
    names |= {str(p.id): p.label for p in plans}
    names |= {str(m.id): assets[m.asset_id].hostname for m in mappings if m.asset_id in assets}
    node_title = {n.id: n.title for n in nodes}
    names |= {str(a.id): node_title.get(a.node_id, project.code) for a in acceptances}
    q_journal = select(AuditLog).where(AuditLog.object_id.in_(list(names))).order_by(AuditLog.at.desc())
    journal_rows = list((await db.execute(q_journal.limit(MAX_JOURNAL))).scalars())
    total_journal = len(journal_rows)
    if total_journal == MAX_JOURNAL:
        total_journal = (
            await db.execute(select(func.count()).select_from(AuditLog).where(AuditLog.object_id.in_(list(names))))
        ).scalar_one()
    journal_rows.reverse()

    # Personnes citées : affectées, ayant coché, auteurs du journal.
    wanted = {a.user_id for n in nodes for a in n.assignees}
    wanted |= {c.done_by for c in items if c.done_by}
    wanted |= {r.user_id for r in journal_rows if r.user_id}
    wanted |= {m.switched_by for m in mappings if m.switched_by}
    for a in acceptances:
        wanted |= {u for u in (a.requested_by, a.decided_by) if u}
        wanted |= {u for r in a.reserves for u in (r.created_by, r.lifted_by) if u}
        wanted |= acceptance_rules.designated(a)
    leads_q = select(ProjectMember.user_id).where(
        ProjectMember.project_id == pid, ProjectMember.role == ProjectRole.chef_projet
    )
    lead_ids = list((await db.execute(leads_q)).scalars())
    wanted |= set(lead_ids)
    people: dict[uuid.UUID, str] = {}
    if wanted:
        for u in (await db.execute(select(User).where(User.id.in_(wanted)))).scalars():
            people[u.id] = u.display_name

    def who(uid: uuid.UUID | None) -> str | None:
        return people.get(uid) if uid else None

    # Avancement
    status_count = {s.value: 0 for s in NodeStatus}
    for n in leaves:
        status_count[n.status.value] += 1
    items_done = sum(1 for c in items if c.is_done)
    phases = []
    # Une carte posée sous une seule racine (le site, la société) : les phases sont au niveau du dessous.
    tops = children.get(None, [])
    while len(tops) == 1 and len(children.get(tops[0].id, [])) >= 2:
        tops = children[tops[0].id]
    for top in sorted(tops, key=lambda n: (n.position, n.title)):
        sub: list[PlanNode] = []
        stack = [top]
        while stack:
            cur = stack.pop()
            kids = children.get(cur.id, [])
            if kids:
                stack.extend(kids)
            else:
                sub.append(cur)
        done = sum(1 for n in sub if n.status == NodeStatus.termine)
        phases.append(
            {
                "title": top.title,
                "status": top.status.value,
                "tasks": len(sub),
                "done": done,
                "blocked": sum(1 for n in sub if n.status == NodeStatus.bloque),
                "percent": _pct(done, len(sub)),
            }
        )

    # Écarts relevés automatiquement
    late = [
        n
        for n in nodes
        if n.due_at is not None and n.status != NodeStatus.termine and _aware(n.due_at) < now  # type: ignore[operator]
    ]
    auto = {
        "blocked": [n.title for n, _ in ordered if n.status == NodeStatus.bloque],
        "late": [{"title": n.title, "due_at": _iso(n.due_at)} for n in late],
        "keypoints": [n.title for n, _ in ordered if n.is_key_point and n.status != NodeStatus.termine],
        "blocking_items": [
            {"task": n.title, "label": c.label}
            for n, _ in ordered
            for c in n.checklist
            if c.is_blocking and not c.is_done
        ],
        "rollback": [
            assets[m.asset_id].hostname for m in mappings if m.status == IpStatus.rollback and m.asset_id in assets
        ],
    }

    plan_label = {p.id: p.label for p in plans}
    kind_label = project.kind
    for k in (await custom.load(db, "kinds")).items:
        if k.key == project.kind:
            kind_label = k.label_for(lang)

    def journal_entry(r: AuditLog) -> dict[str, Any]:
        fr, en = JOURNAL.get((r.object_type, r.action), (f"{r.object_type} · {r.action}", ""))
        label = (en or fr) if lang == "en" else fr
        target = names.get(r.object_id or "")
        if target is None and isinstance(r.before, dict):
            target = r.before.get("title") or r.before.get("label")
        detail = None
        after = r.after if isinstance(r.after, dict) else {}
        if r.object_type == "plan_node" and "status" in after:
            detail = tr(lang, str(after["status"]))
        elif r.object_type == "plan_node" and r.action == "assign":
            detail = after.get("name")
        return {
            "at": _iso(r.at),
            "who": who(r.user_id) or tr(lang, "unknown"),
            "action": label,
            "target": target if r.object_type != "project" else None,
            "detail": detail,
        }

    return {
        "lang": lang,
        "generated_at": now.isoformat(),
        "project": {
            "code": project.code,
            "title": project.title,
            "kind": project.kind,
            "kind_label": kind_label,
            "status": project.status.value,
            "window_start": _iso(project.window_start),
            "window_end": _iso(project.window_end),
            "rollback_deadline": _iso(project.rollback_deadline),
            "leads": sorted(people[u] for u in lead_ids if u in people),
        },
        "report": {
            "summary": report.summary if report else None,
            "deviations": report.deviations if report else None,
            "recommendations": report.recommendations if report else None,
            "signed_by_client": report.signed_by_client if report else None,
            "signed_at": _iso(report.signed_at) if report else None,
            "locked": bool(report and report.locked),
            "version": report.version if report else 0,
        },
        "progress": {
            "tasks": len(leaves),
            "done": status_count["termine"],
            "percent": _pct(status_count["termine"], len(leaves)),
            "by_status": status_count,
            "items": len(items),
            "items_done": items_done,
            "items_percent": _pct(items_done, len(items)),
            "phases": phases,
        },
        "deviations": auto,
        "incidents": [
            {
                "severity": i.severity.value,
                "description": i.description,
                "resolution": i.resolution,
                "opened_at": _iso(i.opened_at),
                "closed_at": _iso(i.closed_at),
                "task": next((n.title for n in nodes if n.id == i.node_id), None),
            }
            for i in incidents
        ],
        "checklists": [
            {
                "task": n.title,
                "depth": depth,
                "status": n.status.value,
                "assignees": [people[a.user_id] for a in n.assignees if a.user_id in people],
                "items": [
                    {
                        "label": c.label,
                        "is_done": c.is_done,
                        "is_blocking": c.is_blocking,
                        "done_by": who(c.done_by),
                        "done_at": _iso(c.done_at),
                    }
                    for c in sorted(n.checklist, key=lambda c: c.position)
                ],
            }
            for n, depth in ordered
            if n.checklist
        ],
        "addressing": {
            "plans": [
                {
                    "label": p.label,
                    "old_cidr": str(p.old_cidr) if p.old_cidr else None,
                    "new_cidr": str(p.new_cidr),
                    "old_vlan": p.old_vlan,
                    "new_vlan": p.new_vlan,
                    "new_gateway": str(p.new_gateway) if p.new_gateway else None,
                }
                for p in plans
            ],
            "mappings": sorted(
                (
                    {
                        "hostname": assets[m.asset_id].hostname,
                        "kind": assets[m.asset_id].kind.value,
                        "plan": plan_label.get(m.subnet_plan_id, ""),
                        "old_ip": str(m.old_ip) if m.old_ip else None,
                        "new_ip": str(m.new_ip),
                        "status": m.status.value,
                        "switched_at": _iso(m.switched_at),
                        "switched_by": who(m.switched_by),
                    }
                    for m in mappings
                    if m.asset_id in assets
                ),
                key=lambda m: (m["plan"], m["hostname"].lower()),
            ),
        },
        "journal": {"total": total_journal, "entries": [journal_entry(r) for r in journal_rows]},
        "acceptance": acceptance_record(acceptances, nodes, ordered, who),
    }


def acceptance_record(acceptances, nodes, ordered, who) -> dict[str, Any]:
    """Procès-verbal de recette : chaque recette dans l'ordre de la carte, l'intervention d'abord."""
    by_id = {n.id: n for n in nodes}
    rank = {n.id: i for i, (n, _) in enumerate(ordered)}
    rows = sorted(acceptances, key=lambda a: (a.node_id is not None, rank.get(a.node_id, 0)))
    counts = {"a_recetter": 0, "valide": 0, "reserves": 0, "refuse": 0}
    items = []
    for a in rows:
        node = by_id.get(a.node_id) if a.node_id else None
        counts[a.state.value] += 1
        items.append(
            {
                "scope": node.title if node else None,
                "kind": node.kind.value if node else "projet",
                "state": a.state.value,
                "round": a.round,
                "requested_by": who(a.requested_by),
                "requested_at": _iso(a.requested_at),
                "request_note": a.request_note,
                "validators": [n for n in (who(u) for u in acceptance_rules.designated(a)) if n],
                "decided_by": who(a.decided_by) or _client_signer(a),
                "decided_at": _iso(a.decided_at),
                "decision_comment": a.decision_comment,
                "reserves": [
                    {
                        "label": r.label,
                        "severity": r.severity,
                        "due_at": _iso(r.due_at),
                        "lifted_by": who(r.lifted_by),
                        "lifted_at": _iso(r.lifted_at),
                        "lift_comment": r.lift_comment,
                    }
                    for r in a.reserves
                ],
            }
        )
    open_reserves = sum(1 for a in rows for r in a.reserves if r.lifted_at is None)
    return {"items": items, "counts": counts, "reserves_open": open_reserves}


# --- Mise en page ------------------------------------------------------------------------

CSS = """
@page {
  size: A4;
  margin: 22mm 16mm 20mm 16mm;
  @top-left { content: element(head); }
  @bottom-left { content: "{footer}"; font-size: 7.5pt; color: {pagetext}; }
  @bottom-right { content: "{page} " counter(page) " {of} " counter(pages); font-size: 7.5pt; color: {pagetext}; }
}
@page :first { @top-left { content: none; } }
* { box-sizing: border-box; }
html { font-family: {font}; font-size: 9pt; color: #1f2933;
  line-height: 1.45; }
h1, h2, h3 { font-weight: 700; color: #111827; margin: 0; }
h2 { font-size: 13pt; margin: 18pt 0 6pt; padding-bottom: 3pt; border-bottom: 1.5pt solid var(--accent);
  break-after: avoid; }
h3 { font-size: 10pt; margin: 10pt 0 4pt; break-after: avoid; }
p { margin: 0 0 5pt; }
.runhead { position: running(head); font-size: 7.5pt; color: {pagetext}; display: flex; justify-content: space-between;
  border-bottom: 0.5pt solid #d1d5db; padding-bottom: 3pt; width: 100%; }
.runhead span:last-child { float: right; }
.cover { background: {cover}; color: {oncover}; border-radius: 8pt; padding: 16pt 18pt;
  margin-bottom: 14pt; }
.cover .brand { display: flex; align-items: center; gap: 8pt; font-size: 9pt; opacity: .9; margin-bottom: 14pt; }
.cover .brand img { height: 22pt; max-width: 120pt; object-fit: contain; background: #fff; border-radius: 4pt;
  padding: 2pt; }
.cover .kicker { font-size: 8pt; letter-spacing: .08em; text-transform: uppercase; opacity: .85; }
.cover h1 { color: {oncover}; font-size: 20pt; line-height: 1.2; margin: 2pt 0 4pt; }
.cover .code { font-size: 10pt; opacity: .9; }
.facts { display: flex; flex-wrap: wrap; gap: 6pt; margin-bottom: 8pt; }
.fact { flex: 1 1 30%; border: 0.75pt solid #e5e7eb; border-radius: 6pt; padding: 5pt 7pt; }
.fact b { display: block; font-size: 7pt; text-transform: uppercase; letter-spacing: .06em; color: #6b7280;
  font-weight: 600; }
.kpis { display: flex; gap: 8pt; margin: 6pt 0 10pt; }
.kpi { flex: 1; border-radius: 6pt; padding: 8pt 10pt; background: var(--soft); }
.kpi .big { font-size: 20pt; font-weight: 700; color: var(--accent-ink); line-height: 1.1; }
.kpi .small { font-size: 8pt; color: #4b5563; }
.bar { height: 5pt; background: #e5e7eb; border-radius: 3pt; overflow: hidden; margin-top: 4pt; }
.bar i { display: block; height: 100%; background: var(--accent); }
.legend { display: flex; gap: 10pt; font-size: 8pt; color: #4b5563; margin-bottom: 6pt; }
.dot { display: inline-block; width: 7pt; height: 7pt; border-radius: 50%; margin-right: 3pt; vertical-align: -0.5pt; }
table { width: 100%; border-collapse: collapse; margin: 4pt 0 8pt; font-size: 8.3pt; }
thead { display: table-header-group; }
th { text-align: left; font-weight: 600; font-size: 7.3pt; text-transform: uppercase; letter-spacing: .04em;
  color: #4b5563; border-bottom: 1pt solid #9ca3af; padding: 3pt 4pt; }
td { border-bottom: 0.5pt solid #e5e7eb; padding: 3pt 4pt; vertical-align: top; }
tr { break-inside: avoid; }
td.num, th.num { text-align: right; white-space: nowrap; }
.mono { font-family: "DejaVu Sans Mono", "Liberation Mono", monospace; font-size: 8pt; }
.pill { display: inline-block; border-radius: 8pt; padding: 0 5pt; font-size: 7.3pt; font-weight: 600; color: #fff;
  white-space: nowrap; }
.muted { color: #6b7280; }
.note { font-size: 8pt; color: #6b7280; }
.text { white-space: pre-wrap; }
.box { border-left: 2.5pt solid var(--accent); background: var(--soft); padding: 6pt 9pt; border-radius: 0 6pt 6pt 0;
  margin: 4pt 0 8pt; }
ul.flat { margin: 2pt 0 6pt; padding-left: 12pt; }
ul.flat li { margin-bottom: 1.5pt; }
.task { break-inside: avoid; margin-bottom: 6pt; }
.task h3 { display: flex; justify-content: space-between; }
.task .who { font-weight: 400; color: #6b7280; font-size: 8pt; }
.check { font-family: "DejaVu Sans", sans-serif; width: 12pt; }
.ok { color: #0b7a55; }
.ko { color: #9ca3af; }
.warn { color: #b45309; font-weight: 600; font-size: 7.3pt; }
.sign { display: flex; gap: 12pt; margin-top: 8pt; break-inside: avoid; }
.sign > div { flex: 1; border: 0.75pt solid #d1d5db; border-radius: 6pt; padding: 7pt 9pt; min-height: 70pt; }
.sign b { display: block; margin-bottom: 4pt; }
.locked { display: inline-block; border: 1pt solid var(--accent); color: var(--accent-ink); border-radius: 4pt;
  padding: 1pt 6pt; font-size: 7.5pt; font-weight: 600; }
"""


def _hex(color: str) -> tuple[int, int, int]:
    c = color.lstrip("#")
    return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)


def _lum(color: str) -> float:
    def ch(v: int) -> float:
        s = v / 255
        return s / 12.92 if s <= 0.03928 else ((s + 0.055) / 1.055) ** 2.4

    r, g, b = _hex(color)
    return 0.2126 * ch(r) + 0.7152 * ch(g) + 0.0722 * ch(b)


def _mix(color: str, other: str, ratio: float) -> str:
    a, b = _hex(color), _hex(other)
    return "#" + "".join(f"{round(x * (1 - ratio) + y * ratio):02x}" for x, y in zip(a, b, strict=True))


def _ink(color: str) -> str:
    """Couleur d'accent assombrie jusqu'à être lisible sur fond blanc (contraste 4,5:1)."""
    ink = color
    for _ in range(20):
        if (1.05) / (_lum(ink) + 0.05) >= 4.5:
            return ink
        ink = _mix(ink, "#000000", 0.12)
    return ink


def zone(name: str | None) -> ZoneInfo | None:
    """Fuseau horaire demandé par le navigateur (Europe/Paris...), ou None s'il est inconnu."""
    if not name or len(name) > 64:
        return None
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        return None


_TZ: ContextVar[ZoneInfo | None] = ContextVar("report_tz", default=None)


def _date(value: str | None, lang: str, with_time: bool = True) -> str:
    if not value:
        return ""
    dt = datetime.fromisoformat(value)
    tz = _TZ.get()
    if tz is not None and dt.tzinfo is not None:
        dt = dt.astimezone(tz)
    if lang == "en":
        return dt.strftime("%d/%m/%Y %H:%M" if with_time else "%d/%m/%Y")
    return dt.strftime("%d/%m/%Y à %H:%M" if with_time else "%d/%m/%Y")


def render_html(
    data: dict[str, Any],
    *,
    app_name: str,
    accent: str,
    logo: str | None,
    statuses: dict[str, dict[str, str]],
    tz: ZoneInfo | None = None,
    only_pv: bool = False,
    look: Any = None,
) -> str:
    """Page HTML du rapport, prête pour WeasyPrint. Tout texte variable est échappé.

    Les heures sont écrites dans le fuseau tz (celui du navigateur), sinon en UTC.
    only_pv : seulement le procès-verbal de recette, à faire signer à part.
    """
    token = _TZ.set(tz or ZoneInfo("UTC"))
    try:
        return _render(data, app_name=app_name, accent=accent, logo=logo, statuses=statuses, only_pv=only_pv, look=look)
    finally:
        _TZ.reset(token)


def _render(
    data: dict[str, Any],
    *,
    app_name: str,
    accent: str,
    logo: str | None,
    statuses: dict[str, dict[str, str]],
    only_pv: bool = False,
    look: Any = None,
) -> str:
    from .exports.themes import presets, resolve

    look = look or resolve(presets()[0], accent)
    accent = look.accent
    lang = data["lang"]
    e = html.escape
    T = lambda key, **kw: e(tr(lang, key, **kw))  # noqa: E731
    p = data["project"]
    rep = data["report"]
    prog = data["progress"]

    def status_pill(s: str) -> str:
        st = statuses.get(s, {})
        color = st.get("color", "#6b7280")
        label = st.get("label", tr(lang, s))
        fg = "#ffffff" if _lum(color) < 0.4 else "#111827"
        return f'<span class="pill" style="background:{e(color)};color:{fg}">{e(label)}</span>'

    def text_block(value: str | None) -> str:
        return f'<div class="box text">{e(value)}</div>' if value and value.strip() else ""

    def window() -> str:
        a, b = p["window_start"], p["window_end"]
        if a and b:
            return f"{_date(a, lang)} → {_date(b, lang)}"
        return _date(a or b, lang) or "—"

    out: list[str] = []
    w = out.append
    footer = f"{app_name} · {p['code']} · {tr(lang, 'pv_title' if only_pv else 'title')}"
    css = (
        CSS.replace("{footer}", css_text(footer))
        .replace("{page}", tr(lang, "page"))
        .replace("{of}", tr(lang, "of"))
        .replace("{font}", look.font_css)
        .replace("{cover}", look.accent if look.style == "classique" else look.css_background(for_cover=True))
        .replace("{oncover}", look.text)
        .replace("{pagetext}", look.muted if look.plain else look.text_muted)
    ) + look.css_sheet().replace("section, .sheet", ".sheet")
    w(f'<!DOCTYPE html><html lang="{e(lang)}"><head><meta charset="utf-8"><title>{e(footer)}</title>')
    w(
        f"<style>:root{{--accent:{accent};--accent-ink:{look.accent_ink};"
        f"--soft:{_mix(accent, look.surface, 0.92)}}}{css}</style></head><body>"
    )
    w(f'<div class="runhead"><span>{e(app_name)} · {e(p["code"])} · {e(p["title"])}</span></div><div class="sheet">')

    # Couverture
    logo_html = f'<img src="{e(logo)}" alt="">' if logo else ""
    w('<div class="cover">')
    w(f'<div class="brand">{logo_html}<span>{e(app_name)}</span></div>')
    w(f'<div class="kicker">{T("pv_title" if only_pv else "title")}</div><h1>{e(p["title"])}</h1>')
    w(f'<div class="code">{e(p["code"])} · {e(p["kind_label"])}</div></div>')
    if rep["locked"]:
        w(f'<p><span class="locked">{T("locked")}</span></p>')
    w('<div class="facts">')
    w(f'<div class="fact"><b>{T("status")}</b>{status_pill(p["status"])}</div>')
    w(f'<div class="fact"><b>{T("window")}</b>{e(window())}</div>')
    w(f'<div class="fact"><b>{T("rollback")}</b>{e(_date(p["rollback_deadline"], lang) or "—")}</div>')
    w(f'<div class="fact"><b>{T("lead")}</b>{e(", ".join(p["leads"]) or "—")}</div>')
    w("</div>")
    zone_name = str(_TZ.get() or "UTC")
    gen = "pv_generated" if only_pv else "generated"
    w(f'<p class="note">{T(gen, date=_date(data["generated_at"], lang))} ({T("times", zone=zone_name)})</p>')

    if only_pv:
        render_pv(w, data, T, e, lang, heading=False)
        w(f"<h2>{T('signatures')}</h2><div class='sign'>")
        w(f"<div><b>{T('client')}</b>{e(rep['signed_by_client'] or '')}</div>")
        w(f"<div><b>{T('provider')}</b>{e(', '.join(p['leads']))}</div>")
        w("</div></div></body></html>")
        return "".join(out)

    # Avancement
    w(f"<h2>{T('progress')}</h2>")
    w('<div class="kpis">')
    w(
        f'<div class="kpi"><div class="big">{prog["percent"]} %</div><div class="small">{prog["done"]} / '
        f'{prog["tasks"]} {T("tasks_done")}</div><div class="bar"><i style="width:{prog["percent"]}%"></i></div></div>'
    )
    w(
        f'<div class="kpi"><div class="big">{prog["items_percent"]} %</div><div class="small">{prog["items_done"]} / '
        f"{prog['items']} {T('items_done')}</div>"
        f'<div class="bar"><i style="width:{prog["items_percent"]}%"></i></div></div>'
    )
    w("</div>")
    w('<div class="legend">')
    for s, count in prog["by_status"].items():
        color = statuses.get(s, {}).get("color", "#6b7280")
        label = statuses.get(s, {}).get("label", tr(lang, s))
        w(f'<span><span class="dot" style="background:{e(color)}"></span>{e(label)} : {count}</span>')
    w("</div>")
    if prog["phases"]:
        w(f"<h3>{T('by_phase')}</h3><table><thead><tr>")
        w(f'<th>{T("phase")}</th><th>{T("status")}</th><th class="num">{T("tasks")}</th>')
        w(f'<th class="num">{T("done")}</th><th class="num">{T("blocked")}</th><th style="width:28%"></th>')
        w("</tr></thead><tbody>")
        for ph in prog["phases"]:
            w(
                f"<tr><td>{e(ph['title'])}</td><td>{status_pill(ph['status'])}</td>"
                f'<td class="num">{ph["tasks"]}</td><td class="num">{ph["done"]}</td>'
                f'<td class="num">{ph["blocked"]}</td>'
                f'<td><div class="bar"><i style="width:{ph["percent"]}%"></i></div></td></tr>'
            )
        w("</tbody></table>")

    if data.get("costs"):
        render_costs(w, data["costs"], T, e, lang)

    if rep["summary"]:
        w(f"<h2>{T('summary')}</h2>{text_block(rep['summary'])}")

    # Écarts
    dev = data["deviations"]
    w(f"<h2>{T('deviations')}</h2>")
    any_dev = False
    if rep["deviations"] and rep["deviations"].strip():
        any_dev = True
        w(f"<h3>{T('deviations_noted')}</h3>{text_block(rep['deviations'])}")

    def simple_list(key: str, values: list[str]) -> None:
        nonlocal any_dev
        if values:
            any_dev = True
            w(f"<h3>{T(key)}</h3><ul class='flat'>" + "".join(f"<li>{e(v)}</li>" for v in values) + "</ul>")

    simple_list("auto_blocked", dev["blocked"])
    simple_list("auto_late", [f"{d['title']} ({_date(d['due_at'], lang)})" for d in dev["late"]])
    simple_list("auto_keypoints", dev["keypoints"])
    simple_list("auto_blocking_items", [f"{d['task']} : {d['label']}" for d in dev["blocking_items"]])
    simple_list("auto_rollback", dev["rollback"])
    if data["incidents"]:
        any_dev = True
        w(f"<h3>{T('incidents')}</h3><table><thead><tr><th>{T('severity')}</th><th>{T('description')}</th>")
        w(f"<th>{T('resolution')}</th><th>{T('opened')}</th><th>{T('closed')}</th></tr></thead><tbody>")
        for i in data["incidents"]:
            task = f'<div class="note">{e(i["task"])}</div>' if i["task"] else ""
            w(
                f"<tr><td>{T(i['severity'])}</td><td class='text'>{e(i['description'])}{task}</td>"
                f"<td class='text'>{e(i['resolution'] or '')}</td><td>{e(_date(i['opened_at'], lang))}</td>"
                f"<td>{e(_date(i['closed_at'], lang) or tr(lang, 'open'))}</td></tr>"
            )
        w("</tbody></table>")
    if not any_dev:
        w(f"<p class='muted'>{T('deviations_none')}</p>")

    if rep["recommendations"]:
        w(f"<h2>{T('recommendations')}</h2>{text_block(rep['recommendations'])}")

    # Check-lists
    w(f"<h2>{T('checklists')}</h2>")
    if not data["checklists"]:
        w(f"<p class='muted'>{T('checklists_none')}</p>")
    for task in data["checklists"]:
        people = f'<span class="who">{e(", ".join(task["assignees"]))}</span>' if task["assignees"] else ""
        w(f'<div class="task"><h3><span>{e(task["task"])} {status_pill(task["status"])}</span>{people}</h3>')
        w(f"<table><thead><tr><th></th><th>{T('item')}</th><th>{T('checked_by')}</th>")
        w(f"<th>{T('checked_at')}</th></tr></thead><tbody>")
        for it in task["items"]:
            mark = '<span class="ok">✔</span>' if it["is_done"] else '<span class="ko">○</span>'
            blocking = f' <span class="warn">{T("blocking")}</span>' if it["is_blocking"] else ""
            by = e(it["done_by"] or tr(lang, "not_recorded" if it["is_done"] else "not_done"))
            w(
                f'<tr><td class="check">{mark}</td><td>{e(it["label"])}{blocking}</td>'
                f'<td class="{"" if it["is_done"] else "muted"}">{by}</td>'
                f"<td>{e(_date(it['done_at'], lang))}</td></tr>"
            )
        w("</tbody></table></div>")

    # Plan d'adressage
    adr = data["addressing"]
    w(f"<h2>{T('addressing')}</h2>")
    if not adr["plans"] and not adr["mappings"]:
        w(f"<p class='muted'>{T('addressing_none')}</p>")
    if adr["plans"]:
        w(f"<table><thead><tr><th>{T('network')}</th><th>{T('old_net')}</th><th>{T('new_net')}</th>")
        w(f"<th>{T('vlan')}</th><th>{T('gateway')}</th></tr></thead><tbody>")
        for pl in adr["plans"]:
            vlan = " → ".join(str(v) for v in (pl["old_vlan"], pl["new_vlan"]) if v) or ""
            w(
                f"<tr><td>{e(pl['label'])}</td><td class='mono'>{e(pl['old_cidr'] or '—')}</td>"
                f"<td class='mono'>{e(pl['new_cidr'])}</td><td class='mono'>{e(vlan)}</td>"
                f"<td class='mono'>{e(pl['new_gateway'] or '')}</td></tr>"
            )
        w("</tbody></table>")
    if adr["mappings"]:
        w(f"<table><thead><tr><th>{T('equipment')}</th><th>{T('network')}</th><th>{T('old_ip')}</th>")
        w(f"<th>{T('new_ip')}</th><th>{T('status')}</th><th>{T('switched')}</th></tr></thead><tbody>")
        for m in adr["mappings"]:
            by = f'<div class="note">{e(m["switched_by"])}</div>' if m["switched_by"] else ""
            w(
                f"<tr><td>{e(m['hostname'])}</td><td>{e(m['plan'])}</td><td class='mono'>{e(m['old_ip'] or '—')}</td>"
                f"<td class='mono'>{e(m['new_ip'])}</td><td>{T('ip_' + m['status'])}</td>"
                f"<td>{e(_date(m['switched_at'], lang))}{by}</td></tr>"
            )
        w("</tbody></table>")

    # Journal
    j = data["journal"]
    w(f"<h2>{T('journal')}</h2>")
    if not j["entries"]:
        w(f"<p class='muted'>{T('journal_none')}</p>")
    else:
        if j["total"] > len(j["entries"]):
            w(f"<p class='note'>{T('journal_cut', total=j['total'], kept=len(j['entries']))}</p>")
        w(f"<table><thead><tr><th style='width:22%'>{T('when')}</th><th style='width:20%'>{T('who')}</th>")
        w(f"<th>{T('what')}</th></tr></thead><tbody>")
        for entry in j["entries"]:
            what = e(entry["action"])
            if entry["target"]:
                what += f" · <b>{e(entry['target'])}</b>"
            if entry["detail"]:
                what += f" <span class='muted'>({e(entry['detail'])})</span>"
            w(f"<tr><td>{e(_date(entry['at'], lang))}</td><td>{e(entry['who'])}</td><td>{what}</td></tr>")
        w("</tbody></table>")

    if not only_pv:
        render_pv(w, data, T, e, lang)
    # Validation
    w(f"<h2>{T('signatures')}</h2><div class='sign'>")
    signed = rep["signed_by_client"] or ""
    when = T("signed_on", date=_date(rep["signed_at"], lang)) if rep["signed_at"] else ""
    w(f"<div><b>{T('client')}</b>{e(signed)}<div class='note'>{when}</div></div>")
    w(f"<div><b>{T('provider')}</b>{e(', '.join(p['leads']))}</div>")
    w("</div></div></body></html>")
    return "".join(out)


ACC_COLORS = {"a_recetter": "#b45309", "valide": "#0b7a55", "reserves": "#a16207", "refuse": "#b91c1c"}


def render_costs(w, c: dict[str, Any], T, e, lang: str) -> None:
    """Partie « Coûts » (module facultatif), seulement si le lecteur a le droit de voir les montants."""
    from .costs import fmt

    cur = c["currency"]
    t = c["totals"]

    def m(v: float | None) -> str:
        return e(fmt(v, cur, lang))

    w(f"<h2>{T('costs')}</h2>")
    w('<div class="kpis">')
    if t["budget"] is not None:
        pct = t["consumed_pct"] or 0
        w(
            f'<div class="kpi"><div class="big">{m(t["actual"])}</div><div class="small">{pct} % {T("consumed")}'
            f" ({T('budget')} {m(t['budget'])})</div>"
            f'<div class="bar"><i style="width:{min(pct, 100)}%"></i></div></div>'
        )
    else:
        w(f'<div class="kpi"><div class="big">{m(t["actual"])}</div><div class="small">{T("no_budget")}</div></div>')
    w(
        f'<div class="kpi"><div class="big">{m(t["forecast"])}</div><div class="small">{T("forecast")} · '
        f"{T('cost_state_' + t['state'])}</div></div>"
    )
    w("</div>")
    w(f'<table><thead><tr><th></th><th class="num">{T("planned_cost")}</th><th class="num">{T("actual_cost")}</th>')
    w("</tr></thead><tbody>")
    w(f'<tr><td>{T("fixed_costs")}</td><td class="num">{m(t["fixed_planned"])}</td>')
    w(f'<td class="num">{m(t["fixed_actual"])}</td></tr>')
    w(f'<tr><td>{T("labour")}</td><td class="num">{m(t["labour_planned"])}</td>')
    w(f'<td class="num">{m(t["labour_actual"])}</td></tr>')
    w(
        f"<tr><td><strong>{T('variance')}</strong></td><td></td>"
        f'<td class="num"><strong>{m(t["variance"])}</strong></td></tr>'
    )
    if t["remaining"] is not None:
        w(f'<tr><td>{T("remaining")}</td><td></td><td class="num">{m(t["remaining"])}</td></tr>')
    w("</tbody></table>")
    if c["phases"]:
        w(f"<h3>{T('costs')} · {T('phase')}</h3><table><thead><tr><th>{T('phase')}</th>")
        w(f'<th class="num">{T("planned_cost")}</th><th class="num">{T("actual_cost")}</th>')
        w(f'<th class="num">{T("forecast")}</th><th class="num">{T("variance")}</th></tr></thead><tbody>')
        for ph in c["phases"]:
            w(
                f"<tr><td>{e(ph['title'])}</td><td class='num'>{m(ph['planned'])}</td>"
                f"<td class='num'>{m(ph['actual'])}</td><td class='num'>{m(ph['forecast'])}</td>"
                f"<td class='num'>{m(ph['variance'])}</td></tr>"
            )
        w("</tbody></table>")
    if c["people"]:
        w(f"<h3>{T('by_person_cost')}</h3><table><thead><tr><th>{T('person')}</th>")
        w(f'<th class="num">{T("hours_planned")}</th><th class="num">{T("hours_actual")}</th>')
        w(f'<th class="num">{T("planned_cost")}</th><th class="num">{T("actual_cost")}</th></tr></thead><tbody>')
        for p in c["people"]:
            w(
                f"<tr><td>{e(p['name'])}</td><td class='num'>{p['hours_planned']:g}</td>"
                f"<td class='num'>{p['hours_actual']:g}</td><td class='num'>{m(p['planned'])}</td>"
                f"<td class='num'>{m(p['actual'])}</td></tr>"
            )
        w("</tbody></table>")
    if c["missing_rates"]:
        w(f"<p class='warn'>{T('missing_rates', names=', '.join(c['missing_rates']))}</p>")


def render_pv(w, data: dict[str, Any], T, e, lang: str, heading: bool = True) -> None:
    """Section « Procès-verbal de recette » : une fiche par élément recetté."""
    pv = data.get("acceptance") or {"items": [], "counts": {}, "reserves_open": 0}
    if heading:
        w(f"<h2>{T('pv')}</h2>")
    if not pv["items"]:
        w(f"<p class='muted'>{T('pv_none')}</p>")
        return
    w(f"<p class='note'>{T('pv_counts', **pv['counts'])}")
    if pv["reserves_open"]:
        w(f" · <span class='warn'>{T('pv_reserves_open', n=pv['reserves_open'])}</span>")
    w("</p>")
    for it in pv["items"]:
        color = ACC_COLORS.get(it["state"], "#6b7280")
        pill = f'<span class="pill" style="background:{color};color:#fff">{T("acc_" + it["state"])}</span>'
        scope = e(it["scope"]) if it["scope"] else T("pv_whole")
        rnd = f' <span class="note">{T("pv_round", n=it["round"])}</span>' if it["round"] > 1 else ""
        w(f'<div class="task"><h3><span>{T("acc_" + it["kind"])} · {scope} {pill}{rnd}</span></h3>')
        lines = []
        if it["requested_at"]:
            who = it["requested_by"] or tr(lang, "unknown")
            lines.append(T("pv_requested", who=who, date=_date(it["requested_at"], lang)))
        validators = ", ".join(it["validators"]) or tr(lang, "pv_validators_default")
        lines.append(f"{T('pv_validators')} : {e(validators)}")
        if it["decided_at"]:
            who = it["decided_by"] or tr(lang, "unknown")
            lines.append(T("pv_decided", who=who, date=_date(it["decided_at"], lang)))
        w("<p class='note'>" + "<br>".join(lines) + "</p>")
        if it["request_note"]:
            w(f'<div class="box text"><b>{T("pv_note")} : </b>{e(it["request_note"])}</div>')
        if it["decision_comment"]:
            w(f'<div class="box text"><b>{T("pv_comment")} : </b>{e(it["decision_comment"])}</div>')
        if it["reserves"]:
            w(f"<table><thead><tr><th></th><th>{T('pv_reserve')}</th><th>{T('pv_severity')}</th>")
            w(f"<th>{T('pv_due')}</th><th>{T('pv_lifted')}</th></tr></thead><tbody>")
            for r in it["reserves"]:
                done = r["lifted_at"] is not None
                mark = '<span class="ok">✔</span>' if done else '<span class="ko">○</span>'
                lifted = (
                    f"{e(_date(r['lifted_at'], lang))}<div class='note'>{e(r['lifted_by'] or '')}</div>"
                    if done
                    else f"<span class='warn'>{T('pv_open')}</span>"
                )
                comment = f"<div class='note'>{e(r['lift_comment'])}</div>" if r["lift_comment"] else ""
                w(
                    f'<tr><td class="check">{mark}</td><td>{e(r["label"])}{comment}</td>'
                    f"<td>{T('acc_' + r['severity'])}</td><td>{e(_date(r['due_at'], lang, False))}</td>"
                    f"<td>{lifted}</td></tr>"
                )
            w("</tbody></table>")
        w("</div>")


def _refuse_non_data(url: str) -> None:
    if not url.startswith("data:"):
        raise ValueError("ressource extérieure refusée")


def _only_data_urls(url: str, timeout: int = 10, ssl_context=None):
    """Seules les images intégrées (data:) sont chargées ; aucun accès réseau ni fichier."""
    _refuse_non_data(url)
    fetcher = _data_url_fetcher()
    if fetcher is _only_data_urls:  # WeasyPrint < 68 : l'ancienne fonction suffit
        from weasyprint.urls import default_url_fetcher

        return default_url_fetcher(url, timeout=timeout, ssl_context=ssl_context)
    return fetcher.fetch(url)


def _data_url_fetcher():
    """Le chargeur à donner à WeasyPrint, qui n'accepte que les URL data:.

    Depuis la version 68, WeasyPrint attend un objet URLFetcher (la 70 lit son
    attribut _fail_on_errors et n'a plus default_url_fetcher). Avant, une simple
    fonction suffisait. Les deux cas sont couverts, avec le même filtre.
    """
    try:
        from weasyprint.urls import URLFetcher
    except ImportError:
        return _only_data_urls

    class DataOnlyFetcher(URLFetcher):
        def fetch(self, url, headers=None):
            _refuse_non_data(url)
            return super().fetch(url, headers)

    # Double verrou : notre filtre, plus la liste de protocoles de WeasyPrint.
    # Pas de redirection, et une ressource refusée ne bloque pas le rendu.
    return DataOnlyFetcher(allowed_protocols={"data"}, allow_redirects=False, fail_on_errors=False)


def render_pdf(page: str) -> bytes:
    """Transforme la page HTML en PDF. Appel bloquant : à lancer hors de la boucle asyncio."""
    from weasyprint import HTML

    # Un chargeur neuf par rendu : l'objet garde un petit état entre deux appels.
    return HTML(string=page, url_fetcher=_data_url_fetcher()).write_pdf()


async def settings_for_pdf(db: AsyncSession, lang: str, export_theme: Any = None) -> dict[str, Any]:
    """Nom, logo, couleur, libellés d'états et thème d'export définis dans la Personnalisation.

    export_theme : clé d'un thème d'export, ou un thème ajusté ; absent = le thème par défaut.
    """
    from .exports.choice import resolve_choice

    branding = await custom.load(db, "branding")
    statuses = await custom.load(db, "statuses")
    styles = {}
    for key in ("a_faire", "en_cours", "termine", "bloque"):
        st = getattr(statuses, key)
        label = (st.label_en or kinds.en(st.label)) if lang == "en" else st.label
        styles[key] = {"label": label, "color": st.color}
    if isinstance(export_theme, str) or export_theme is None:
        look = (await resolve_choice(db, theme=export_theme)).look
    else:
        look = (await resolve_choice(db, custom_theme=export_theme)).look
    return {
        "app_name": branding.app_name,
        "accent": look.accent,
        "logo": branding.logo,
        "statuses": styles,
        "look": look,
    }
