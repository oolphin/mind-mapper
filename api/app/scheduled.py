"""Rapports planifiés : un point d'avancement envoyé tout seul, chaque jour, semaine ou mois.

Un rapport appartient à une intervention. À l'heure prévue (dans le fuseau choisi), le
serveur recalcule l'état de l'intervention et l'envoie :

- par mail, avec le résumé dans le corps et les fichiers d'export choisis en pièces jointes
  (classeur, dossier PDF, présentation, CSV), dans le thème choisi ;
- dans un canal Teams ou vers un webhook, avec le résumé et un lien vers l'application ;
- dans la cloche des destinataires qui ont un compte.

Les destinataires sont relus à chaque envoi : une personne retirée de l'intervention ne
reçoit plus rien, sans qu'on ait à toucher au rapport. Les adresses sans compte ne sont
acceptées que si l'administrateur l'a permis (onglet Notifications).

Pas de file de tâches à installer : une boucle tourne dans chaque processus de l'API et
regarde chaque minute ce qui est dû. Pour qu'un rapport ne parte pas deux fois quand
plusieurs processus tournent, chacun « réserve » le rapport en avançant next_run_at par un
UPDATE conditionnel : un seul y arrive.
"""

import asyncio
import logging
import re
import secrets
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi.concurrency import run_in_threadpool
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from . import audit, notify
from .acceptance import project_people
from .exports import choice
from .exports import data as export_data
from .models import NodeLive, Notification, Project, ProjectRole, ScheduledReport, User

log = logging.getLogger("mind_mapper.scheduled")

FREQUENCIES = ("daily", "weekly", "monthly")
SECTIONS = ("kpi", "blocked", "late", "upcoming", "milestones", "done", "acceptance")
DEFAULT_SECTIONS = ("kpi", "blocked", "late", "upcoming", "milestones", "done")
FORMATS = ("pdf", "xlsx", "pptx", "csv")
ROLES = tuple(r.value for r in ProjectRole)
# Au-delà, les fichiers ne sont pas joints (beaucoup de serveurs refusent les gros mails) :
# le message dit où les télécharger.
MAX_ATTACH_BYTES = 15 * 1024 * 1024
MAX_LINES = 15
MAX_PER_PROJECT = 20
TICK_SECONDS = 60
EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,190}\.[^@\s]{2,}$")


def zone(name: str | None) -> ZoneInfo:
    try:
        return ZoneInfo(name or "Europe/Paris")
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo("Europe/Paris")


def _aware(dt: datetime | None) -> datetime | None:
    return dt if dt is None or dt.tzinfo else dt.replace(tzinfo=UTC)


def next_run(r: ScheduledReport, after: datetime) -> datetime:
    """Prochaine heure d'envoi strictement après `after`, calculée dans le fuseau du rapport.

    Le jour du mois va de 1 à 28 : tous les mois l'ont. Au changement d'heure, une heure qui
    n'existe pas (2 h 30 le dernier dimanche de mars) est décalée par le fuseau lui-même.
    """
    tz = zone(r.timezone)
    after = _aware(after) or datetime.now(UTC)
    start = after.astimezone(tz).date()
    for i in range(0, 400):
        d = start + timedelta(days=i)
        if r.frequency == "daily" and r.workdays and d.weekday() >= 5:
            continue
        if r.frequency == "weekly" and d.weekday() != r.weekday:
            continue
        if r.frequency == "monthly" and d.day != r.monthday:
            continue
        at = datetime.combine(d, time(r.hour, r.minute), tzinfo=tz).astimezone(UTC)
        if at > after:
            return at
    raise ValueError("aucune date d'envoi")  # pragma: no cover - impossible avec les règles ci-dessus


def horizon(r: ScheduledReport) -> timedelta:
    """Période couverte par « à venir » et « terminé depuis le dernier point »."""
    return {"daily": timedelta(days=1), "weekly": timedelta(days=7)}.get(r.frequency, timedelta(days=31))


# --- Rédaction ---------------------------------------------------------------------------------

TEXT = {
    "fr": {
        "subject": "{name} · {code}",
        "intro": "Point d'avancement de l'intervention {code} · {title}, au {at}.",
        "kpi": "Avancement : {pct} %. {done} tâche(s) terminée(s) sur {tasks}, {doing} en cours, "
        "{blocked} bloquée(s), {late} en retard.",
        "checks": "Check-lists : {done} point(s) coché(s) sur {total}.",
        "window": "Fenêtre d'intervention : du {start} au {end}.",
        "blocked": "Bloqué",
        "late": "En retard",
        "upcoming": "À venir ({days} j)",
        "milestones": "Jalons",
        "done": "Terminé depuis le dernier point",
        "acceptance": "Recette",
        "acc_line": "{valide} validée(s), {reserves} avec réserves, {a_recetter} en attente, {refuse} refusée(s). "
        "{open} réserve(s) à lever.",
        "none": "rien",
        "more": "… et {n} autre(s)",
        "late_days": "{n} j de retard",
        "files": "Fichiers joints : {list}.",
        "too_big": "Les fichiers dépassaient la taille d'un mail : téléchargez-les depuis l'application.",
        "no_pdf": "Le dossier PDF n'a pas pu être produit sur ce serveur (moteur PDF absent).",
        "bell": "Point d'avancement envoyé : {name}",
        "status": {"a_faire": "à faire", "en_cours": "en cours", "termine": "terminé", "bloque": "bloqué"},
    },
    "en": {
        "subject": "{name} · {code}",
        "intro": "Progress report for intervention {code} · {title}, as of {at}.",
        "kpi": "Progress: {pct}%. {done} task(s) done out of {tasks}, {doing} in progress, "
        "{blocked} blocked, {late} late.",
        "checks": "Checklists: {done} item(s) ticked out of {total}.",
        "window": "Intervention window: from {start} to {end}.",
        "blocked": "Blocked",
        "late": "Late",
        "upcoming": "Coming up ({days} d)",
        "milestones": "Milestones",
        "done": "Done since the last report",
        "acceptance": "Acceptance",
        "acc_line": "{valide} accepted, {reserves} with reservations, {a_recetter} pending, {refuse} refused. "
        "{open} reservation(s) to lift.",
        "none": "nothing",
        "more": "… and {n} more",
        "late_days": "{n} d late",
        "files": "Attached files: {list}.",
        "too_big": "The files were too large for an email: download them from the application.",
        "no_pdf": "The PDF pack could not be produced on this server (PDF engine missing).",
        "bell": "Progress report sent: {name}",
        "status": {"a_faire": "to do", "en_cours": "in progress", "termine": "done", "bloque": "blocked"},
    },
}


def _t(lang: str, key: str, **kw) -> str:
    text = TEXT.get(lang, TEXT["fr"])[key]
    return text.format(**kw) if kw else text


def _fmt(dt: datetime | None, tz: ZoneInfo, lang: str, with_time: bool = True) -> str:
    if dt is None:
        return "?"
    local = dt.astimezone(tz)
    if lang == "en":
        return local.strftime("%d/%m/%Y %H:%M" if with_time else "%d/%m/%Y")
    return local.strftime("%d/%m/%Y à %H:%M" if with_time else "%d/%m/%Y")


@dataclass
class Composed:
    subject: str
    body: str
    # Sections rédigées, pour l'aperçu dans l'interface : [(titre, [lignes])]
    parts: list[tuple[str, list[str]]] = field(default_factory=list)


def _row_line(ds: export_data.Dataset, r: export_data.Row, lang: str, extra: str = "") -> str:
    who = ", ".join(r.assignees[:3]) if r.assignees else ""
    where = f" ({r.phase})" if r.phase and r.phase != r.title else ""
    bits = [f"- {r.title}{where}"]
    if who:
        bits.append(f"· {who}")
    if extra:
        bits.append(f"· {extra}")
    return " ".join(bits)


def _cap(lines: list[str], lang: str) -> list[str]:
    if len(lines) <= MAX_LINES:
        return lines
    return lines[:MAX_LINES] + [_t(lang, "more", n=len(lines) - MAX_LINES)]


async def compose(db: AsyncSession, r: ScheduledReport, ds: export_data.Dataset, now: datetime) -> Composed:
    lang = r.lang if r.lang in TEXT else "fr"
    tz = zone(r.timezone)
    p = ds.project
    sections = [s for s in (r.content or {}).get("sections", DEFAULT_SECTIONS) if s in SECTIONS]
    leaves = [x for x in ds.rows if x.leaf]
    span = horizon(r)
    since = _aware(r.last_run_at) or (now - span)
    parts: list[tuple[str, list[str]]] = []
    head = [_t(lang, "intro", code=p.code, title=p.title, at=_fmt(now, tz, lang))]
    k = ds.kpi
    if "kpi" in sections:
        head.append(
            _t(
                lang,
                "kpi",
                pct=k.get("pct", 0),
                done=k.get("done", 0),
                tasks=k.get("tasks", 0),
                doing=k.get("doing", 0),
                blocked=k.get("blocked", 0),
                late=k.get("late", 0),
            )
        )
        if k.get("items_total"):
            head.append(_t(lang, "checks", done=k["items_done"], total=k["items_total"]))
        if k.get("window_start") and k.get("window_end"):
            head.append(
                _t(lang, "window", start=_fmt(k["window_start"], tz, lang), end=_fmt(k["window_end"], tz, lang))
            )
    if "blocked" in sections:
        ids = [x.id for x in leaves if x.status == "bloque"]
        reasons: dict = {}
        if ids:
            q = select(NodeLive.node_id, NodeLive.blocked_reason).where(NodeLive.node_id.in_(ids))
            reasons = dict((await db.execute(q)).all())
        lines = [_row_line(ds, x, lang, reasons.get(x.id) or "") for x in leaves if x.status == "bloque"]
        parts.append((_t(lang, "blocked"), _cap(lines, lang)))
    if "late" in sections:
        late = sorted((x for x in leaves if x.late), key=lambda x: -(x.late_days or 0))
        lines = [_row_line(ds, x, lang, _t(lang, "late_days", n=round(x.late_days or 0, 1))) for x in late]
        parts.append((_t(lang, "late"), _cap(lines, lang)))
    if "upcoming" in sections:
        end = now + span
        soon = []
        for x in leaves:
            if x.status == "termine":
                continue
            at = _aware(x.start or x.due)
            if at is not None and now <= at <= end:
                soon.append((at, x))
        soon.sort(key=lambda a: a[0])
        lines = [_row_line(ds, x, lang, _fmt(at, tz, lang)) for at, x in soon]
        parts.append((_t(lang, "upcoming", days=span.days), _cap(lines, lang)))
    if "milestones" in sections:
        ms = [x for x in ds.milestones if x.status != "termine"]
        ms.sort(key=lambda x: _aware(x.due or x.start) or datetime.max.replace(tzinfo=UTC))
        lines = [
            _row_line(ds, x, lang, _fmt(_aware(x.due or x.start), tz, lang) if x.due or x.start else "") for x in ms
        ]
        parts.append((_t(lang, "milestones"), _cap(lines, lang)))
    if "done" in sections:
        fresh = [x for x in leaves if x.status == "termine" and x.actual_end and _aware(x.actual_end) >= since]
        fresh.sort(key=lambda x: _aware(x.actual_end))
        lines = [_row_line(ds, x, lang, _fmt(_aware(x.actual_end), tz, lang)) for x in fresh]
        parts.append((_t(lang, "done"), _cap(lines, lang)))
    if "acceptance" in sections and ds.acceptance["items"]:
        c = ds.acceptance["counts"]
        parts.append(
            (
                _t(lang, "acceptance"),
                [
                    _t(
                        lang,
                        "acc_line",
                        valide=c.get("valide", 0),
                        reserves=c.get("reserves", 0),
                        a_recetter=c.get("a_recetter", 0),
                        refuse=c.get("refuse", 0),
                        open=ds.acceptance["reserves_open"],
                    )
                ],
            )
        )
    body = list(head)
    for title, lines in parts:
        body += ["", f"{title} :" if lang == "fr" else f"{title}:"]
        body += lines or [f"- {_t(lang, 'none')}"]
    return Composed(subject=_t(lang, "subject", name=r.name, code=p.code), body="\n".join(body), parts=parts)


# --- Destinataires -------------------------------------------------------------------------------


@dataclass
class Audience:
    users: list[User]
    emails: list[str]
    teams_url: str | None
    webhook_url: str | None
    # Destinataires écartés à cet envoi, avec la raison (pour l'écran et le journal)
    skipped: list[str] = field(default_factory=list)


async def audience(db: AsyncSession, r: ScheduledReport, cfg: notify.Config) -> Audience:
    rec = r.recipients or {}
    people = await project_people(db, r.project_id)
    wanted: set[uuid.UUID] = set()
    skipped: list[str] = []
    for raw in rec.get("users", []):
        try:
            wanted.add(uuid.UUID(str(raw)))
        except ValueError:
            continue
    roles = {x for x in rec.get("roles", []) if x in ROLES}
    wanted |= {uid for uid, role in people.items() if role.value in roles}
    users: list[User] = []
    if wanted:
        q = select(User).where(User.id.in_(wanted), User.is_active, User.deleted_at.is_(None))
        for u in (await db.execute(q)).scalars():
            # Plus de rôle sur l'intervention : plus de rapport (l'administrateur voit tout, il reste).
            if u.id not in people and not u.is_admin:
                skipped.append(u.display_name)
                continue
            users.append(u)
    emails = []
    if cfg.report_external:
        known = {(u.email or "").lower() for u in users}
        for e in rec.get("emails", []):
            e = str(e).strip()
            if EMAIL_RE.match(e) and e.lower() not in known:
                emails.append(e)
    elif rec.get("emails"):
        skipped += [str(e) for e in rec["emails"]]
    return Audience(
        users=sorted(users, key=lambda u: u.display_name.lower()),
        emails=emails,
        teams_url=rec.get("teams_url") or None,
        webhook_url=rec.get("webhook_url") or None,
        skipped=skipped,
    )


# --- Envoi ------------------------------------------------------------------------------------


@dataclass
class RunResult:
    status: str  # ok, partiel, echec
    sent: int = 0
    failed: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    attachments: list[str] = field(default_factory=list)

    @property
    def detail(self) -> str:
        return " ; ".join(self.failed + self.notes)[:2000]


async def dataset(db: AsyncSession, r: ScheduledReport, project: Project, now: datetime):
    pick = await choice.resolve_choice(db, theme=r.theme)
    ds = await export_data.gather(
        db, project, lang=r.lang if r.lang in TEXT else "fr", tz=zone(r.timezone), now=now, export_theme=pick.theme
    )
    ds.look, ds.accent = pick.look, pick.look.accent
    ds.template = pick.template
    return ds


def _files(r: ScheduledReport, ds: export_data.Dataset, now: datetime) -> tuple[list[notify.Attachment], list[str]]:
    from .routers.exports import MEDIA, PREFIX, _render

    lang = ds.lang
    safe = re.sub(r"[^A-Za-z0-9_-]", "_", ds.project.code)
    stamp = now.strftime("%Y%m%d")
    out, notes = [], []
    for fmt in [f for f in (r.content or {}).get("formats", []) if f in FORMATS]:
        try:
            content = _render(fmt, ds)
        except OSError:
            notes.append(_t(lang, "no_pdf"))
            continue
        out.append(notify.Attachment(f"{PREFIX[lang][fmt]}-{safe}-{stamp}.{fmt}", MEDIA[fmt], content))
    return out, notes


async def run(
    db: AsyncSession, r: ScheduledReport, *, now: datetime | None = None, actor: User | None = None
) -> RunResult:
    """Prépare et envoie le rapport tout de suite. Met à jour last_* et le journal d'audit."""
    now = now or datetime.now(UTC)
    project = await db.get(Project, r.project_id)
    cfg = await notify.load_config(db)
    result = await _run(db, r, project, cfg, now)
    r.last_run_at, r.last_status, r.last_detail = now, result.status, result.detail or None
    await audit.record(
        db,
        user_id=actor.id if actor else None,
        ip=None,
        action="report_send" if actor else "report_scheduled",
        object_type="scheduled_report",
        object_id=r.id,
        after={"status": result.status, "sent": result.sent, "files": result.attachments, "detail": result.detail},
    )
    await db.commit()
    return result


async def _run(
    db: AsyncSession, r: ScheduledReport, project: Project | None, cfg: notify.Config, now: datetime
) -> RunResult:
    if project is None or project.deleted_at is not None:
        return RunResult("echec", failed=["intervention à la corbeille"])
    who = await audience(db, r, cfg)
    ds = await dataset(db, r, project, now)
    text = await compose(db, r, ds, now)
    attachments, notes = await run_in_threadpool(_files, r, ds, now)
    size = sum(len(a.content) for a in attachments)
    lang = ds.lang
    body = text.body
    if attachments and size > MAX_ATTACH_BYTES:
        attachments, notes = [], [*notes, _t(lang, "too_big")]
    if attachments:
        body += "\n\n" + _t(lang, "files", list=", ".join(a.filename for a in attachments))
    if notes:
        body += "\n\n" + "\n".join(notes)
    message = notify.Message(
        event="report",
        title=text.subject,
        body=body,
        project_id=str(project.id),
        project_code=project.code,
        project_title=project.title,
        link=notify.link(cfg, project.id),
        lang=lang,
        at=now.isoformat(),
    )
    deliveries: list[notify.Delivery] = []
    mail_ok = cfg.email and bool(cfg.smtp.host and cfg.smtp.sender)
    for u in who.users:
        if u.has_login:
            db.add(
                Notification(
                    user_id=u.id,
                    project_id=project.id,
                    event="report",
                    title=_t(lang, "bell", name=r.name)[:300],
                    # Dans la cloche, l'en-tête suffit (avancement, fenêtre) ; le détail est dans le mail.
                    body=text.body.split("\n\n")[0],
                    created_at=now,
                )
            )
        if mail_ok and u.email:
            deliveries.append(notify.Delivery("email", u.email, message, u.display_name, attachments))
    if mail_ok:
        deliveries += [notify.Delivery("email", e, message, "", attachments) for e in who.emails]
    if cfg.teams and who.teams_url:
        deliveries.append(notify.Delivery("teams", who.teams_url, message))
    if cfg.webhook and who.webhook_url:
        deliveries.append(notify.Delivery("webhook", who.webhook_url, message))
    bell = sum(1 for u in who.users if u.has_login)
    if not deliveries and not bell:
        return RunResult("echec", failed=["aucun destinataire joignable"], notes=notes)
    failed = []
    sent = bell
    for d, err in await notify.deliver(cfg, deliveries):
        if err:
            failed.append(f"{d.channel} {notify._redact(d.target)} : {err}")
        else:
            sent += 1
    if who.skipped:
        notes.append("écartés : " + ", ".join(who.skipped))
    status = "ok" if not failed else ("partiel" if sent else "echec")
    return RunResult(status, sent=sent, failed=failed, notes=notes, attachments=[a.filename for a in attachments])


# --- Boucle -------------------------------------------------------------------------------------


async def tick(maker: async_sessionmaker, now: datetime | None = None) -> int:
    """Envoie ce qui est dû. Renvoie le nombre de rapports traités par ce processus."""
    now = now or datetime.now(UTC)
    done = 0
    async with maker() as db:
        q = select(ScheduledReport.id, ScheduledReport.next_run_at).where(
            ScheduledReport.enabled, ScheduledReport.next_run_at.is_not(None), ScheduledReport.next_run_at <= now
        )
        due = (await db.execute(q)).all()
    for rid, old in due:
        async with maker() as db:
            r = await db.get(ScheduledReport, rid)
            if r is None:
                continue
            new = next_run(r, now)
            claim = await db.execute(
                update(ScheduledReport)
                .where(ScheduledReport.id == rid, ScheduledReport.next_run_at == old)
                .values(next_run_at=new)
                .execution_options(synchronize_session=False)
            )
            await db.commit()
            if claim.rowcount != 1:
                continue  # un autre processus s'en occupe
            await db.refresh(r)
            try:
                await run(db, r, now=now)
            except Exception as e:  # noqa: BLE001 - un rapport en échec ne doit pas arrêter les autres
                log.exception("rapport planifié %s en échec", rid)
                await db.rollback()
                r = await db.get(ScheduledReport, rid)
                if r is not None:
                    r.last_run_at, r.last_status, r.last_detail = now, "echec", str(e)[:2000] or e.__class__.__name__
                    await db.commit()
            done += 1
    return done


async def loop(maker: async_sessionmaker) -> None:
    # Démarrages décalés : les processus ne regardent pas tous à la même seconde.
    await asyncio.sleep(5 + secrets.randbelow(15))
    while True:
        try:
            await tick(maker)
        except Exception:  # noqa: BLE001 - base momentanément indisponible : on réessaie au tour suivant
            log.exception("boucle des rapports planifiés")
        await asyncio.sleep(TICK_SECONDS)
