"""Protection contre la force brute sur la connexion et les ressaisies de mot de passe.

Deux compteurs indépendants, tenus en base pour être partagés entre les processus de l'API :

- par identifiant saisi, qu'un compte existe ou non, pour ne pas révéler quelles adresses
  existent : après N échecs, blocage de login_lock_minutes, puis le double à chaque nouvelle
  série de N échecs (verrouillage progressif), plafonné à login_lock_max_minutes ;
- par adresse IP, tous identifiants confondus, contre la pulvérisation de mots de passe
  (un mot de passe essayé sur beaucoup de comptes).

Une connexion réussie remet le compteur de l'identifiant à zéro. Un administrateur peut
aussi débloquer un compte ou une adresse depuis l'interface : on inscrit alors une ligne
« reset » qui sert de point de départ au comptage.
"""

from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from .config import get_settings
from .models import LoginAttempt

KEEP_DAYS = 30
LOOKBACK_DAYS = 7


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def normalize(email: str) -> str:
    return (email or "").strip().lower()[:254]


async def _since_reset(db: AsyncSession, column, value, floor: datetime) -> datetime:
    q = select(func.max(LoginAttempt.at)).where(
        column == value, LoginAttempt.result.in_(("ok", "reset")), LoginAttempt.at >= floor
    )
    last = (await db.execute(q)).scalar_one_or_none()
    return max(_aware(last), floor) if last else floor


async def _failures(db: AsyncSession, column, value, since: datetime) -> tuple[int, datetime | None]:
    q = select(func.count(), func.max(LoginAttempt.at)).where(
        column == value, LoginAttempt.result == "failed", LoginAttempt.at > since
    )
    count, last = (await db.execute(q)).one()
    return count, (_aware(last) if last else None)


async def email_wait(db: AsyncSession, email: str, now: datetime | None = None) -> int:
    """Secondes à attendre avant un nouvel essai sur cet identifiant (0 si libre)."""
    cfg = get_settings()
    now = now or datetime.now(UTC)
    since = await _since_reset(db, LoginAttempt.email, email, now - timedelta(days=LOOKBACK_DAYS))
    count, last = await _failures(db, LoginAttempt.email, email, since)
    if count < cfg.login_max_failures or last is None:
        return 0
    series = count // cfg.login_max_failures
    minutes = min(cfg.login_lock_minutes * 2 ** (series - 1), cfg.login_lock_max_minutes)
    return max(0, int((last + timedelta(minutes=minutes) - now).total_seconds()))


async def ip_wait(db: AsyncSession, ip: str | None, now: datetime | None = None) -> int:
    """Blocage de l'adresse : trop d'échecs dans une fenêtre qui se termine au dernier échec."""
    if not ip:
        return 0
    cfg = get_settings()
    now = now or datetime.now(UTC)
    window = timedelta(minutes=cfg.login_ip_window_minutes)
    lock = timedelta(minutes=cfg.login_ip_lock_minutes)
    since = await _since_reset(db, LoginAttempt.ip, ip, now - window - lock)
    _, last = await _failures(db, LoginAttempt.ip, ip, since)
    if last is None:
        return 0
    count, _ = await _failures(db, LoginAttempt.ip, ip, max(since, last - window))
    if count < cfg.login_ip_max_failures:
        return 0
    return max(0, int((last + lock - now).total_seconds()))


async def wait(db: AsyncSession, email: str, ip: str | None) -> int:
    return max(await email_wait(db, email), await ip_wait(db, ip))


async def record(db: AsyncSession, email: str, ip: str | None, result: str) -> None:
    db.add(LoginAttempt(email=email, ip=ip, result=result, at=datetime.now(UTC)))
    await db.flush()


async def prune(db: AsyncSession) -> None:
    await db.execute(delete(LoginAttempt).where(LoginAttempt.at < datetime.now(UTC) - timedelta(days=KEEP_DAYS)))


async def blocked_now(db: AsyncSession) -> dict[str, list[dict]]:
    """Identifiants et adresses actuellement bloqués, pour l'écran de sécurité."""
    cfg = get_settings()
    now = datetime.now(UTC)
    floor = now - timedelta(days=LOOKBACK_DAYS)
    failed = LoginAttempt.result == "failed"
    emails = (
        (await db.execute(select(LoginAttempt.email).where(failed, LoginAttempt.at >= floor).distinct()))
        .scalars()
        .all()
    )
    ip_floor = now - timedelta(minutes=cfg.login_ip_window_minutes + cfg.login_ip_lock_minutes)
    ips = (
        (await db.execute(select(LoginAttempt.ip).where(failed, LoginAttempt.at >= ip_floor).distinct()))
        .scalars()
        .all()
    )
    out: dict[str, list[dict]] = {"emails": [], "ips": []}
    for e in emails:
        w = await email_wait(db, e, now)
        if w:
            out["emails"].append({"value": e, "seconds": w})
    for ip in ips:
        w = await ip_wait(db, ip, now)
        if w:
            out["ips"].append({"value": ip, "seconds": w})
    return out


def wait_message(seconds: int) -> str:
    minutes = max(1, -(-seconds // 60))
    return f"Trop de tentatives. Réessayez dans {minutes} minute{'s' if minutes > 1 else ''}."
