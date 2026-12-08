"""Accès de secours en ligne de commande : assistant pas à pas et effets en base."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app import breakglass, bruteforce, cli
from app.db import Base
from app.models import AuditLog, LoginAttempt, User, UserSession
from app.security import hash_password, verify_password

GOOD = "Cheval-Batterie-Agrafe-42"
SECRET = "JBSWY3DPEHPK3PXP"  # noqa: S105  (secret TOTP de test)


@pytest.fixture
async def maker(monkeypatch):
    engine = create_async_engine("sqlite+aiosqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    m = async_sessionmaker(engine, expire_on_commit=False)
    monkeypatch.setattr(cli, "SessionLocal", m)
    yield m
    await engine.dispose()


async def _admin(maker, email="chef@mm.lan", mfa=True, **kw) -> User:
    async with maker() as db:
        u = User(
            email=email,
            display_name="Chef",
            password_hash=hash_password("Ancien-mot-de-passe-1"),
            is_admin=True,
            mfa_secret=SECRET if mfa else None,
            **kw,
        )
        db.add(u)
        await db.flush()
        expires = datetime.now(UTC) + timedelta(hours=1)
        db.add(UserSession(token_hash="a" * 64, user_id=u.id, csrf_token="x" * 64, expires_at=expires))  # noqa: S106
        for _ in range(6):
            db.add(LoginAttempt(email=email, ip="203.0.113.9", result="failed", at=datetime.now(UTC)))
        for _ in range(25):
            db.add(LoginAttempt(email="x@y", ip="198.51.100.7", result="failed", at=datetime.now(UTC)))
        await db.commit()
        return u


def _wizard(admins, blocked, answers, secrets=()):
    answers, secrets, said = list(answers), list(secrets), []

    def ask(prompt):
        said.append(prompt)
        return answers.pop(0)

    def secret(prompt):
        said.append(prompt)
        return secrets.pop(0)

    w = breakglass.Wizard(admins, blocked, ask=ask, secret=secret, say=said.append)
    return w, said


def test_retour_arriere_a_chaque_question():
    a = User(email="a@mm.lan", display_name="A", mfa_secret=SECRET, is_admin=True)
    b = User(email="b@mm.lan", display_name="B", mfa_secret=None, is_admin=True)
    blocked = [{"value": "203.0.113.9", "seconds": 60}]
    w, _ = _wizard(
        [a, b],
        blocked,
        # compte 1, saisir, retour au choix du mode (mot de passe vide), retour au compte,
        # compte 2, générer, (TOTP absent : question sautée), IP : retour, (on revient au mode),
        # générer, IP non, récapitulatif : retour, IP oui, valider
        ["1", "2", "<", "b@mm.lan", "1", "<", "1", "n", "<", "o", "o"],
        [""],
    )
    c = w.run()
    assert c.user is b and c.generate and c.force_change and not c.reset_mfa
    assert c.unblock_ips == ["203.0.113.9"]


def test_quitter_ne_modifie_rien():
    a = User(email="a@mm.lan", display_name="A", is_admin=True)
    w, _ = _wizard([a], [], ["", "q"])
    with pytest.raises(breakglass.Abandon):
        w.run()


def test_mot_de_passe_saisi_verifie_et_confirme():
    a = User(email="a@mm.lan", display_name="A", mfa_secret=SECRET, is_admin=True)
    w, said = _wizard([a], [], ["", "2", "n", "o", "o"], ["court", GOOD, "autre-chose-encore", GOOD, GOOD])
    c = w.run()
    assert c.password == GOOD and not c.generate and not c.force_change and c.reset_mfa
    assert any("Refusé" in s for s in said) and any("correspondent pas" in s for s in said)


async def test_secours_debloque_tout_et_trace(maker):
    u = await _admin(maker)
    async with maker() as db:
        assert await bruteforce.email_wait(db, "chef@mm.lan") > 0
        user = await db.get(User, u.id)
        c = breakglass.Choices(user=user, generate=True, reset_mfa=True, unblock_ips=["198.51.100.7"])
        r = await breakglass.apply(db, user, c)
        await db.commit()
    assert r.password and r.sessions_closed == 1 and r.mfa_reset
    async with maker() as db:
        user = await db.get(User, u.id)
        assert verify_password(r.password, user.password_hash)
        assert user.must_change_password and user.mfa_secret is None and user.must_enroll_mfa
        assert await bruteforce.email_wait(db, "chef@mm.lan") == 0
        assert await bruteforce.ip_wait(db, "198.51.100.7") == 0
        assert (await db.execute(select(UserSession))).first() is None
        log = (await db.execute(select(AuditLog))).scalar_one()
        assert log.action == "break_glass" and log.object_id == str(u.id)
        assert r.password not in str(log.after) and log.after["double authentification"] == "retirée"


async def test_mot_de_passe_definitif_garde_le_totp(maker):
    u = await _admin(maker)
    async with maker() as db:
        user = await db.get(User, u.id)
        c = breakglass.Choices(user=user, generate=False, password=GOOD, force_change=False)
        r = await breakglass.apply(db, user, c)
        await db.commit()
    assert r.password is None
    async with maker() as db:
        user = await db.get(User, u.id)
        assert verify_password(GOOD, user.password_hash) and not user.must_change_password
        assert user.mfa_secret and not user.must_enroll_mfa and user.password_changed_at


async def test_compte_radius_refuse(maker):
    async with maker() as db:
        u = User(email="d@corp.local", display_name="D", is_admin=True, auth_source="radius")
        db.add(u)
        await db.commit()
        assert await breakglass.local_admins(db) == []
        with pytest.raises(ValueError):
            await breakglass.apply(db, u, breakglass.Choices(user=u))


async def test_reset_admin_option_reset_mfa(maker, capsys):
    u = await _admin(maker)
    await cli.reset_admin("chef@mm.lan", "--reset-mfa")
    assert "ADMIN_TEMP_PASSWORD=" in capsys.readouterr().out
    async with maker() as db:
        user = await db.get(User, u.id)
        assert user.mfa_secret is None and user.must_enroll_mfa
        assert await bruteforce.email_wait(db, "chef@mm.lan") == 0


async def test_secours_refuse_sans_terminal(maker, monkeypatch):
    monkeypatch.setattr("sys.stdin.isatty", lambda: False)
    with pytest.raises(SystemExit):
        await cli.secours()
