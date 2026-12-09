"""Journaux visibles par l'administrateur (onglet Journaux) et envoi vers un syslog / SIEM.

Cinq sources, présentées de la même façon (date, niveau, événement, compte, adresse, message) :

- audit : tout le journal d'audit de l'application (table audit_log, en ajout seul) ;
- connexions : chaque tentative, réussie, refusée ou bloquée, avec le navigateur (login_attempt) ;
- sécurité : la partie du journal d'audit qui concerne la sécurité ;
- erreurs : erreurs et avertissements de l'API (server_log), y compris les erreurs non gérées ;
- système : journal systemd du service de l'API, du proxy, du service des certificats, de la
  sauvegarde et de PostgreSQL. L'API n'a pas le droit de lire le journal du système : elle
  dépose une demande dans /var/lib/mind-mapper/journaux et un petit service root
  (mind-mapper-journaux) lui répond avec les seules lignes de ces services.

Les erreurs sont mises en file par un gestionnaire de journalisation et écrites en base par
la boucle de fond, toutes les quelques secondes. La même boucle envoie les nouvelles lignes
au syslog configuré : un curseur par source, avancé par un UPDATE conditionnel, fait qu'un
seul processus envoie chaque ligne. Si le collecteur ne répond pas, le curseur revient en
arrière et l'envoi reprend au tour suivant.
"""

import asyncio
import json
import logging
import os
import re
import secrets
import socket
import ssl
import time
from collections import deque
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import String, cast, delete, func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from . import bruteforce, custom
from .config import get_settings
from .models import AuditLog, LogCursor, LoginAttempt, ServerLog, User

log = logging.getLogger("mind_mapper.logs")

TICK_SECONDS = 10
PRUNE_EVERY = 3600
MAX_PAGE = 1000
MAX_EXPORT = 100_000
SOURCES = ("audit", "logins", "security", "errors", "system")
SYSTEM_SOURCES = ("api", "proxy", "tls", "backup", "database")
# Événements du journal d'audit affichés en orange ou en rouge
WARNING_ACTIONS = {
    "login_failed",
    "reauth_failed",
    "mfa_enable_failed",
    "radius_unreachable",
    "sso_failed",
    "sso_refused",
    "portal_login_failed",
    "login_new_ip",
}
ALERT_ACTIONS = {"login_locked", "account_locked", "ip_blocked", "break_glass", "tls_key_exported"}


def _aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


# --- Erreurs du serveur ------------------------------------------------------------------------

_queue: deque[dict] = deque(maxlen=5000)


class QueueHandler(logging.Handler):
    """Met en file les avertissements et erreurs, sans jamais bloquer ni lever d'exception."""

    def emit(self, record: logging.LogRecord) -> None:
        try:
            trace = None
            if record.exc_info:
                trace = logging.Formatter().formatException(record.exc_info)[-20_000:]
            _queue.append(
                {
                    "at": datetime.fromtimestamp(record.created, UTC),
                    "level": record.levelname.lower()[:10],
                    "logger": record.name[:80],
                    "message": record.getMessage()[:4000],
                    "method": getattr(record, "mm_method", None),
                    "path": (getattr(record, "mm_path", None) or None) and str(record.mm_path)[:300],
                    "ip": getattr(record, "mm_ip", None),
                    "trace": trace,
                }
            )
        except Exception:  # noqa: BLE001 - un journal ne doit jamais casser l'application
            self.handleError(record)


_handler: QueueHandler | None = None


def install_handler() -> None:
    global _handler
    if _handler is None:
        _handler = QueueHandler(level=logging.WARNING)
        logging.getLogger().addHandler(_handler)


async def flush_errors(db: AsyncSession) -> int:
    rows = []
    while _queue:
        rows.append(_queue.popleft())
    if rows:
        db.add_all(ServerLog(**r) for r in rows)
        await db.commit()
    return len(rows)


# --- Lecture, filtres ----------------------------------------------------------------------


def _level_of_action(action: str) -> str:
    if action in ALERT_ACTIONS:
        return "error"
    if action in WARNING_ACTIONS:
        return "warning"
    return "info"


def _like(text: str) -> str:
    return "%" + text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def _summary(a: AuditLog) -> str:
    """Ligne lisible : les valeurs simples de « après » (adresse visée, durée, fournisseur…)."""
    parts = [f"{k} : {v}" for k, v in (a.after or {}).items() if isinstance(v, str | int | float | bool)]
    text = ", ".join(parts)[:300]
    return text or a.object_type


def _audit_detail(a: AuditLog) -> dict:
    d: dict = {"objet": a.object_type}
    if a.object_id:
        d["identifiant"] = a.object_id
    if a.after:
        d["après"] = a.after
    if a.before:
        d["avant"] = a.before
    return d


def audit_entry(a: AuditLog, email: str | None) -> dict:
    return {
        "id": a.id,
        "at": _aware(a.at),
        "level": _level_of_action(a.action),
        "event": a.action,
        "who": email,
        "ip": a.ip,
        "agent": None,
        "message": _summary(a),
        "detail": _audit_detail(a),
    }


def login_entry(r: LoginAttempt) -> dict:
    return {
        "id": r.id,
        "at": _aware(r.at),
        "level": "warning" if r.result in ("failed", "blocked") else "info",
        "event": r.result,
        "who": r.email or None,
        "ip": r.ip,
        "agent": r.user_agent,
        "message": r.source or "",
        "detail": None,
    }


def error_entry(r: ServerLog) -> dict:
    detail = {k: v for k, v in (("method", r.method), ("path", r.path), ("trace", r.trace)) if v}
    return {
        "id": r.id,
        "at": _aware(r.at),
        "level": r.level,
        "event": r.logger,
        "who": None,
        "ip": r.ip,
        "agent": None,
        "message": r.message,
        "detail": detail or None,
    }


class Filters:
    def __init__(
        self,
        *,
        since: datetime | None = None,
        until: datetime | None = None,
        q: str = "",
        who: str = "",
        ip: str = "",
        event: str = "",
        level: str = "",
        before_id: int | None = None,
    ) -> None:
        self.since, self.until = _aware(since), _aware(until)
        self.q, self.who, self.ip = q.strip()[:200], who.strip().lower()[:254], ip.strip()[:45]
        self.event, self.level, self.before_id = event.strip()[:64], level.strip()[:10], before_id


async def query(
    db: AsyncSession, source: str, f: Filters, limit: int, security_actions: tuple[str, ...] = ()
) -> list[dict]:
    if source in ("audit", "security"):
        stmt = select(AuditLog, User.email).outerjoin(User, User.id == AuditLog.user_id)
        col_at, col_id = AuditLog.at, AuditLog.id
        if source == "security":
            stmt = stmt.where(AuditLog.action.in_(security_actions))
        if f.event:
            stmt = stmt.where(AuditLog.action == f.event)
        if f.who:
            stmt = stmt.where(func.lower(User.email).like(_like(f.who), escape="\\"))
        if f.ip:
            stmt = stmt.where(AuditLog.ip == f.ip)
        if f.level == "error":
            stmt = stmt.where(AuditLog.action.in_(ALERT_ACTIONS))
        elif f.level == "warning":
            stmt = stmt.where(AuditLog.action.in_(ALERT_ACTIONS | WARNING_ACTIONS))
        if f.q:
            pat = _like(f.q.lower())
            stmt = stmt.where(
                or_(
                    func.lower(AuditLog.action).like(pat, escape="\\"),
                    func.lower(AuditLog.object_type).like(pat, escape="\\"),
                    func.lower(func.coalesce(AuditLog.object_id, "")).like(pat, escape="\\"),
                    func.lower(func.coalesce(AuditLog.ip, "")).like(pat, escape="\\"),
                    func.lower(func.coalesce(User.email, "")).like(pat, escape="\\"),
                    func.lower(cast(AuditLog.after, String)).like(pat, escape="\\"),
                )
            )
        make = audit_entry
    elif source == "logins":
        stmt = select(LoginAttempt)
        col_at, col_id = LoginAttempt.at, LoginAttempt.id
        if f.event:
            stmt = stmt.where(LoginAttempt.result == f.event)
        if f.who:
            stmt = stmt.where(LoginAttempt.email.like(_like(f.who), escape="\\"))
        if f.ip:
            stmt = stmt.where(LoginAttempt.ip == f.ip)
        if f.level in ("warning", "error"):
            stmt = stmt.where(LoginAttempt.result.in_(("failed", "blocked")))
        if f.q:
            pat = _like(f.q.lower())
            stmt = stmt.where(
                or_(
                    LoginAttempt.email.like(pat, escape="\\"),
                    func.lower(func.coalesce(LoginAttempt.ip, "")).like(pat, escape="\\"),
                    func.lower(func.coalesce(LoginAttempt.user_agent, "")).like(pat, escape="\\"),
                    func.lower(func.coalesce(LoginAttempt.source, "")).like(pat, escape="\\"),
                )
            )
        make = None
    elif source == "errors":
        stmt = select(ServerLog)
        col_at, col_id = ServerLog.at, ServerLog.id
        if f.event:
            stmt = stmt.where(ServerLog.logger == f.event)
        if f.ip:
            stmt = stmt.where(ServerLog.ip == f.ip)
        if f.level == "error":
            stmt = stmt.where(ServerLog.level.in_(("error", "critical")))
        elif f.level == "warning":
            stmt = stmt.where(ServerLog.level.in_(("warning", "error", "critical")))
        if f.q:
            pat = _like(f.q.lower())
            stmt = stmt.where(
                or_(
                    func.lower(ServerLog.message).like(pat, escape="\\"),
                    func.lower(ServerLog.logger).like(pat, escape="\\"),
                    func.lower(func.coalesce(ServerLog.path, "")).like(pat, escape="\\"),
                    func.lower(func.coalesce(ServerLog.trace, "")).like(pat, escape="\\"),
                )
            )
        make = None
    else:
        raise ValueError(source)
    if f.since:
        stmt = stmt.where(col_at >= f.since)
    if f.until:
        stmt = stmt.where(col_at <= f.until)
    if f.before_id:
        stmt = stmt.where(col_id < f.before_id)
    stmt = stmt.order_by(col_id.desc()).limit(limit)
    result = await db.execute(stmt)
    if make is not None:
        return [make(a, email) for a, email in result.all()]
    rows = result.scalars().all()
    return [login_entry(r) if source == "logins" else error_entry(r) for r in rows]


async def counts(db: AsyncSession, since: datetime) -> dict[str, int]:
    """Chiffres du bandeau de l'onglet : échecs, blocages et erreurs depuis `since`."""
    failed = (
        await db.execute(select(func.count()).where(LoginAttempt.result.in_(("failed",)), LoginAttempt.at >= since))
    ).scalar_one()
    blocked = (
        await db.execute(select(func.count()).where(LoginAttempt.result.in_(("blocked",)), LoginAttempt.at >= since))
    ).scalar_one()
    locks = (
        await db.execute(
            select(func.count()).where(
                AuditLog.action.in_(("login_locked", "account_locked", "ip_blocked")), AuditLog.at >= since
            )
        )
    ).scalar_one()
    errors = (
        await db.execute(select(func.count()).where(ServerLog.level.in_(("error", "critical")), ServerLog.at >= since))
    ).scalar_one()
    return {"failed": failed, "blocked": blocked, "locks": locks, "errors": errors}


# --- Export ------------------------------------------------------------------------------------

CSV_COLUMNS = ("at", "level", "event", "who", "ip", "agent", "message", "detail")


def _cell(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.astimezone(UTC).isoformat()
    if isinstance(value, dict | list):
        value = json.dumps(value, ensure_ascii=False, default=str)
    text = str(value)
    # Un tableur exécuterait une cellule qui commence par =, +, - ou @ (injection de formule)
    if text[:1] in ("=", "+", "-", "@", "\t", "\r"):
        text = "'" + text
    return text


def to_csv(entries: list[dict]) -> str:
    import csv
    import io

    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";", lineterminator="\r\n")
    w.writerow(CSV_COLUMNS)
    for e in entries:
        w.writerow([_cell(e.get(c)) for c in CSV_COLUMNS])
    # BOM : Excel reconnaît l'UTF-8 et garde les accents
    return "\ufeff" + buf.getvalue()


def to_json(entries: list[dict]) -> str:
    return json.dumps(
        [{**e, "at": e["at"].astimezone(UTC).isoformat() if e.get("at") else None} for e in entries],
        ensure_ascii=False,
        default=str,
        indent=1,
    )


# --- Syslog / SIEM -------------------------------------------------------------------------

SEVERITY = {"critical": 2, "error": 3, "warning": 4, "info": 6, "debug": 7}
CEF_SEVERITY = {"critical": 10, "error": 8, "warning": 5, "info": 3, "debug": 1}
VERSION = "0.1.0"
SD_ID = "mm@32473"  # numéro d'entreprise réservé à la documentation (RFC 5612)


def _sd_value(v: str) -> str:
    return v.replace("\\", "\\\\").replace('"', '\\"').replace("]", "\\]")


def _cef_header(v: str) -> str:
    return v.replace("\\", "\\\\").replace("|", "\\|")


def _cef_ext(v: str) -> str:
    return v.replace("\\", "\\\\").replace("=", "\\=").replace("\r", " ").replace("\n", " ")


def _msgid(event: str) -> str:
    return re.sub(r"[^!-~]", "_", event or "-")[:32] or "-"


def hostname() -> str:
    return re.sub(r"[^!-~]", "", get_settings().domain or socket.gethostname())[:255] or "-"


def format_entry(cfg: custom.Syslog, source: str, e: dict, host: str | None = None) -> str:
    host = host or hostname()
    level = e.get("level") or "info"
    pri = cfg.facility * 8 + SEVERITY.get(level, 6)
    at = (e.get("at") or datetime.now(UTC)).astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    head = f"<{pri}>1 {at} {host} mind-mapper - {_msgid(e.get('event') or '')}"
    detail = e.get("detail")
    if cfg.format == "json":
        body = json.dumps(
            {
                "source": source,
                **{k: e.get(k) for k in ("event", "level", "who", "ip", "agent", "message")},
                "detail": detail,
                "at": at,
            },
            ensure_ascii=False,
            default=str,
        )
        return f"{head} - {body}"
    if cfg.format == "cef":
        ext = {
            "rt": str(int((e.get("at") or datetime.now(UTC)).timestamp() * 1000)),
            "src": e.get("ip") or "",
            "suser": e.get("who") or "",
            "requestClientApplication": e.get("agent") or "",
            "cs1Label": "source",
            "cs1": source,
            "msg": (e.get("message") or "")
            + (" " + json.dumps(detail, ensure_ascii=False, default=str) if detail else ""),
        }
        extension = " ".join(f"{k}={_cef_ext(str(v))}" for k, v in ext.items() if v)
        cef = (
            f"CEF:0|LAB-INF0|Mind Mapper|{VERSION}|{_cef_header(e.get('event') or '-')}|"
            f"{_cef_header(e.get('event') or '-')}|{CEF_SEVERITY.get(level, 3)}|{extension}"
        )
        return f"{head} - {cef}"
    params = {"source": source, "user": e.get("who"), "ip": e.get("ip")}
    sd = "[" + SD_ID + "".join(f' {k}="{_sd_value(str(v))}"' for k, v in params.items() if v) + "]"
    msg = e.get("message") or ""
    if detail:
        msg += " " + json.dumps(detail, ensure_ascii=False, default=str)
    return f"{head} {sd} \ufeff{msg}"


def _tls_context(cfg: custom.Syslog) -> ssl.SSLContext:
    ctx = ssl.create_default_context()
    if cfg.ca_pem.strip():
        ctx.load_verify_locations(cadata=cfg.ca_pem)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    return ctx


def send(cfg: custom.Syslog, lines: list[str], timeout: float = 5.0) -> None:
    """Envoie les lignes (bloquant : à appeler hors de la boucle d'événements). Lève OSError en cas d'échec."""
    if not lines:
        return
    if cfg.protocol == "udp":
        infos = socket.getaddrinfo(cfg.host, cfg.port, type=socket.SOCK_DGRAM)
        family, _, _, _, addr = infos[0]
        with socket.socket(family, socket.SOCK_DGRAM) as s:
            s.settimeout(timeout)
            for line in lines:
                s.sendto(line.encode()[:8192], addr)
        return
    with socket.create_connection((cfg.host, cfg.port), timeout=timeout) as raw:
        sock: socket.socket | ssl.SSLSocket = raw
        if cfg.protocol == "tls":
            sock = _tls_context(cfg).wrap_socket(raw, server_hostname=cfg.host)
        try:
            for line in lines:
                data = line.encode()
                if cfg.protocol == "tls":
                    # RFC 5425 : longueur en tête de chaque message
                    sock.sendall(str(len(data)).encode() + b" " + data)
                else:
                    sock.sendall(data.replace(b"\n", b" ") + b"\n")
        finally:
            if sock is not raw:
                sock.close()


_FORWARD = {"audit": AuditLog, "logins": LoginAttempt, "errors": ServerLog}
_last_warning = 0.0


async def reset_cursors(db: AsyncSession) -> None:
    """Après un changement de réglage : on repart des lignes à venir, sans renvoyer l'historique."""
    await db.execute(delete(LogCursor))


async def forward(db: AsyncSession) -> int:
    """Envoie au syslog les lignes apparues depuis le dernier tour. Renvoie le nombre de lignes envoyées."""
    global _last_warning
    cfg = (await custom.load(db, "logs")).syslog
    if not cfg.enabled or not cfg.host:
        return 0
    sent = 0
    for source in cfg.sources:
        model = _FORWARD[source]
        cur = await db.get(LogCursor, source)
        if cur is None:
            top = (await db.execute(select(func.coalesce(func.max(model.id), 0)))).scalar_one()
            db.add(LogCursor(source=source, last_id=top))
            try:
                await db.commit()
            except IntegrityError:
                await db.rollback()
            continue
        old = cur.last_id
        if source == "audit":
            res = await db.execute(
                select(AuditLog, User.email)
                .outerjoin(User, User.id == AuditLog.user_id)
                .where(AuditLog.id > old)
                .order_by(AuditLog.id)
                .limit(500)
            )
            entries = [audit_entry(a, email) for a, email in res.all()]
        else:
            rows = (await db.execute(select(model).where(model.id > old).order_by(model.id).limit(500))).scalars().all()
            entries = [login_entry(r) if source == "logins" else error_entry(r) for r in rows]
        if not entries:
            continue
        new = entries[-1]["id"]
        taken = await db.execute(
            update(LogCursor).where(LogCursor.source == source, LogCursor.last_id == old).values(last_id=new)
        )
        await db.commit()
        if taken.rowcount != 1:
            continue  # un autre processus s'en occupe
        host = hostname()
        lines = [format_entry(cfg, source, e, host) for e in entries]
        try:
            await asyncio.to_thread(send, cfg, lines)
            sent += len(lines)
        except (OSError, ssl.SSLError, ValueError) as exc:
            # Rien n'est perdu : le curseur revient en arrière, nouvel essai au tour suivant.
            await db.execute(
                update(LogCursor).where(LogCursor.source == source, LogCursor.last_id == new).values(last_id=old)
            )
            await db.commit()
            if time.monotonic() - _last_warning > 600:
                _last_warning = time.monotonic()
                log.warning("Serveur syslog %s:%s injoignable (%s)", cfg.host, cfg.port, exc)
            break
    return sent


async def prune(db: AsyncSession) -> None:
    """Conservation : connexions et erreurs. Le journal d'audit, lui, est élagué par la sauvegarde
    nocturne (compte postgres), car le compte de l'application n'a pas le droit d'y effacer."""
    cfg = await custom.load(db, "logs")
    await bruteforce.prune(db, cfg.logins_days)
    await db.execute(delete(ServerLog).where(ServerLog.at < datetime.now(UTC) - timedelta(days=cfg.errors_days)))
    await db.commit()


async def tick(maker: async_sessionmaker, *, do_prune: bool = False) -> None:
    async with maker() as db:
        await flush_errors(db)
        await forward(db)
        if do_prune:
            await prune(db)


async def loop(maker: async_sessionmaker) -> None:
    await asyncio.sleep(2 + secrets.randbelow(5))
    last_prune = 0.0
    while True:
        try:
            now = time.monotonic()
            await tick(maker, do_prune=now - last_prune > PRUNE_EVERY)
            if now - last_prune > PRUNE_EVERY:
                last_prune = now
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001 - base momentanément indisponible : on réessaie au tour suivant
            log.exception("boucle des journaux")
        await asyncio.sleep(TICK_SECONDS)


# --- Journaux système (par le service root mind-mapper-journaux) ------------------------------


class SystemUnavailable(Exception):
    pass


PRIORITIES = {"error": 3, "warning": 4, "info": 6, "": 6, "debug": 7}


def _write_private(path: Path, content: str) -> None:
    tmp = path.with_name(path.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "w") as fh:
        fh.write(content)
    os.replace(tmp, path)


def _journal_message(v: Any) -> str:
    if isinstance(v, list):  # message non UTF-8 : journalctl le donne en octets
        try:
            return bytes(v).decode("utf-8", "replace")
        except (TypeError, ValueError):
            return ""
    return str(v or "")


def parse_journal(text: str, source: str) -> list[dict]:
    out: list[dict] = []
    for i, line in enumerate(text.splitlines()):
        line = line.strip()
        if not line:
            continue
        try:
            o = json.loads(line)
        except ValueError:
            continue
        if "error" in o and len(o) == 1:
            raise SystemUnavailable(str(o["error"])[:300])
        try:
            at = datetime.fromtimestamp(int(o.get("__REALTIME_TIMESTAMP", "0")) / 1_000_000, UTC)
        except (TypeError, ValueError):
            continue
        prio = int(o.get("PRIORITY", 6)) if str(o.get("PRIORITY", "6")).isdigit() else 6
        level = "error" if prio <= 3 else "warning" if prio == 4 else "info" if prio <= 6 else "debug"
        unit = o.get("_SYSTEMD_UNIT") or o.get("SYSLOG_IDENTIFIER") or source
        out.append(
            {
                "id": f"{source}-{i}",
                "at": at,
                "level": level,
                "event": str(unit)[:80],
                "who": None,
                "ip": None,
                "agent": None,
                "message": _journal_message(o.get("MESSAGE"))[:4000],
                "detail": None,
            }
        )
    out.sort(key=lambda e: e["at"], reverse=True)
    return out


async def system(source: str, *, lines: int, since: datetime | None, level: str, timeout: float = 15.0) -> list[dict]:
    if source not in SYSTEM_SOURCES:
        raise ValueError(source)
    d = Path(get_settings().journal_dir)
    if not d.is_dir() or not os.access(d, os.W_OK):
        raise SystemUnavailable(
            "Journaux système indisponibles : le service mind-mapper-journaux n'est pas installé sur ce serveur "
            "(relancez l'installation pour l'ajouter)"
        )
    rid = secrets.token_hex(8)
    req = f"source={source}\nlines={max(1, min(lines, 5000))}\npriority={PRIORITIES.get(level, 6)}\n"
    if since is not None:
        req += f"since=@{int(since.timestamp())}\n"
    demande, reponse = d / f"demande-{rid}.json", d / f"reponse-{rid}.json"
    _write_private(demande, req)
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if reponse.exists():
            try:
                text = reponse.read_text(encoding="utf-8", errors="replace")
            finally:
                reponse.unlink(missing_ok=True)
            return parse_journal(text, source)
        await asyncio.sleep(0.25)
    demande.unlink(missing_ok=True)
    raise SystemUnavailable(
        "Le service mind-mapper-journaux n'a pas répondu : voir « systemctl status mind-mapper-journaux »"
    )
