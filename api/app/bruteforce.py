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

Les seuils se règlent dans l'écran Sécurité (rubrique « lockout » de app_setting), avec
les valeurs d'api.env comme point de départ. En option, après un certain nombre de séries
d'échecs, l'identifiant est verrouillé pour de bon (table account_lock) : il faut alors un
administrateur, ou la commande de secours sur le serveur, pour le rouvrir.
"""

from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from . import custom
from .models import AccountLock, LoginAttempt

LOOKBACK_DAYS = 7
# Attente renvoyée pour un identifiant verrouillé jusqu'à l'intervention d'un administrateur
PERMANENT = 10**9


async def policy(db: AsyncSession) -> custom.Lockout:
    return await custom.load(db, "lockout")


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def normalize(email: str) -> str:
    return (email or "").strip().lower()[:254]


async def _since_reset(
    db: AsyncSession, column, value, floor: datetime, results: tuple[str, ...] = ("ok", "reset")
) -> datetime:
    q = select(func.max(LoginAttempt.at)).where(
        column == value, LoginAttempt.result.in_(results), LoginAttempt.at >= floor
    )
    last = (await db.execute(q)).scalar_one_or_none()
    return max(_aware(last), floor) if last else floor


async def _failures(db: AsyncSession, column, value, since: datetime) -> tuple[int, datetime | None]:
    q = select(func.count(), func.max(LoginAttempt.at)).where(
        column == value, LoginAttempt.result == "failed", LoginAttempt.at > since
    )
    count, last = (await db.execute(q)).one()
    return count, (_aware(last) if last else None)


async def _series(db: AsyncSession, email: str, pol: custom.Lockout, now: datetime) -> tuple[int, int, datetime | None]:
    """(échecs depuis le dernier succès ou déblocage, séries complètes, dernier échec)."""
    since = await _since_reset(db, LoginAttempt.email, email, now - timedelta(days=LOOKBACK_DAYS))
    count, last = await _failures(db, LoginAttempt.email, email, since)
    return count, count // pol.max_failures, last


async def email_wait(
    db: AsyncSession, email: str, now: datetime | None = None, pol: custom.Lockout | None = None
) -> int:
    """Secondes à attendre avant un nouvel essai sur cet identifiant (0 si libre, PERMANENT si
    seul un administrateur peut le rouvrir)."""
    if await db.get(AccountLock, email) is not None:
        return PERMANENT
    pol = pol or await policy(db)
    now = now or datetime.now(UTC)
    count, series, last = await _series(db, email, pol, now)
    if series == 0 or last is None:
        return 0
    minutes = pol.lock_minutes
    if pol.progressive:
        minutes = min(pol.lock_minutes * 2 ** (series - 1), pol.max_minutes)
    return max(0, int((last + timedelta(minutes=minutes) - now).total_seconds()))


async def ip_wait(
    db: AsyncSession, ip: str | None, now: datetime | None = None, pol: custom.Lockout | None = None
) -> int:
    """Blocage de l'adresse : trop d'échecs dans une fenêtre qui se termine au dernier échec."""
    if not ip:
        return 0
    pol = pol or await policy(db)
    now = now or datetime.now(UTC)
    window = timedelta(minutes=pol.ip_window_minutes)
    lock = timedelta(minutes=pol.ip_lock_minutes)
    # Seul un déblocage par l'administrateur remet le compteur de l'adresse à zéro : une connexion
    # réussie à son propre compte ne doit pas permettre d'enchaîner les essais sur ceux des autres.
    since = await _since_reset(db, LoginAttempt.ip, ip, now - window - lock, ("reset",))
    _, last = await _failures(db, LoginAttempt.ip, ip, since)
    if last is None:
        return 0
    count, _ = await _failures(db, LoginAttempt.ip, ip, max(since, last - window))
    if count < pol.ip_max_failures:
        return 0
    return max(0, int((last + lock - now).total_seconds()))


async def wait(db: AsyncSession, email: str, ip: str | None) -> int:
    pol = await policy(db)
    return max(await email_wait(db, email, pol=pol), await ip_wait(db, ip, pol=pol))


async def record(
    db: AsyncSession,
    email: str,
    ip: str | None,
    result: str,
    *,
    agent: str | None = None,
    source: str | None = None,
) -> None:
    db.add(
        LoginAttempt(
            email=email,
            ip=ip,
            result=result,
            at=datetime.now(UTC),
            user_agent=(agent or None) and agent[:300],
            source=source,
        )
    )
    await db.flush()


async def escalate(db: AsyncSession, email: str, ip: str | None) -> bool:
    """Après un échec : pose le verrouillage permanent si le réglage l'exige. True s'il vient d'être posé."""
    pol = await policy(db)
    if not pol.permanent_after or not email or await db.get(AccountLock, email) is not None:
        return False
    count, series, _ = await _series(db, email, pol, datetime.now(UTC))
    if series < pol.permanent_after:
        return False
    db.add(AccountLock(email=email, ip=ip, failures=count, locked_at=datetime.now(UTC)))
    await db.flush()
    return True


async def unlock(db: AsyncSession, email: str) -> bool:
    """Rouvre un identifiant (blocage temporaire et verrouillage permanent). True s'il était verrouillé pour de bon."""
    lock = await db.get(AccountLock, email)
    if lock is not None:
        await db.delete(lock)
    await record(db, email, None, "reset")
    return lock is not None


async def prune(db: AsyncSession, days: int | None = None) -> None:
    if days is None:
        days = (await custom.load(db, "logs")).logins_days
    await db.execute(delete(LoginAttempt).where(LoginAttempt.at < datetime.now(UTC) - timedelta(days=days)))


async def blocked_now(db: AsyncSession) -> dict[str, list[dict]]:
    """Identifiants et adresses actuellement bloqués, pour l'écran de sécurité."""
    pol = await policy(db)
    now = datetime.now(UTC)
    floor = now - timedelta(days=LOOKBACK_DAYS)
    failed = LoginAttempt.result == "failed"
    emails = set(
        (await db.execute(select(LoginAttempt.email).where(failed, LoginAttempt.at >= floor).distinct()))
        .scalars()
        .all()
    )
    locks = {lk.email: lk for lk in (await db.execute(select(AccountLock))).scalars()}
    ip_floor = now - timedelta(minutes=pol.ip_window_minutes + pol.ip_lock_minutes)
    ips = (
        (await db.execute(select(LoginAttempt.ip).where(failed, LoginAttempt.at >= ip_floor).distinct()))
        .scalars()
        .all()
    )
    out: dict[str, list[dict]] = {"emails": [], "ips": []}
    for e in sorted(emails | set(locks)):
        w = await email_wait(db, e, now, pol)
        if not w:
            continue
        count, _, last = await _series(db, e, pol, now)
        last_ip = (
            await db.execute(
                select(LoginAttempt.ip)
                .where(LoginAttempt.email == e, LoginAttempt.result == "failed")
                .order_by(LoginAttempt.at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        lock = locks.get(e)
        out["emails"].append(
            {
                "value": e,
                "seconds": w,
                "permanent": lock is not None,
                "failures": max(count, lock.failures if lock else 0),
                "last_ip": last_ip or (lock.ip if lock else None),
                "since": _aware(lock.locked_at) if lock and lock.locked_at else last,
            }
        )
    for ip in ips:
        w = await ip_wait(db, ip, now, pol)
        if w:
            out["ips"].append(
                {"value": ip, "seconds": w, "permanent": False, "failures": 0, "last_ip": ip, "since": None}
            )
    return out


def retry_after(seconds: int) -> str:
    """En-tête Retry-After : une heure pour un verrouillage permanent (rien ne sert de réessayer avant)."""
    return str(3600 if seconds >= PERMANENT else max(1, seconds))


def wait_message(seconds: int) -> str:
    if seconds >= PERMANENT:
        return "Compte verrouillé après trop d'échecs. Un administrateur doit le déverrouiller."
    minutes = max(1, -(-seconds // 60))
    return f"Trop de tentatives. Réessayez dans {minutes} minute{'s' if minutes > 1 else ''}."
