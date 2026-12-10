"""Notifications : dans l'application d'abord, puis par mail, Teams ou webhook si c'est réglé.

Tout fonctionne sans Internet. La cloche de l'application reçoit toujours la notification ;
les canaux externes sont désactivés tant qu'un administrateur ne les a pas ouverts dans
l'onglet Notifications, et chaque personne choisit ensuite ce qu'elle veut recevoir.

Trois événements :

- assigned : on vous ajoute à une tâche ;
- dependency_done : une tâche dont la vôtre dépend vient d'être terminée ;
- blocked : une tâche est signalée bloquée (prévient les chefs de projet) ;
- acceptance : recette demandée ou tranchée ;
- mention : quelqu'un vous cite (@) dans un commentaire ;
- comment : nouveau commentaire sur une tâche qui vous est confiée ;
- security : connexion à votre compte depuis une adresse jamais vue (voir routers/auth.py).

Les rapports planifiés (app/scheduled.py) passent aussi par ici pour l'envoi, avec des
pièces jointes pour le mail.

L'envoi externe part après la réponse HTTP (tâche de fond) : un serveur mail lent ou un
webhook injoignable ne ralentit jamais l'écran. Un échec est écrit dans le journal du service.

Webhooks et Teams : l'adresse est vérifiée avant chaque envoi. Les adresses locales
(127.0.0.1, ::1, link-local, métadonnées cloud…) sont toujours refusées, et celles du réseau
privé seulement si l'administrateur l'a permis : sans ça, n'importe quel compte pourrait faire
appeler par le serveur une adresse interne. Les redirections ne sont pas suivies.
"""

import asyncio
import http.client
import ipaddress
import json
import logging
import smtplib
import socket
import ssl
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from email.message import EmailMessage
from email.utils import formataddr, make_msgid
from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .models import AppSetting, Notification, NotifyPref, ProjectMember, ProjectRole, User

log = logging.getLogger("mind_mapper.notify")

EVENTS = ("assigned", "dependency_done", "blocked", "acceptance", "mention", "comment", "security", "change")
Event = Literal["assigned", "dependency_done", "blocked", "acceptance", "mention", "comment", "security", "change"]
SETTING_KEY = "notifications"
TIMEOUT = 10


# --- Réglages de l'administrateur -----------------------------------------------------------


class Smtp(BaseModel):
    host: str = Field(default="", max_length=255)
    port: int = Field(default=587, ge=1, le=65535)
    security: Literal["starttls", "ssl", "none"] = "starttls"
    username: str = Field(default="", max_length=255)
    password: str = Field(default="", max_length=255)
    sender: str = Field(default="", max_length=254)


class Config(BaseModel):
    email: bool = False
    teams: bool = False
    webhook: bool = False
    # Webhooks vers le réseau privé (10.x, 192.168.x, 172.16-31.x, fc00::/7) : n8n, Node-RED…
    allow_private: bool = False
    # Adresse de l'application, pour mettre un lien dans les messages (vide : pas de lien)
    public_url: str = Field(default="", max_length=300)
    # Rapports planifiés : envoi permis à des adresses mail sans compte (client, direction…)
    report_external: bool = False
    smtp: Smtp = Smtp()


async def load_config(db: AsyncSession) -> Config:
    row = await db.get(AppSetting, SETTING_KEY)
    return Config.model_validate(row.value) if row else Config()


async def save_config(db: AsyncSession, value: Config) -> None:
    row = await db.get(AppSetting, SETTING_KEY)
    data = value.model_dump(mode="json")
    if row is None:
        db.add(AppSetting(key=SETTING_KEY, value=data, updated_at=datetime.now(UTC)))
    else:
        row.value, row.updated_at = data, datetime.now(UTC)


# --- Vérification des adresses de webhook ---------------------------------------------------


class UnsafeTarget(ValueError):
    pass


# Services de métadonnées des hébergeurs (identifiants de la machine) hors lien local :
# AWS en IPv6, Azure (WireServer), Alibaba, Oracle. 169.254.169.254 est déjà du lien local.
METADATA = frozenset(
    ipaddress.ip_address(a) for a in ("fd00:ec2::254", "168.63.129.16", "100.100.100.200", "192.0.0.192")
)


def _ip_problem(ip: ipaddress.IPv4Address | ipaddress.IPv6Address, allow_private: bool) -> str | None:
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    if ip.is_loopback or ip.is_unspecified or ip.is_link_local or ip.is_multicast or ip.is_reserved:
        return "adresse locale refusée"
    if ip in METADATA:
        return "service de métadonnées d'hébergeur refusé"
    # is_global plutôt que is_private : couvre aussi 100.64.0.0/10 (CGNAT), 198.18.0.0/15, 192.0.0.0/24…
    if not ip.is_global and not allow_private:
        return "adresse du réseau privé refusée (à autoriser par l'administrateur)"
    return None


def check_url(url: str, *, allow_private: bool, https_only: bool, resolve: bool = True) -> str | None:
    """Lève UnsafeTarget si l'adresse ne peut pas recevoir de webhook.

    Renvoie l'adresse IP vérifiée, à laquelle l'envoi doit se connecter (None si resolve=False) :
    le nom n'est pas résolu une seconde fois au moment de l'envoi, donc un DNS qui changerait
    de réponse entre-temps (DNS rebinding) ne peut pas rediriger la requête vers une adresse interne."""
    parts = urlsplit(url)
    if parts.scheme not in ("https", "http") or not parts.hostname:
        raise UnsafeTarget("adresse invalide")
    if parts.scheme == "http" and (https_only or not allow_private):
        raise UnsafeTarget("HTTPS obligatoire")
    if parts.username or parts.password:
        raise UnsafeTarget("identifiants dans l'adresse refusés")
    host = parts.hostname
    try:
        literal = ipaddress.ip_address(host)
    except ValueError:
        literal = None
    if literal is not None:
        problem = _ip_problem(literal, allow_private)
        if problem:
            raise UnsafeTarget(problem)
        return str(literal)
    if host == "localhost" or host.endswith(".localhost"):
        raise UnsafeTarget("adresse locale refusée")
    if not resolve:
        return None
    try:
        port = parts.port or (443 if parts.scheme == "https" else 80)
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError as e:
        raise UnsafeTarget("nom introuvable") from e
    if not infos:
        raise UnsafeTarget("nom introuvable")
    for info in infos:
        problem = _ip_problem(ipaddress.ip_address(str(info[4][0]).split("%")[0]), allow_private)
        if problem:
            raise UnsafeTarget(problem)
    return str(infos[0][4][0]).split("%")[0]


# --- Messages ---------------------------------------------------------------------------------


@dataclass
class Message:
    event: str
    title: str
    body: str
    project_code: str = ""
    project_title: str = ""
    project_id: str = ""
    node_id: str = ""
    node_title: str = ""
    link: str = ""
    lang: str = "fr"
    at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())


@dataclass
class Attachment:
    filename: str
    mime: str
    content: bytes


@dataclass
class Delivery:
    channel: Literal["email", "teams", "webhook"]
    target: str
    message: Message
    display_name: str = ""
    # Mail seulement : Teams et les webhooks reçoivent le lien vers l'application
    attachments: list[Attachment] = field(default_factory=list)


LABELS = {
    "fr": {
        "project": "Intervention",
        "task": "Tâche",
        "open": "Ouvrir Mind Mapper",
        "footer": "Mind Mapper. Vous pouvez régler vos notifications depuis votre compte.",
    },
    "en": {
        "project": "Intervention",
        "task": "Task",
        "open": "Open Mind Mapper",
        "footer": "Mind Mapper. You can change your notifications from your account.",
    },
}


def _l(m: "Message", key: str) -> str:
    return LABELS.get(m.lang, LABELS["fr"])[key]


def teams_payload(m: Message) -> dict:
    """Carte adaptative, acceptée par les flux de travail Teams (« Publier dans un canal
    à la réception d'une requête webhook ») comme par les anciens connecteurs."""
    facts = [{"title": _l(m, "project"), "value": f"{m.project_code} · {m.project_title}"}] if m.project_code else []
    if m.node_title:
        facts.append({"title": _l(m, "task"), "value": m.node_title})
    body: list[dict] = [
        {"type": "TextBlock", "size": "Medium", "weight": "Bolder", "text": m.title, "wrap": True},
        {"type": "TextBlock", "text": m.body, "wrap": True},
    ]
    if facts:
        body.append({"type": "FactSet", "facts": facts})
    card: dict = {
        "$schema": "http://adaptivecards.io/schemas/adaptive-card.json",
        "type": "AdaptiveCard",
        "version": "1.4",
        "body": body,
    }
    if m.link:
        card["actions"] = [{"type": "Action.OpenUrl", "title": _l(m, "open"), "url": m.link}]
    return {
        "type": "message",
        "attachments": [{"contentType": "application/vnd.microsoft.card.adaptive", "content": card}],
    }


def webhook_payload(m: Message) -> dict:
    return {
        "source": "mind-mapper",
        "event": m.event,
        "title": m.title,
        "text": m.body,
        "at": m.at,
        "project": {"id": m.project_id, "code": m.project_code, "title": m.project_title} if m.project_id else None,
        "task": {"id": m.node_id, "title": m.node_title} if m.node_id else None,
        "url": m.link or None,
    }


class _PinnedHTTP(http.client.HTTPConnection):
    """Connexion HTTP vers une adresse IP déjà vérifiée, l'en-tête Host gardant le nom."""

    def __init__(self, host: str, port: int | None, address: str, timeout: float) -> None:
        super().__init__(host, port, timeout=timeout)
        self._address = address

    def connect(self) -> None:
        self.sock = socket.create_connection((self._address, self.port), self.timeout)


class _PinnedHTTPS(http.client.HTTPSConnection):
    """Même chose en HTTPS : le certificat est vérifié pour le nom demandé (SNI), pas pour l'IP."""

    def __init__(self, host: str, port: int | None, address: str, timeout: float) -> None:
        self._ctx = ssl.create_default_context()
        super().__init__(host, port, timeout=timeout, context=self._ctx)
        self._address = address

    def connect(self) -> None:
        raw = socket.create_connection((self._address, self.port), self.timeout)
        self.sock = self._ctx.wrap_socket(raw, server_hostname=self.host)


def _post_json(url: str, payload: dict, address: str) -> None:
    """POST JSON vers l'adresse IP vérifiée par check_url. Les redirections ne sont pas suivies
    (http.client ne les suit jamais) : une réponse 3xx compte comme un échec."""
    parts = urlsplit(url)
    host = parts.hostname or ""
    cls = _PinnedHTTPS if parts.scheme == "https" else _PinnedHTTP
    conn = cls(host, parts.port, address, TIMEOUT)
    path = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
    data = json.dumps(payload, ensure_ascii=False).encode()
    try:
        conn.request(
            "POST",
            path,
            body=data,
            headers={"Content-Type": "application/json", "User-Agent": "mind-mapper", "Host": parts.netloc},
        )
        res = conn.getresponse()
        res.read(65536)
        if res.status >= 300:
            raise OSError(f"HTTP {res.status}")
    finally:
        conn.close()


def _send_mail(cfg: Smtp, to: str, name: str, m: Message, attachments: list[Attachment] | None = None) -> None:
    msg = EmailMessage()
    msg["Subject"] = f"[Mind Mapper] {m.title}"
    msg["From"] = cfg.sender
    msg["To"] = formataddr((name, to)) if name else to
    msg["Message-ID"] = make_msgid(domain=cfg.sender.rpartition("@")[2] or None)
    lines = [m.body, ""]
    if m.project_code:
        lines.append(f"{_l(m, 'project')} : {m.project_code} · {m.project_title}")
    if m.node_title:
        lines.append(f"{_l(m, 'task')} : {m.node_title}")
    if m.link:
        lines += ["", m.link]
    lines += ["", "--", _l(m, "footer")]
    msg.set_content("\n".join(lines))
    for a in attachments or []:
        maintype, _, subtype = a.mime.partition("/")
        msg.add_attachment(a.content, maintype=maintype, subtype=subtype.split(";")[0], filename=a.filename)
    context = ssl.create_default_context()
    if cfg.security == "ssl":
        server: smtplib.SMTP = smtplib.SMTP_SSL(cfg.host, cfg.port, timeout=TIMEOUT, context=context)
    else:
        server = smtplib.SMTP(cfg.host, cfg.port, timeout=TIMEOUT)
    with server:
        if cfg.security == "starttls":
            server.starttls(context=context)
        if cfg.username:
            server.login(cfg.username, cfg.password)
        server.send_message(msg)


def send_one(cfg: Config, d: Delivery) -> None:
    """Envoi bloquant d'un message. Lève une exception en cas d'échec."""
    if d.channel == "email":
        if not cfg.smtp.host or not cfg.smtp.sender:
            raise OSError("serveur mail non configuré")
        _send_mail(cfg.smtp, d.target, d.display_name, d.message, d.attachments)
        return
    address = check_url(d.target, allow_private=cfg.allow_private, https_only=d.channel == "teams")
    payload = teams_payload(d.message) if d.channel == "teams" else webhook_payload(d.message)
    _post_json(d.target, payload, address or "")


async def deliver(cfg: Config, deliveries: list[Delivery]) -> list[tuple[Delivery, str | None]]:
    """Envoie chaque message (en parallèle, hors de la boucle) et renvoie l'erreur éventuelle de chacun."""

    async def one(d: Delivery) -> tuple[Delivery, str | None]:
        try:
            await asyncio.to_thread(send_one, cfg, d)
            return d, None
        except Exception as e:  # noqa: BLE001 - un canal en panne ne doit pas arrêter les autres
            log.warning("notification %s vers %s non envoyée : %s", d.channel, _redact(d.target), e)
            return d, str(e) or e.__class__.__name__

    return list(await asyncio.gather(*(one(d) for d in deliveries)))


def _redact(target: str) -> str:
    """Les adresses de webhook Teams contiennent un secret : on n'en garde que l'hôte dans le journal."""
    if "@" in target and "/" not in target:
        return target
    return urlsplit(target).hostname or "?"


# --- Préférences ------------------------------------------------------------------------------


def wants(pref: NotifyPref | None, event: str) -> bool:
    if pref is None or not pref.events:
        return True
    return bool(pref.events.get(event, True))


# --- Émission ---------------------------------------------------------------------------------


@dataclass
class Outbox:
    """Messages à envoyer après validation de la transaction."""

    cfg: Config | None = None
    items: list[Delivery] = field(default_factory=list)

    async def config(self, db: AsyncSession) -> Config:
        if self.cfg is None:
            self.cfg = await load_config(db)
        return self.cfg

    async def flush(self) -> None:
        if self.cfg and self.items:
            await deliver(self.cfg, self.items)


async def emit(
    db: AsyncSession,
    outbox: Outbox,
    *,
    recipients: set[uuid.UUID],
    actor_id: uuid.UUID | None,
    build: Callable[[str], Message],
) -> int:
    """Crée la notification dans l'application pour chaque destinataire et prépare les envois externes.

    build(langue) rédige le message dans la langue de chaque destinataire.
    L'auteur de l'action n'est jamais prévenu de ce qu'il vient de faire lui-même.
    Renvoie le nombre de personnes prévenues.
    """
    targets = recipients - ({actor_id} if actor_id else set())
    if not targets:
        return 0
    cfg = await outbox.config(db)
    users = (
        (await db.execute(select(User).where(User.id.in_(targets), User.is_active, User.deleted_at.is_(None))))
        .scalars()
        .all()
    )
    prefs = {
        p.user_id: p for p in (await db.execute(select(NotifyPref).where(NotifyPref.user_id.in_(targets)))).scalars()
    }
    count = 0
    for u in users:
        pref = prefs.get(u.id)
        message = build(u.lang or "fr")
        message.lang = u.lang or "fr"
        if not wants(pref, message.event):
            continue
        count += 1
        if u.has_login:
            db.add(
                Notification(
                    user_id=u.id,
                    project_id=uuid.UUID(message.project_id) if message.project_id else None,
                    node_id=uuid.UUID(message.node_id) if message.node_id else None,
                    event=message.event,
                    title=message.title[:300],
                    body=message.body,
                    created_at=datetime.now(UTC),
                )
            )
        if cfg.email and u.email and (pref is None or pref.email):
            outbox.items.append(Delivery("email", u.email, message, u.display_name))
        if cfg.teams and pref and pref.teams_url:
            outbox.items.append(Delivery("teams", pref.teams_url, message, u.display_name))
        if cfg.webhook and pref and pref.webhook_url:
            outbox.items.append(Delivery("webhook", pref.webhook_url, message, u.display_name))
    return count


async def project_leads(db: AsyncSession, project_id: uuid.UUID) -> set[uuid.UUID]:
    q = select(ProjectMember.user_id).where(
        ProjectMember.project_id == project_id, ProjectMember.role == ProjectRole.chef_projet
    )
    return set((await db.execute(q)).scalars().all())


def link(cfg: Config | None, project_id: uuid.UUID | str | None = None) -> str:
    if not cfg or not cfg.public_url:
        return ""
    base = cfg.public_url.rstrip("/")
    return f"{base}/?projet={project_id}" if project_id else base
