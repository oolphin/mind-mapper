"""Onglet Journaux et verrouillage des comptes réglable depuis l'interface."""

import asyncio
import csv
import io
import json
import logging
import socket
import threading
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app import logs
from app.config import get_settings
from app.db import get_db
from app.main import app
from app.models import AccountLock, AuditLog, LoginAttempt, Notification, ServerLog, User

from .conftest import PASSWORD, login


def client(ip: str = "203.0.113.20") -> AsyncClient:
    return AsyncClient(
        transport=ASGITransport(app=app, client=(ip, 4000)),
        base_url="http://test",
        headers={"User-Agent": "Navigateur-de-test/1.0"},
    )


async def db_session():
    gen = app.dependency_overrides[get_db]()
    return gen, await gen.__anext__()


async def attempt(c: AsyncClient, email: str, password: str = "mauvais-mot-de-passe"):  # noqa: S107
    return await c.post("/api/auth/login", json={"email": email, "password": password})


async def admin():
    c, csrf = await login("admin")
    return c, {"X-CSRF-Token": csrf}


async def set_lockout(c, h, **changes):
    current = (await c.get("/api/admin/security")).json()["lockout"]
    r = await c.put("/api/admin/security/lockout", json={"lockout": current | changes, "password": PASSWORD}, headers=h)
    assert r.status_code == 200, r.text
    return r.json()


# --- Verrouillage --------------------------------------------------------------------------


async def test_seuil_et_duree_reglables_avec_ressaisie(ctx):
    c, h = await admin()
    current = (await c.get("/api/admin/security")).json()["lockout"]
    assert current["max_failures"] == 5 and current["lock_minutes"] == 15
    r = await c.put(
        "/api/admin/security/lockout", json={"lockout": current | {"max_failures": 3}, "password": "faux"}, headers=h
    )
    assert r.status_code == 400
    await set_lockout(c, h, max_failures=3, lock_minutes=2, progressive=False)
    async with client() as u:
        for _ in range(3):
            assert (await attempt(u, "tech@exemple.fr")).status_code == 401
        r = await attempt(u, "tech@exemple.fr", PASSWORD)
        assert r.status_code == 429
        assert int(r.headers["retry-after"]) <= 120
    sec = (await c.get("/api/admin/security")).json()
    assert sec["policy"]["login_max_failures"] == 3
    blocked = sec["blocked_emails"][0]
    assert blocked["value"] == "tech@exemple.fr" and blocked["account"] == "tech" and not blocked["permanent"]
    assert blocked["failures"] == 3 and blocked["last_ip"] == "203.0.113.20"
    gen, db = await db_session()
    assert (await db.execute(select(AuditLog).where(AuditLog.action == "lockout_policy"))).scalar_one()


async def test_verrouillage_permanent_et_deverrouillage(ctx):
    c, h = await admin()
    await set_lockout(c, h, max_failures=3, permanent_after=1)
    async with client() as u:
        for _ in range(3):
            await attempt(u, "tech@exemple.fr")
        r = await attempt(u, "tech@exemple.fr", PASSWORD)
        assert r.status_code == 429
        assert "administrateur" in r.json()["detail"]
        assert r.headers["retry-after"] == "3600"
        # Même réponse pour un identifiant qui n'existe pas
        for _ in range(3):
            await attempt(u, "fantome@exemple.fr")
        assert "administrateur" in (await attempt(u, "fantome@exemple.fr", PASSWORD)).json()["detail"]
    gen, db = await db_session()
    assert await db.get(AccountLock, "tech@exemple.fr") is not None
    assert (await db.execute(select(AuditLog).where(AuditLog.action == "account_locked"))).scalars().first()
    sec = (await c.get("/api/admin/security")).json()
    perma = {b["value"]: b for b in sec["blocked_emails"]}
    assert perma["tech@exemple.fr"]["permanent"] and perma["fantome@exemple.fr"]["account"] is None
    # Les comptes voient aussi le verrou
    accounts = (await c.get("/api/admin/users")).json()
    tech = next(a for a in accounts if a["email"] == "tech@exemple.fr")
    assert tech["locked_until"]
    r = await c.post("/api/admin/security/unblock", json={"kind": "email", "value": "tech@exemple.fr"}, headers=h)
    assert r.status_code == 204
    async with client() as u:
        assert (await attempt(u, "tech@exemple.fr", PASSWORD)).status_code == 200
    # Déverrouillage par l'onglet Comptes : même effet
    async with client("203.0.113.21") as u:
        for _ in range(3):
            await attempt(u, "chef@exemple.fr")
    gen, db = await db_session()
    chef = (await db.execute(select(User).where(User.email == "chef@exemple.fr"))).scalar_one()
    assert await db.get(AccountLock, "chef@exemple.fr") is not None
    assert (await c.post(f"/api/admin/users/{chef.id}/unlock", headers=h)).status_code == 200
    db.expire_all()
    assert await db.get(AccountLock, "chef@exemple.fr") is None


async def test_admins_prevenus_du_verrouillage(ctx):
    c, h = await admin()
    await set_lockout(c, h, max_failures=3)
    async with client() as u:
        for _ in range(3):
            await attempt(u, "lecteur@exemple.fr")
    gen, db = await db_session()
    notes = (await db.execute(select(Notification).where(Notification.event == "security"))).scalars().all()
    assert any("lecteur@exemple.fr" in n.body for n in notes)
    # Réglage coupé : plus d'alerte
    await set_lockout(c, h, notify_admins=False)
    before = len(notes)
    async with client("203.0.113.30") as u:
        for _ in range(3):
            await attempt(u, "chef@exemple.fr")
    notes = (await db.execute(select(Notification).where(Notification.event == "security"))).scalars().all()
    assert len(notes) == before


async def test_reglage_hors_bornes_refuse(ctx):
    c, h = await admin()
    current = (await c.get("/api/admin/security")).json()["lockout"]
    r = await c.put(
        "/api/admin/security/lockout", json={"lockout": current | {"max_failures": 1}, "password": PASSWORD}, headers=h
    )
    assert r.status_code == 422
    # La route générale de personnalisation ne touche pas au verrouillage
    assert (await c.delete("/api/admin/settings/lockout", headers=h)).status_code == 404


# --- Journaux ------------------------------------------------------------------------------


async def test_connexions_avec_navigateur_et_filtres(ctx):
    async with client("198.51.100.7") as u:
        await attempt(u, "tech@exemple.fr")
        await attempt(u, "tech@exemple.fr", PASSWORD)
    c, h = await admin()
    page = (await c.get("/api/admin/logs/logins", params={"ip": "198.51.100.7"})).json()
    events = [e["event"] for e in page["entries"]]
    assert events == ["ok", "failed"]
    assert page["entries"][0]["agent"] == "Navigateur-de-test/1.0"
    assert page["entries"][0]["message"] == "local"
    failed = (await c.get("/api/admin/logs/logins", params={"level": "warning", "who": "tech"})).json()
    assert [e["event"] for e in failed["entries"]] == ["failed"]
    # Pagination : page de 1, puis la suite
    first = (await c.get("/api/admin/logs/logins", params={"ip": "198.51.100.7", "limit": 1})).json()
    assert first["next_before"]
    rest = (
        await c.get("/api/admin/logs/logins", params={"ip": "198.51.100.7", "before_id": first["next_before"]})
    ).json()
    assert [e["event"] for e in rest["entries"]] == ["failed"]


async def test_audit_securite_recherche_et_reserve_admin(ctx):
    async with client() as u:
        await attempt(u, "tech@exemple.fr")
    c, h = await admin()
    audit = (await c.get("/api/admin/logs/audit", params={"q": "tech@exemple"})).json()["entries"]
    assert any(e["event"] == "login_failed" and e["level"] == "warning" for e in audit)
    sec = (await c.get("/api/admin/logs/security", params={"event": "login_failed"})).json()["entries"]
    assert sec and all(e["event"] == "login_failed" for e in sec)
    summary = (await c.get("/api/admin/logs/summary")).json()
    assert summary["last_24h"]["failed"] >= 1 and "login_failed" in summary["actions"]
    tech, _ = await login("tech")
    assert (await tech.get("/api/admin/logs/audit")).status_code == 403
    # Recherche avec des caractères spéciaux de LIKE : pas d'erreur, pas de joker
    assert (await c.get("/api/admin/logs/audit", params={"q": "%_\\"})).json()["entries"] == []


async def test_export_csv_sans_formule_et_json(ctx):
    gen, db = await db_session()
    db.add(LoginAttempt(email="=cmd|' /C calc'!A0", ip="192.0.2.9", result="failed"))
    await db.commit()
    c, h = await admin()
    r = await c.get("/api/admin/logs/logins/export", params={"format": "csv"})
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
    rows = list(csv.reader(io.StringIO(r.text.lstrip("﻿")), delimiter=";"))
    assert rows[0][0] == "at"
    assert any(row[3].startswith("'=") for row in rows[1:])
    r = await c.get("/api/admin/logs/audit/export", params={"format": "json"})
    data = json.loads(r.text)
    assert isinstance(data, list) and data[0]["at"]
    gen, db = await db_session()
    assert (await db.execute(select(AuditLog).where(AuditLog.action == "logs_export"))).scalars().first()


async def test_erreurs_du_serveur_gardees(ctx):
    logs._queue.clear()

    @app.get("/api/_test_panne")
    async def panne():
        raise RuntimeError("panne volontaire")

    try:
        async with client() as u:
            r = await u.get("/api/_test_panne")
        assert r.status_code == 500
        assert r.json()["detail"] == "Erreur interne du serveur"
        logging.getLogger("mind_mapper.test").warning("avertissement de test")
        gen, db = await db_session()
        assert await logs.flush_errors(db) >= 2
        c, h = await admin()
        errors = (await c.get("/api/admin/logs/errors", params={"level": "error"})).json()["entries"]
        assert errors[0]["detail"]["path"] == "/api/_test_panne"
        assert "RuntimeError" in errors[0]["detail"]["trace"]
        warnings = (await c.get("/api/admin/logs/errors", params={"q": "avertissement de test"})).json()["entries"]
        assert len(warnings) == 1
    finally:
        app.router.routes[:] = [r for r in app.router.routes if getattr(r, "path", "") != "/api/_test_panne"]


async def test_conservation_et_purge(ctx):
    from datetime import UTC, datetime, timedelta

    c, h = await admin()
    summary = (await c.get("/api/admin/logs/summary")).json()
    settings = summary["settings"] | {"logins_days": 10, "errors_days": 5}
    r = await c.put("/api/admin/logs/settings", json={"logs": settings, "password": PASSWORD}, headers=h)
    assert r.status_code == 200, r.text
    r = await c.put(
        "/api/admin/logs/settings", json={"logs": settings | {"logins_days": 3}, "password": PASSWORD}, headers=h
    )
    assert r.status_code == 422
    gen, db = await db_session()
    old = datetime.now(UTC) - timedelta(days=11)
    db.add(LoginAttempt(email="vieux@exemple.fr", ip="192.0.2.1", result="failed", at=old))
    db.add(ServerLog(level="error", logger="x", message="vieille erreur", at=old))
    await db.commit()
    await logs.prune(db)
    assert not (await db.execute(select(LoginAttempt).where(LoginAttempt.email == "vieux@exemple.fr"))).first()
    assert not (await db.execute(select(ServerLog).where(ServerLog.message == "vieille erreur"))).first()


# --- Syslog / SIEM --------------------------------------------------------------------------


def _udp_server():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.bind(("127.0.0.1", 0))
    s.settimeout(5)
    return s


async def test_test_syslog_udp_et_envoi_continu(ctx):
    srv = _udp_server()
    port = srv.getsockname()[1]
    c, h = await admin()
    cfg = {"enabled": True, "host": "127.0.0.1", "port": port, "protocol": "udp", "format": "rfc5424"}
    r = (await c.post("/api/admin/logs/syslog/test", json=cfg, headers=h)).json()
    assert r["ok"], r
    msg = srv.recv(8192).decode()
    assert msg.startswith("<134>1 ") and "syslog_test" in msg and 'user="admin@exemple.fr"' in msg
    # Enregistré : les nouvelles lignes partent au tour suivant de la boucle
    settings = (await c.get("/api/admin/logs/summary")).json()["settings"] | {"syslog": cfg}
    assert (
        await c.put("/api/admin/logs/settings", json={"logs": settings, "password": PASSWORD}, headers=h)
    ).status_code == 200
    gen, db = await db_session()
    await logs.forward(db)  # premier tour : curseurs posés, l'historique n'est pas renvoyé
    async with client() as u:
        await attempt(u, "tech@exemple.fr")
    sent = await logs.forward(db)
    assert sent >= 2
    got = [srv.recv(8192).decode() for _ in range(sent)]
    assert any("login_failed" in g for g in got) and any(" failed " in g for g in got)
    assert await logs.forward(db) == 0  # rien de neuf, rien d'envoyé deux fois
    srv.close()


async def test_syslog_tcp_cef_et_injoignable(ctx):
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    port = srv.getsockname()[1]
    received: list[bytes] = []

    def serve():
        conn, _ = srv.accept()
        with conn:
            while chunk := conn.recv(65536):
                received.append(chunk)

    t = threading.Thread(target=serve, daemon=True)
    t.start()
    c, h = await admin()
    cfg = {"enabled": True, "host": "127.0.0.1", "port": port, "protocol": "tcp", "format": "cef"}
    assert (await c.post("/api/admin/logs/syslog/test", json=cfg, headers=h)).json()["ok"]
    t.join(5)
    line = b"".join(received).decode()
    assert "CEF:0|LAB-INF0|Mind Mapper|" in line and "suser=admin@exemple.fr" in line and line.endswith("\n")
    srv.close()
    r = (await c.post("/api/admin/logs/syslog/test", json=cfg, headers=h)).json()
    assert not r["ok"] and "Échec" in r["message"]


def test_format_rfc5424_echappe():
    from datetime import UTC, datetime

    from app.custom import Syslog

    e = {"at": datetime(2026, 12, 9, tzinfo=UTC), "level": "error", "event": "login locked", "who": 'a"]b', "ip": None}
    line = logs.format_entry(Syslog(facility=4), "audit", {**e, "message": "m", "detail": None}, "srv")
    assert line.startswith("<35>1 2026-12-09T00:00:00.000Z srv mind-mapper - login_locked [mm@32473")
    assert 'user="a\\"\\]b"' in line


# --- Journaux système --------------------------------------------------------------------


async def test_journaux_systeme_absents(ctx, tmp_path, monkeypatch):
    monkeypatch.setattr(get_settings(), "journal_dir", str(tmp_path / "absent"))
    c, h = await admin()
    r = await c.get("/api/admin/logs/system", params={"unit": "api"})
    assert r.status_code == 503 and "mind-mapper-journaux" in r.json()["detail"]


async def test_journaux_systeme_par_le_service_root(ctx, tmp_path, monkeypatch):
    monkeypatch.setattr(get_settings(), "journal_dir", str(tmp_path))

    async def fake_root():
        """Joue le rôle du service root : lit la demande, répond en JSON comme journalctl."""
        for _ in range(100):
            for d in Path(tmp_path).glob("demande-*.json"):
                req = dict(line.split("=", 1) for line in d.read_text().splitlines())
                assert req["source"] == "proxy" and req["priority"] == "4" and req["since"].startswith("@")
                rid = d.name[len("demande-") : -len(".json")]
                lines = [
                    {
                        "__REALTIME_TIMESTAMP": "1765267200000000",
                        "PRIORITY": "4",
                        "MESSAGE": "lent",
                        "_SYSTEMD_UNIT": "nginx.service",
                    },
                    {
                        "__REALTIME_TIMESTAMP": "1765267260000000",
                        "PRIORITY": "3",
                        "MESSAGE": [104, 105],
                        "SYSLOG_IDENTIFIER": "mind_mapper_proxy",
                    },
                ]
                (Path(tmp_path) / f"reponse-{rid}.json").write_text("\n".join(json.dumps(x) for x in lines))
                d.unlink()
                return
            await asyncio.sleep(0.05)

    c, h = await admin()
    task = asyncio.create_task(fake_root())
    r = await c.get(
        "/api/admin/logs/system", params={"unit": "proxy", "level": "warning", "since": "2025-12-09T00:00:00Z"}
    )
    await task
    assert r.status_code == 200, r.text
    entries = r.json()["entries"]
    assert [e["message"] for e in entries] == ["hi", "lent"]
    assert entries[0]["level"] == "error" and entries[0]["event"] == "mind_mapper_proxy"
    assert not list(Path(tmp_path).iterdir())


@pytest.mark.parametrize("unit", ["../etc", "api; rm"])
async def test_journaux_systeme_source_inconnue(ctx, unit):
    c, h = await admin()
    assert (await c.get("/api/admin/logs/system", params={"unit": unit})).status_code == 422
