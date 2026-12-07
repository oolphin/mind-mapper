"""Vérifications automatiques : réglage, garde-fous réseau, droits, débit, case cochée au vert."""

import asyncio
import json
import socket

import pytest
from sqlalchemy import select

from app import checks
from app.checks import CheckConfig
from app.db import get_db
from app.main import app
from app.models import AuditLog
from app.routers import checks as checks_router

from .conftest import login
from .test_suppressions import _tree


@pytest.fixture(autouse=True)
def _debit_vide():
    checks_router.limiter.reset()
    yield
    checks_router.limiter.reset()


@pytest.fixture
def boucle_permise(monkeypatch):
    """Les tests parlent à un petit serveur local : la boucle locale est exceptionnellement permise."""
    real = checks.forbidden
    monkeypatch.setattr(checks, "forbidden", lambda ip: None if ip.is_loopback else real(ip))


async def _serveur(reponse: bytes | None):
    """Petit serveur TCP local : répond `reponse` à la première ligne reçue, ou ferme aussitôt."""

    async def handle(reader, writer):
        if reponse is not None:
            await reader.readline()
            writer.write(reponse)
            await writer.drain()
        writer.close()

    server = await asyncio.start_server(handle, "127.0.0.1", 0)
    return server, server.sockets[0].getsockname()[1]


def _port_ferme() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


# --- Règles de base -------------------------------------------------------------------------------


def test_reglage_valide():
    assert CheckConfig(kind="ping", target=" 10.69.20.5 ").target == "10.69.20.5"
    assert CheckConfig(kind="http", target="srv.lan/sante").target == "http://srv.lan/sante"
    assert CheckConfig(kind="ping", target="srv", port=22).port is None
    for bad in (
        {"kind": "ping", "target": "-c 1000 10.0.0.1"},
        {"kind": "ping", "target": "10.0.0.1; reboot"},
        {"kind": "tcp", "target": "10.0.0.1"},
        {"kind": "dns", "target": "10.0.0.1"},
        {"kind": "dns", "target": "srv.lan", "expect": "pas-une-ip"},
        {"kind": "http", "target": "ftp://srv.lan"},
        {"kind": "http", "target": "http://user:pw@srv.lan"},
        {"kind": "http", "target": "http://srv.lan", "expect": "abc"},
        {"kind": "http", "target": "http://srv.lan/a\r\nX-Injecte: 1"},
        {"kind": "http", "target": "http://srv.lan/a b"},
        {"kind": "telnet", "target": "srv.lan"},
    ):
        with pytest.raises(ValueError):
            CheckConfig(**bad)


async def test_adresses_toujours_refusees():
    nets = checks.networks(["0.0.0.0/1", "128.0.0.0/1", "::/1", "8000::/1"])
    for ip in (
        "127.0.0.1",
        "169.254.169.254",
        "224.0.0.1",
        "0.0.0.0",  # noqa: S104
        "255.255.255.255",
        "::1",
        "fe80::1",
    ):
        with pytest.raises(checks.CheckProblem):
            await checks.safe_address(ip, nets, 1)
    # Une adresse IPv4 écrite en IPv6 ne contourne rien
    with pytest.raises(checks.CheckProblem):
        await checks.safe_address("::ffff:127.0.0.1", nets, 1)


async def test_hors_reseaux_autorises():
    nets = checks.networks(["10.69.20.0/24"])
    assert await checks.safe_address("10.69.20.5", nets, 1) == "10.69.20.5"
    with pytest.raises(checks.CheckProblem, match="en dehors"):
        await checks.safe_address("10.69.21.5", nets, 1)
    # Résultat rouge, sans qu'aucun paquet ne parte
    res = await checks.run(CheckConfig(kind="tcp", target="192.0.2.10", port=22), nets, 1)
    assert not res.ok and "en dehors" in res.detail and res.address is None


# --- Sondes ---------------------------------------------------------------------------------------


async def test_port_tcp(boucle_permise):
    server, port = await _serveur(None)
    nets = checks.networks(["127.0.0.0/8"])
    async with server:
        ok = await checks.run(CheckConfig(kind="tcp", target="127.0.0.1", port=port), nets, 2)
    assert ok.ok and f"port {port} ouvert" in ok.detail
    ko = await checks.run(CheckConfig(kind="tcp", target="127.0.0.1", port=_port_ferme()), nets, 2)
    assert not ko.ok and "refuse" in ko.detail


async def test_page_web(boucle_permise):
    nets = checks.networks(["127.0.0.0/8"])
    server, port = await _serveur(b"HTTP/1.1 204 No Content\r\n\r\n")
    async with server:
        res = await checks.run(CheckConfig(kind="http", target=f"http://127.0.0.1:{port}/sante"), nets, 2)
    assert res.ok and "204" in res.detail
    server, port = await _serveur(b"HTTP/1.1 503 Service Unavailable\r\n\r\n")
    async with server:
        res = await checks.run(CheckConfig(kind="http", target=f"127.0.0.1:{port}", expect="200"), nets, 2)
    assert not res.ok and "503 au lieu de 200" in res.detail
    server, port = await _serveur(b"SSH-2.0-OpenSSH\r\n")
    async with server:
        res = await checks.run(CheckConfig(kind="http", target=f"http://127.0.0.1:{port}"), nets, 2)
    assert not res.ok and "pas du HTTP" in res.detail


async def test_dns():
    res = await checks.dns("localhost", "127.0.0.1", 2)
    assert res.ok
    res = await checks.dns("localhost", "10.9.9.9", 2)
    assert not res.ok and "pas vers 10.9.9.9" in res.detail
    res = await checks.dns("nexiste-pas.invalid", None, 2)
    assert not res.ok


async def test_ping_local(boucle_permise):
    res = await checks.run(CheckConfig(kind="ping", target="127.0.0.1"), checks.networks(["127.0.0.0/8"]), 2)
    if "non autorisé" in res.detail or "impossible" in res.detail:
        pytest.skip("sockets ICMP non autorisées sur cette machine")
    assert res.ok, res.detail


# --- Routes ---------------------------------------------------------------------------------------


async def _item(chef, h, pid):
    _, task, _ = await _tree(chef, h["X-CSRF-Token"], pid)
    r = await chef.post(f"/api/projects/{pid}/nodes/{task['id']}/checklist", json={"label": "Accès SSH"}, headers=h)
    return task, r.json()["checklist"][-1]


async def test_regler_lancer_cocher(ctx, monkeypatch):
    pid = ctx["project"]
    chef, csrf = await login("chef")
    h = {"X-CSRF-Token": csrf}
    task, item = await _item(chef, h, pid)
    url = f"/api/projects/{pid}/checklist/{item['id']}/check"

    # Réglage : chef de projet seulement
    tech, csrf_t = await login("tech")
    ht = {"X-CSRF-Token": csrf_t}
    body = {"kind": "tcp", "target": "10.69.20.5", "port": 22}
    assert (await tech.put(url, json=body, headers=ht)).status_code == 403
    assert (await chef.put(url, json={"kind": "tcp", "target": "-x"}, headers=h)).status_code == 422
    r = await chef.put(url, json=body, headers=h)
    assert r.status_code == 200
    got = r.json()["checklist"][-1]["check"]
    assert got["kind"] == "tcp" and got["target"] == "10.69.20.5" and got["port"] == 22 and got["ok"] is None

    # Résultat rouge : rien n'est coché. La cible est dans le plan d'adressage du projet (10.69.20.0/24).
    seen = {}

    async def fake_tcp(address, port, timeout):
        seen["to"] = (address, port)
        return checks.Result(seen.get("ok", False), "réponse simulée", 3, address)

    monkeypatch.setattr(checks, "tcp", fake_tcp)
    r = await tech.post(f"{url}/run", headers=ht)
    assert r.status_code == 200 and seen["to"] == ("10.69.20.5", 22)
    c = r.json()["checklist"][-1]
    assert c["is_done"] is False and c["check"]["ok"] is False

    # Au vert : coché au nom du technicien
    seen["ok"] = True
    r = await tech.post(f"/api/projects/{pid}/nodes/{task['id']}/checks/run", headers=ht)
    c = r.json()["checklist"][-1]
    assert c["is_done"] is True and c["check"]["ok"] is True and c["check"]["detail"] == "réponse simulée"

    # Le lecteur ne lance rien
    lect, csrf_l = await login("lecteur")
    assert (await lect.post(f"{url}/run", headers={"X-CSRF-Token": csrf_l})).status_code == 403

    # Chaque lancement est au journal d'audit, avec la cible et le résultat
    async for db in app.dependency_overrides[get_db]():
        rows = (await db.execute(select(AuditLog).where(AuditLog.action == "auto_check"))).scalars().all()
    assert len(rows) == 2 and rows[-1].after["ok"] is True and rows[-1].after["target"] == "10.69.20.5"

    # Retrait
    r = await chef.delete(url, headers=h)
    assert r.json()["checklist"][-1]["check"] is None
    assert (await tech.post(f"{url}/run", headers=ht)).status_code == 404


async def test_cible_hors_plan_refusee(ctx):
    pid = ctx["project"]
    chef, csrf = await login("chef")
    h = {"X-CSRF-Token": csrf}
    _, item = await _item(chef, h, pid)
    url = f"/api/projects/{pid}/checklist/{item['id']}/check"
    for target in ("192.0.2.10", "127.0.0.1", "169.254.169.254"):
        await chef.put(url, json={"kind": "tcp", "target": target, "port": 80}, headers=h)
        c = (await chef.post(f"{url}/run", headers=h)).json()["checklist"][-1]
        assert c["check"]["ok"] is False and c["is_done"] is False, target
    # L'administrateur ajoute un réseau : il devient joignable
    admin, csrf_a = await login("admin")
    r = await admin.put(
        "/api/admin/settings",
        json={"checks": {"extra_networks": ["192.0.2.0/24", "  "], "per_minute": 30}},
        headers={"X-CSRF-Token": csrf_a},
    )
    assert r.status_code == 200 and r.json()["checks"]["extra_networks"] == ["192.0.2.0/24"]
    bad = await admin.put(
        "/api/admin/settings", json={"checks": {"extra_networks": ["0.0.0.0/0"]}}, headers={"X-CSRF-Token": csrf_a}
    )
    assert bad.status_code == 422


async def test_debit_et_desactivation(ctx, monkeypatch):
    pid = ctx["project"]
    tech, csrf = await login("tech")
    h = {"X-CSRF-Token": csrf}

    async def fake_tcp(address, port, timeout):
        return checks.Result(True, "ok", 1, address)

    monkeypatch.setattr(checks, "tcp", fake_tcp)
    admin, csrf_a = await login("admin")
    ha = {"X-CSRF-Token": csrf_a}
    await admin.put("/api/admin/settings", json={"checks": {"per_minute": 2}}, headers=ha)
    body = {"kind": "tcp", "target": "10.69.20.9", "port": 443}
    url = f"/api/projects/{pid}/checks/try"
    assert (await tech.post(url, json=body, headers=h)).json()["ok"] is True
    assert (await tech.post(url, json=body, headers=h)).status_code == 200
    r = await tech.post(url, json=body, headers=h)
    assert r.status_code == 429 and "Retry-After" in r.headers

    await admin.put("/api/admin/settings", json={"checks": {"enabled": False}}, headers=ha)
    checks_router.limiter.reset()
    assert (await tech.post(url, json=body, headers=h)).status_code == 403
    assert (await tech.get("/api/settings")).json()["checks_enabled"] is False


async def test_traduction_du_resultat(ctx):
    pid = ctx["project"]
    tech, csrf = await login("tech")
    r = await tech.post(
        f"/api/projects/{pid}/checks/try",
        json={"kind": "tcp", "target": "192.0.2.10", "port": 22},
        headers={"X-CSRF-Token": csrf, "Accept-Language": "en"},
    )
    assert r.json()["detail"] == "192.0.2.10 is outside the networks allowed for checks"


async def test_reglage_garde_par_corbeille_et_export(ctx):
    """Le réglage suit la tâche à la corbeille et dans un fichier d'export ; le dernier résultat, non."""
    pid = ctx["project"]
    chef, csrf = await login("chef")
    h = {"X-CSRF-Token": csrf}
    task, item = await _item(chef, h, pid)
    body = {"kind": "dns", "target": "srv-fichiers.lan", "expect": "10.69.20.5"}
    await chef.put(f"/api/projects/{pid}/checklist/{item['id']}/check", json=body, headers=h)

    r = await chef.delete(f"/api/projects/{pid}/nodes/{task['id']}", headers=h)
    trash_id = r.json()["trash_id"]
    await chef.post(f"/api/projects/{pid}/trash/{trash_id}/restore", headers=h)
    nodes = (await chef.get(f"/api/projects/{pid}/nodes")).json()
    back = next(c for n in nodes for c in n["checklist"] if c["id"] == item["id"])
    assert {k: back["check"][k] for k in ("kind", "target", "expect")} == body

    data = (await chef.get(f"/api/projects/{pid}/export")).json()
    exported = next(c for n in data["nodes"] for c in n["checklist"] if c["label"] == "Accès SSH")
    assert exported["check"] == {**body, "port": None}
    # Un fichier modifié à la main avec une cible douteuse est refusé
    exported["check"]["target"] = "-c 9999 10.0.0.1"
    r = await chef.post("/api/projects/import?check=true", content=json.dumps(data), headers=h)
    assert r.status_code == 422
    exported["check"]["target"] = "srv-fichiers.lan"
    r = await chef.post("/api/projects/import", content=json.dumps(data), headers=h)
    assert r.status_code == 201, r.text
    new = r.json()["id"]
    copy = (await chef.get(f"/api/projects/{new}/nodes")).json()
    got = next(c for n in copy for c in n["checklist"] if c["label"] == "Accès SSH")
    assert got["check"]["kind"] == "dns" and got["check"]["ok"] is None
