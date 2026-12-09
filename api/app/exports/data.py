"""Données des exports de pilotage : une ligne par tâche et les synthèses qui en découlent.

gather() lit l'intervention une seule fois et rend un Dataset : les lignes dans l'ordre de la
carte (ou dans l'ordre de la vue qui exporte), l'avancement calculé comme dans l'interface
(même règles que web/src/progress.ts), la chronologie prévue, le réalisé, et les regroupements
par phase, intervenant, équipe, statut et priorité. Les formats (xlsx, pdf, pptx, csv) ne font
que mettre ces données en forme.

Quand la vue envoie la liste des tâches affichées, seules celles-là sont reprises, dans le même
ordre : un export respecte les filtres de l'écran. Les synthèses portent alors sur ces tâches.
"""

import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import acceptance as acceptance_rules
from .. import custom, kinds, report, schedule
from ..models import (
    Acceptance,
    ChecklistItem,
    NodeDependency,
    NodeKind,
    NodeLive,
    NodeStatus,
    PlanNode,
    Project,
    ProjectEntry,
    ProjectMember,
    ProjectRole,
    Team,
    User,
)
from .text import tr
from .themes import ExportTheme, Look, resolve

STATUSES = ("a_faire", "en_cours", "termine", "bloque")
PRIORITIES = ("must", "should", "could", "wont")
PRIORITY_COLORS = {"must": "#dc2626", "should": "#ea580c", "could": "#2563eb", "wont": "#9ca3af"}
RISK_COLORS = ("#16a34a", "#eab308", "#f97316", "#dc2626")

# Colonnes proposées. L'ordre est celui du classeur quand la vue n'en impose pas.
COLUMNS: tuple[str, ...] = (
    "n",
    "wbs",
    "title",
    "kind",
    "phase",
    "parent",
    "status",
    "pct",
    "priority",
    "key",
    "assignees",
    "lead",
    "teams",
    "start",
    "end",
    "duration",
    "elapsed",
    "actual_start",
    "actual_end",
    "due",
    "late_days",
    "checklist",
    "blocking",
    "slack",
    "critical",
    "acceptance",
    "no_return",
    "weight",
    "color",
    "description",
)
DEFAULT_COLUMNS: tuple[str, ...] = (
    "n",
    "wbs",
    "title",
    "kind",
    "phase",
    "status",
    "pct",
    "priority",
    "assignees",
    "teams",
    "start",
    "end",
    "duration",
    "due",
    "late_days",
    "checklist",
    "critical",
    "acceptance",
)
# Colonnes toujours présentes dans le classeur (les synthèses s'appuient dessus).
BOOK_COLUMNS: tuple[str, ...] = (
    "n",
    "wbs",
    "title",
    "kind",
    "phase",
    "status",
    "pct",
    "priority",
    "assignees",
    "teams",
    "duration",
    "due",
    "late_days",
)


@dataclass
class Row:
    node: PlanNode
    n: int
    wbs: str
    depth: int
    leaf: bool
    phase: str | None
    parent: str | None
    ratio: float
    pct: int
    state: str
    assignees: list[str]
    lead: str | None
    teams: list[str]
    start: datetime | None = None
    end: datetime | None = None
    duration_min: int | None = None
    slack_min: int | None = None
    critical: bool = False
    actual_start: datetime | None = None
    actual_end: datetime | None = None
    elapsed_min: int | None = None
    late_days: float | None = None
    items_done: int = 0
    items_total: int = 0
    blocking_open: int = 0
    # Recette de la tâche : {"state", "round", "reserves_open", "reserves_total"} ou None
    acceptance: dict[str, Any] | None = None
    # Couleur de repérage : celle de la tâche, ou à défaut celle du parent le plus proche qui en a une
    color: str | None = None
    # La couleur vient de la tâche elle-même (et non d'un parent)
    own_color: bool = False
    phase_color: str | None = None

    @property
    def id(self) -> uuid.UUID:
        return self.node.id

    @property
    def title(self) -> str:
        return self.node.title

    @property
    def status(self) -> str:
        return self.node.status.value

    @property
    def kind(self) -> str:
        return self.node.kind.value

    @property
    def priority(self) -> str | None:
        m = self.node.moscow
        return m if m in PRIORITIES else None

    @property
    def due(self) -> datetime | None:
        return schedule.aware(self.node.due_at)

    @property
    def late(self) -> bool:
        return self.late_days is not None and self.late_days > 0


@dataclass
class Group:
    """Une ligne de synthèse : un regroupement de tâches feuilles."""

    key: str
    label: str
    color: str | None = None
    by_status: dict[str, int] = field(default_factory=lambda: dict.fromkeys(STATUSES, 0))
    tasks: int = 0
    late: int = 0
    minutes: int = 0
    pct: int = 0
    start: datetime | None = None
    end: datetime | None = None

    @property
    def done(self) -> int:
        return self.by_status["termine"]

    @property
    def done_pct(self) -> int:
        return round(100 * self.done / self.tasks) if self.tasks else 0


@dataclass
class Dataset:
    lang: str
    tz: ZoneInfo
    now: datetime
    project: Project
    kind_label: str
    leads: list[str]
    view: str | None
    columns: list[str]
    rows: list[Row]
    total_nodes: int
    filtered: bool
    statuses: dict[str, dict[str, str]]
    app_name: str
    accent: str
    logo: str | None
    sched: dict[str, Any]
    kpi: dict[str, Any] = field(default_factory=dict)
    by_phase: list[Group] = field(default_factory=list)
    by_person: list[Group] = field(default_factory=list)
    by_team: list[Group] = field(default_factory=list)
    cross: dict[str, dict[str, int]] = field(default_factory=dict)
    alerts: list[tuple[Row, list[str]]] = field(default_factory=list)
    milestones: list[Row] = field(default_factory=list)
    load: dict[str, dict[date, float]] = field(default_factory=dict)
    risks: list[dict[str, Any]] = field(default_factory=list)
    checklists: list[dict[str, Any]] = field(default_factory=list)
    links: list[tuple[uuid.UUID, uuid.UUID, str]] = field(default_factory=list)
    # Procès-verbal de recette (même forme que dans le rapport : items, counts, reserves_open)
    acceptance: dict[str, Any] = field(default_factory=lambda: {"items": [], "counts": {}, "reserves_open": 0})
    all_nodes: list[PlanNode] = field(default_factory=list)
    # Thème de présentation résolu (couleurs de fond, accent, police, contrastes vérifiés)
    look: Look | None = None
    # Modèle PowerPoint de société retenu (exports/templates.TemplateUse), pour la présentation
    template: Any = None
    # Module Coûts (costs.report_block avec le détail par tâche) ; None : module coupé ou montants non visibles
    costs: dict[str, Any] | None = None

    def t(self, key: str, **kw: Any) -> str:
        return tr(self.lang, key, **kw)

    def status_label(self, s: str) -> str:
        return self.statuses.get(s, {}).get("label") or s

    def status_color(self, s: str) -> str:
        return self.statuses.get(s, {}).get("color") or "#6b7280"

    def acceptance_label(self, acc: dict[str, Any] | None) -> str:
        if not acc:
            return ""
        label = self.t("acc_" + acc["state"])
        if acc.get("reserves_open"):
            label += f" ({self.t('acc_open', n=acc['reserves_open'])})"
        return label

    def priority_label(self, p: str | None) -> str:
        return self.t(p) if p else self.t("t_none_priority")

    def local(self, dt: datetime | None) -> datetime | None:
        """Date dans le fuseau de l'utilisateur, sans fuseau (Excel n'en connaît pas)."""
        dt = schedule.aware(dt)
        return dt.astimezone(self.tz).replace(tzinfo=None) if dt else None

    def fmt(self, dt: datetime | None, with_time: bool = True) -> str:
        v = self.local(dt)
        if v is None:
            return ""
        return v.strftime("%d/%m/%Y %H:%M" if with_time else "%d/%m/%Y")

    @property
    def leaves(self) -> list[Row]:
        return [r for r in self.rows if r.leaf]

    @property
    def zone_name(self) -> str:
        return str(self.tz)

    def scope_text(self) -> str:
        if not self.filtered:
            return self.t("scope_all")
        view = self.t(f"v_{self.view}") if self.view else ""
        return self.t("scope_view", view=view, n=len(self.rows), total=self.total_nodes)


# --- Avancement (mêmes règles que web/src/progress.ts) ------------------------------------


def progress(nodes: list[PlanNode]) -> dict[uuid.UUID, tuple[float, str]]:
    ids = {n.id for n in nodes}
    kids: dict[uuid.UUID | None, list[PlanNode]] = defaultdict(list)
    for n in nodes:
        kids[n.parent_id if n.parent_id in ids else None].append(n)
    out: dict[uuid.UUID, tuple[float, str]] = {}
    visiting: set[uuid.UUID] = set()

    def own(n: PlanNode, done: int, total: int) -> float:
        if total:
            return done / total
        return 0.5 if n.status == NodeStatus.en_cours else 0.0

    def visit(n: PlanNode) -> float:
        if n.id in out:
            return out[n.id][0]
        if n.id in visiting:
            return 0.0
        visiting.add(n.id)
        children = [(k, visit(k)) for k in kids.get(n.id, [])]
        done = sum(1 for c in n.checklist if c.is_done)
        total = len(n.checklist)
        if n.status == NodeStatus.termine:
            ratio = 1.0
        elif children:
            s = w = 0.0
            for k, r in children:
                kw = k.weight if k.weight is not None and k.weight >= 0 else 1
                s += kw * r
                w += kw
            if total:
                s += done / total
                w += 1
            ratio = s / w if w else own(n, done, total)
        else:
            ratio = own(n, done, total)
        state = n.status.value
        if state not in ("bloque", "termine"):
            state = "termine" if ratio >= 1 else "en_cours" if ratio > 0 else state
        visiting.discard(n.id)
        out[n.id] = (ratio, state)
        return ratio

    for n in nodes:
        visit(n)
    return out


def to_pct(ratio: float) -> int:
    if ratio <= 0:
        return 0
    if ratio >= 1:
        return 100
    return min(99, max(1, round(ratio * 100)))


def _parse(value: Any) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return schedule.aware(value)
    return schedule.aware(datetime.fromisoformat(str(value)))


# --- Collecte ----------------------------------------------------------------------------


async def gather(
    db: AsyncSession,
    project: Project,
    *,
    lang: str = "fr",
    tz: ZoneInfo | None = None,
    view: str | None = None,
    ids: list[uuid.UUID] | None = None,
    columns: list[str] | None = None,
    now: datetime | None = None,
    export_theme: str | ExportTheme | None = None,
) -> Dataset:
    pid = project.id
    now = schedule.aware(now) or datetime.now(UTC)
    tz = tz or ZoneInfo("UTC")
    nodes = list((await db.execute(select(PlanNode).where(PlanNode.project_id == pid))).scalars().all())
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
    lives = {
        r.node_id: r
        for r in (await db.execute(select(NodeLive).where(NodeLive.node_id.in_(list(by_id) or [uuid.uuid4()]))))
        .scalars()
        .all()
    }

    # Noms des personnes et des équipes
    people_ids = {a.user_id for n in nodes for a in n.assignees}
    people_ids |= {c.done_by for n in nodes for c in n.checklist if c.done_by}
    leads_q = select(ProjectMember.user_id).where(
        ProjectMember.project_id == pid, ProjectMember.role == ProjectRole.chef_projet
    )
    lead_ids = list((await db.execute(leads_q)).scalars())
    people_ids |= set(lead_ids)
    acceptances = list((await db.execute(select(Acceptance).where(Acceptance.project_id == pid))).scalars())
    for a in acceptances:
        people_ids |= {u for u in (a.requested_by, a.decided_by) if u} | acceptance_rules.designated(a)
        people_ids |= {u for r in a.reserves for u in (r.created_by, r.lifted_by) if u}
    names: dict[uuid.UUID, str] = {}
    if people_ids:
        for u in (await db.execute(select(User).where(User.id.in_(people_ids)))).scalars():
            names[u.id] = u.display_name
    team_ids = {t.team_id for n in nodes for t in n.teams}
    teams: dict[uuid.UUID, Team] = {}
    if team_ids:
        teams = {t.id: t for t in (await db.execute(select(Team).where(Team.id.in_(team_ids)))).scalars()}

    # Ordre de la carte, numérotation WBS
    children: dict[uuid.UUID | None, list[PlanNode]] = defaultdict(list)
    for n in nodes:
        children[n.parent_id if n.parent_id in by_id else None].append(n)
    for k in children.values():
        k.sort(key=lambda n: (n.position, n.title))
    ordered: list[tuple[PlanNode, int, str]] = []

    def walk(parent: uuid.UUID | None, depth: int, prefix: str) -> None:
        for i, n in enumerate(children.get(parent, []), start=1):
            code = f"{prefix}{i}"
            ordered.append((n, depth, code))
            walk(n.id, depth + 1, code + ".")

    walk(None, 0, "")

    # Phase de rattachement : la phase la plus proche au-dessus (ou soi-même), sinon le premier niveau utile.
    tops = children.get(None, [])
    while len(tops) == 1 and len(children.get(tops[0].id, [])) >= 2:
        tops = children[tops[0].id]
    top_ids = {n.id for n in tops}

    def phase_of(n: PlanNode) -> PlanNode | None:
        cur: PlanNode | None = n
        fallback = None
        while cur is not None:
            if cur.kind == NodeKind.phase:
                return cur
            if cur.id in top_ids:
                fallback = cur
            cur = by_id.get(cur.parent_id) if cur.parent_id else None
        return fallback

    prog = progress(nodes)

    # Écoulé réel : de la prise en main à la fin (ou maintenant), une tâche maître couvre ses sous-tâches.
    span: dict[uuid.UUID, tuple[datetime, datetime] | None] = {}

    def spans(n: PlanNode) -> tuple[datetime, datetime] | None:
        if n.id in span:
            return span[n.id]
        span[n.id] = None
        parts = []
        live = lives.get(n.id)
        if live and live.started_at:
            parts.append((schedule.aware(live.started_at), schedule.aware(live.finished_at) or now))
        for k in children.get(n.id, []):
            s = spans(k)
            if s:
                parts.append(s)
        v = (min(p[0] for p in parts), max(p[1] for p in parts)) if parts else None
        span[n.id] = v
        return v

    def color_of(n: PlanNode) -> str | None:
        cur: PlanNode | None = n
        for _ in range(64):
            if cur is None:
                return None
            if cur.color:
                return cur.color
            cur = by_id.get(cur.parent_id) if cur.parent_id else None
        return None

    rows: list[Row] = []
    for i, (n, depth, code) in enumerate(ordered, start=1):
        ratio, state = prog.get(n.id, (0.0, n.status.value))
        ph = phase_of(n)
        it = plan.get(n.id, {})
        live = lives.get(n.id)
        due = schedule.aware(n.due_at)
        late_days = None
        if due is not None and n.status != NodeStatus.termine:
            late_days = round((now - due).total_seconds() / 86400, 1)
        sp = spans(n)
        lead = next((names.get(a.user_id) for a in n.assignees if a.is_lead), None)
        rows.append(
            Row(
                node=n,
                n=i,
                wbs=code,
                depth=depth,
                leaf=not children.get(n.id),
                phase=ph.title if ph is not None else None,
                parent=by_id[n.parent_id].title if n.parent_id in by_id else None,
                ratio=ratio,
                pct=to_pct(ratio),
                state=state,
                assignees=[names[a.user_id] for a in n.assignees if a.user_id in names],
                lead=lead,
                teams=sorted(teams[t.team_id].name for t in n.teams if t.team_id in teams),
                start=_parse(it.get("start")),
                end=_parse(it.get("end")),
                duration_min=it.get("duration_min"),
                slack_min=it.get("slack_min"),
                critical=bool(it.get("critical")),
                actual_start=schedule.aware(live.started_at) if live else None,
                actual_end=schedule.aware(live.finished_at) if live else None,
                elapsed_min=round((sp[1] - sp[0]).total_seconds() / 60) if sp and sp[1] >= sp[0] else None,
                late_days=late_days,
                items_done=sum(1 for c in n.checklist if c.is_done),
                items_total=len(n.checklist),
                blocking_open=sum(1 for c in n.checklist if c.is_blocking and not c.is_done),
                acceptance=acceptance_rules.brief(n.acceptance),
                color=color_of(n),
                own_color=bool(n.color),
                phase_color=color_of(ph) if ph is not None else None,
            )
        )

    # Tâches maîtres : leur durée prévue couvre leurs sous-tâches.
    row_by_id = {r.id: r for r in rows}
    for r in reversed(rows):
        if not r.leaf:
            kids = [row_by_id[k.id] for k in children.get(r.id, []) if k.id in row_by_id]
            starts = [k.start for k in kids if k.start] + ([r.start] if r.start else [])
            ends = [k.end for k in kids if k.end] + ([r.end] if r.end else [])
            if starts and ends:
                r.start, r.end = min(starts), max(ends)
            r.duration_min = sum(k.duration_min or 0 for k in kids)

    total_nodes = len(rows)
    filtered = False
    if ids is not None:
        keep = [row_by_id[i] for i in dict.fromkeys(ids) if i in row_by_id]
        filtered = len(keep) != len(rows) or any(a.id != b.id for a, b in zip(keep, rows, strict=False))
        filtered = filtered or view is not None
        rows = keep

    cols = [c for c in dict.fromkeys(columns or []) if c in COLUMNS]
    if cols and "title" not in cols:
        cols.insert(0, "title")
    if not cols:
        cols = list(DEFAULT_COLUMNS)

    kind_label = project.kind
    for k in (await custom.load(db, "kinds")).items:
        if k.key == project.kind:
            kind_label = k.label_for(lang)
    branding = await custom.load(db, "branding")
    theme = await custom.load(db, "theme")
    st_custom = await custom.load(db, "statuses")
    statuses = {}
    for key in STATUSES:
        st = getattr(st_custom, key)
        label = (st.label_en or kinds.en(st.label)) if lang == "en" else st.label
        statuses[key] = {"label": label, "color": st.color}

    risks = []
    entries = (
        await db.execute(
            select(ProjectEntry)
            .where(ProjectEntry.project_id == pid, ProjectEntry.kind == "risque")
            .order_by(ProjectEntry.position)
        )
    ).scalars()
    for e in entries:
        p, i = e.score_a or 0, e.score_b or 0
        score = p * i
        level = 3 if score >= 15 else 2 if score >= 10 else 1 if score >= 5 else 0
        risks.append(
            {
                "title": e.title,
                "category": e.category or "menace",
                "state": e.state or "ouvert",
                "p": p,
                "i": i,
                "score": score,
                "level": level,
                "owner": e.owner,
                "due": schedule.aware(e.due_at),
                "notes": e.notes,
            }
        )
    risks.sort(key=lambda r: (r["state"] in ("traite", "clos"), -r["score"], r["title"]))

    ds = Dataset(
        lang=lang,
        tz=tz,
        now=now,
        project=project,
        kind_label=kind_label,
        leads=sorted(names[u] for u in lead_ids if u in names),
        view=view,
        columns=cols,
        rows=rows,
        total_nodes=total_nodes,
        filtered=filtered,
        statuses=statuses,
        app_name=branding.app_name,
        accent=theme.accent,
        logo=branding.logo,
        sched=sched,
        risks=risks,
        all_nodes=nodes,
    )
    if not isinstance(export_theme, ExportTheme):
        export_theme = (await custom.load(db, "exports")).pick(export_theme)
    ds.look = resolve(export_theme, ds.accent)
    ds.accent = ds.look.accent
    ds.acceptance = report.acceptance_record(
        acceptances, nodes, [(n, d) for n, d, _ in ordered], lambda u: names.get(u) if u else None
    )
    ids_in = {r.id for r in rows}
    ds.links = [(n.parent_id, n.id, "tree") for n in nodes if n.parent_id in by_id and n.id in ids_in]
    ds.links += [(b, a, "dep") for a, b in deps if a in ids_in and b in ids_in]
    _summaries(ds, names)
    return ds


def _summaries(ds: Dataset, names: dict[uuid.UUID, str]) -> None:
    t = ds.t
    rows = ds.rows
    # Les synthèses comptent les tâches « feuilles » : une tâche maître n'est qu'un regroupement.
    # Une vue filtrée qui ne montre que des tâches maîtres garde ses lignes comme base de calcul.
    base = [r for r in rows if r.leaf and r.kind != "phase"] or [r for r in rows if r.kind != "phase"] or rows
    leaves = base

    def add(g: Group, r: Row) -> None:
        g.tasks += 1
        g.by_status[r.status] += 1
        g.late += 1 if r.late else 0
        g.minutes += r.duration_min or 0
        if r.start and (g.start is None or r.start < g.start):
            g.start = r.start
        if r.end and (g.end is None or r.end > g.end):
            g.end = r.end

    def ratio_of(group_rows: list[Row]) -> int:
        w = sum(max(r.node.weight or 0, 0) for r in group_rows)
        if not w:
            return to_pct(sum(r.ratio for r in group_rows) / len(group_rows)) if group_rows else 0
        return to_pct(sum(max(r.node.weight or 0, 0) * r.ratio for r in group_rows) / w)

    # Par phase
    phases: dict[str, Group] = {}
    members: dict[str, list[Row]] = defaultdict(list)
    for r in leaves:
        key = r.phase or t("t_none_phase")
        g = phases.setdefault(key, Group(key=key, label=key, color=r.phase_color))
        add(g, r)
        members[key].append(r)
    for key, g in phases.items():
        g.pct = ratio_of(members[key])
    ds.by_phase = list(phases.values())

    # Par intervenant (une tâche à deux personnes compte pour chacune)
    people: dict[str, Group] = {}
    pm: dict[str, list[Row]] = defaultdict(list)
    for r in leaves:
        for who in r.assignees or [t("t_none_person")]:
            g = people.setdefault(who, Group(key=who, label=who))
            add(g, r)
            pm[who].append(r)
    for key, g in people.items():
        g.pct = ratio_of(pm[key])
    none_p = t("t_none_person")
    ds.by_person = sorted(people.values(), key=lambda g: (g.key == none_p, -g.minutes, g.label.lower()))

    # Par équipe
    teams: dict[str, Group] = {}
    tm: dict[str, list[Row]] = defaultdict(list)
    for r in leaves:
        for team in r.teams or [t("t_none_team")]:
            g = teams.setdefault(team, Group(key=team, label=team))
            add(g, r)
            tm[team].append(r)
    for key, g in teams.items():
        g.pct = ratio_of(tm[key])
    none_t = t("t_none_team")
    ds.by_team = sorted(teams.values(), key=lambda g: (g.key == none_t, g.label.lower()))

    # Statut × priorité
    cross: dict[str, dict[str, int]] = {p: dict.fromkeys(STATUSES, 0) for p in (*PRIORITIES, "")}
    for r in leaves:
        cross[r.priority or ""][r.status] += 1
    ds.cross = cross

    # Alertes
    for r in rows:
        why = []
        if r.status == "bloque":
            why.append(t("a_blocked"))
        if r.late:
            why.append(t("a_late"))
        if r.node.is_key_point and r.status != "termine":
            why.append(t("a_key"))
        if r.blocking_open:
            why.append(t("a_blocking"))
        if r.critical and r.leaf and r.status != "termine" and r.kind != "jalon":
            why.append(t("a_critical"))
        if why and (r.status == "bloque" or r.late or r.blocking_open or r.node.is_key_point):
            ds.alerts.append((r, why))
    ds.alerts.sort(key=lambda a: (a[0].status != "bloque", -(a[0].late_days or 0), a[0].n))

    ds.milestones = [r for r in rows if r.kind == "jalon" or r.node.is_no_return]

    # Charge par jour : chaque intervenant est occupé pendant toute la durée prévue de ses tâches.
    load: dict[str, dict[date, float]] = defaultdict(lambda: defaultdict(float))
    for r in leaves:
        if not (r.start and r.end and r.end > r.start):
            continue
        a, b = r.start.astimezone(ds.tz), r.end.astimezone(ds.tz)
        cur = a
        while cur < b:
            next_day = datetime.combine(cur.date() + timedelta(days=1), datetime.min.time(), tzinfo=ds.tz)
            stop = min(b, next_day)
            hours = (stop - cur).total_seconds() / 3600
            for who in r.assignees or [none_p]:
                load[who][cur.date()] += hours
            cur = stop
    ds.load = {k: dict(v) for k, v in load.items()}

    # Check-lists des tâches retenues
    for r in rows:
        if not r.node.checklist:
            continue
        items: list[ChecklistItem] = sorted(r.node.checklist, key=lambda c: c.position)
        ds.checklists.append(
            {
                "row": r,
                "columns": list(r.node.checklist_columns or []),
                "items": [
                    {
                        "label": c.label,
                        "cells": list(c.cells or []),
                        "done": c.is_done,
                        "blocking": c.is_blocking,
                        "by": names.get(c.done_by) if c.done_by else None,
                        "at": schedule.aware(c.done_at),
                    }
                    for c in items
                ],
            }
        )

    # Indicateurs
    by_status = dict.fromkeys(STATUSES, 0)
    for r in leaves:
        by_status[r.status] += 1
    roots = [r for r in rows if r.parent is None or r.node.parent_id not in {x.id for x in rows}]
    w = sum(max(r.node.weight or 0, 0) for r in roots)
    global_ratio = (
        sum(max(r.node.weight or 0, 0) * r.ratio for r in roots) / w
        if w
        else (sum(r.ratio for r in roots) / len(roots) if roots else 0)
    )
    items_total = sum(r.items_total for r in rows)
    items_done = sum(r.items_done for r in rows)
    ds.kpi = {
        "pct": to_pct(global_ratio),
        "tasks": len(leaves),
        "by_status": by_status,
        "done": by_status["termine"],
        "doing": by_status["en_cours"],
        "blocked": by_status["bloque"],
        "todo": by_status["a_faire"],
        "late": sum(1 for r in leaves if r.late),
        "items_done": items_done,
        "items_total": items_total,
        "keypoints": sum(1 for r in rows if r.node.is_key_point and r.status != "termine"),
        "critical": sum(1 for r in leaves if r.critical and r.status != "termine"),
        "hours": round(sum(r.duration_min or 0 for r in leaves) / 60, 1),
        "start": _parse(ds.sched.get("start")),
        "end": _parse(ds.sched.get("end")),
        "window_start": _parse(ds.sched.get("window_start")),
        "window_end": _parse(ds.sched.get("window_end")),
        "overrun_min": ds.sched.get("overrun_min") or 0,
        "no_return": _parse((ds.sched.get("no_return") or {}).get("at")),
        "risks_open": sum(1 for r in ds.risks if r["state"] not in ("traite", "clos") and r["category"] == "menace"),
        "acceptance": dict(ds.acceptance["counts"]),
        "acceptance_total": len(ds.acceptance["items"]),
        "reserves_open": ds.acceptance["reserves_open"],
    }


def cell_value(ds: Dataset, r: Row, col: str) -> Any:
    """Valeur brute d'une colonne pour une ligne (dates locales sans fuseau, durées en heures)."""
    t = ds.t
    hours = lambda m: round(m / 60, 2) if m is not None else None  # noqa: E731
    match col:
        case "n":
            return r.n
        case "wbs":
            return r.wbs
        case "title":
            return r.title
        case "kind":
            return t(r.kind)
        case "phase":
            return r.phase or ""
        case "parent":
            return r.parent or ""
        case "status":
            return ds.status_label(r.status)
        case "pct":
            return r.pct / 100
        case "priority":
            return ds.priority_label(r.priority) if r.priority else ""
        case "key":
            return t("t_yes") if r.node.is_key_point else ""
        case "assignees":
            return ", ".join(r.assignees)
        case "lead":
            return r.lead or ""
        case "teams":
            return ", ".join(r.teams)
        case "start":
            return ds.local(r.start)
        case "end":
            return ds.local(r.end)
        case "duration":
            return hours(r.duration_min)
        case "elapsed":
            return hours(r.elapsed_min)
        case "actual_start":
            return ds.local(r.actual_start)
        case "actual_end":
            return ds.local(r.actual_end)
        case "due":
            return ds.local(r.due)
        case "late_days":
            return r.late_days if r.late else None
        case "checklist":
            return f"{r.items_done}/{r.items_total}" if r.items_total else ""
        case "blocking":
            return r.blocking_open or None
        case "slack":
            return hours(r.slack_min) if r.leaf else None
        case "critical":
            return t("t_yes") if r.critical and r.leaf else ""
        case "no_return":
            return t("t_yes") if r.node.is_no_return else ""
        case "acceptance":
            return ds.acceptance_label(r.acceptance)
        case "weight":
            return r.node.weight
        case "color":
            return r.color or ""
        case "description":
            return r.node.description or ""
    return None


def cell_text(ds: Dataset, r: Row, col: str) -> str:
    """Même valeur, en texte lisible (PDF, PowerPoint, CSV)."""
    v = cell_value(ds, r, col)
    if v is None:
        return ""
    if col == "pct":
        return f"{r.pct} %"
    if isinstance(v, datetime):
        return v.strftime("%d/%m/%Y %H:%M")
    if isinstance(v, float):
        s = f"{v:.1f}".rstrip("0").rstrip(".")
        return s.replace(".", ",") if ds.lang == "fr" else s
    return str(v)
