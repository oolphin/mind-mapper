"""Rapports planifiés : calendrier d'envoi, réglage, destinataires, envoi et boucle."""

import uuid
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta

from app import notify, scheduled
from app.db import get_db
from app.main import app
from app.models import ScheduledReport

from .conftest import login


def _r(**kw) -> ScheduledReport:
    base = dict(frequency="weekly", weekday=0, monthday=1, hour=8, minute=0, timezone="Europe/Paris", workdays=True)
    base.update(kw)
    return ScheduledReport(**base)


def test_prochain_envoi_hebdomadaire_et_heure_locale():
    # Mercredi 9 décembre 2026, 10 h UTC : prochain lundi 14 à 8 h à Paris = 7 h UTC
    after = datetime(2026, 12, 9, 10, 0, tzinfo=UTC)
    assert scheduled.next_run(_r(), after) == datetime(2026, 12, 14, 7, 0, tzinfo=UTC)
    # Le lundi même, juste avant l'heure : c'est le jour même
    assert scheduled.next_run(_r(), datetime(2026, 12, 14, 6, 59, tzinfo=UTC)) == datetime(
        2026, 12, 14, 7, 0, tzinfo=UTC
    )
    # Juste après : la semaine suivante
    assert scheduled.next_run(_r(), datetime(2026, 12, 14, 7, 0, tzinfo=UTC)).day == 21


def test_prochain_envoi_quotidien_jours_ouvres_et_mensuel():
    friday_evening = datetime(2026, 12, 11, 18, 0, tzinfo=UTC)
    daily = _r(frequency="daily", hour=7, minute=30)
    assert scheduled.next_run(daily, friday_evening) == datetime(2026, 12, 14, 6, 30, tzinfo=UTC)
    daily.workdays = False
    assert scheduled.next_run(daily, friday_evening) == datetime(2026, 12, 12, 6, 30, tzinfo=UTC)
    monthly = _r(frequency="monthly", monthday=28, hour=9)
    assert scheduled.next_run(monthly, datetime(2027, 1, 30, tzinfo=UTC)) == datetime(2027, 2, 28, 8, 0, tzinfo=UTC)
    # Heure d'été : 8 h à Paris = 6 h UTC
    assert scheduled.next_run(_r(), datetime(2027, 6, 1, tzinfo=UTC)) == datetime(2027, 6, 7, 6, 0, tzinfo=UTC)
    # Autre fuseau
    ny = _r(timezone="America/New_York")
    assert scheduled.next_run(ny, datetime(2026, 12, 9, tzinfo=UTC)) == datetime(2026, 12, 14, 13, 0, tzinfo=UTC)


async def _people(client) -> dict[str, str]:
    return {p["display_name"]: p["id"] for p in (await client.get("/api/users")).json()}


async def _mail_on(external: bool = False):
    admin, csrf = await login("admin")
    cfg = {
        "email": True,
        "teams": True,
        "webhook": True,
        "report_external": external,
        "public_url": "https://mm.exemple.fr",
        "smtp": {"host": "smtp.exemple.fr", "sender": "mm@exemple.fr"},
    }
    r = await admin.put("/api/admin/notifications", json=cfg, headers={"X-CSRF-Token": csrf})
    assert r.status_code == 200, r.text
    return admin, csrf


async def _plan(pid, chef, h):
    phase = (
        await chef.post(
            f"/api/projects/{pid}/nodes", json={"parent_id": None, "kind": "phase", "title": "Bascule"}, headers=h
        )
    ).json()
    a = (
        await chef.post(
            f"/api/projects/{pid}/nodes",
            json={"parent_id": phase["id"], "kind": "tache", "title": "Couper le cœur"},
            headers=h,
        )
    ).json()
    b = (
        await chef.post(
            f"/api/projects/{pid}/nodes",
            json={"parent_id": phase["id"], "kind": "tache", "title": "Relancer le DHCP"},
            headers=h,
        )
    ).json()
    return a, b


def _body(ids, **kw):
    body = {
        "name": "Point hebdo",
        "frequency": "weekly",
        "weekday": 0,
        "hour": 8,
        "minute": 0,
        "timezone": "Europe/Paris",
        "lang": "fr",
        "content": {
            "sections": ["kpi", "blocked", "late", "upcoming", "done"],
            "formats": ["xlsx", "csv", "pdf", "pptx"],
        },
        "recipients": {"users": [ids["tech"]], "roles": ["chef_projet"]},
    }
    body.update(kw)
    return body


async def test_reglage_droits_et_destinataires(ctx):
    pid = ctx["project"]
    await _mail_on()
    chef, csrf = await login("chef")
    h = {"X-CSRF-Token": csrf}
    ids = await _people(chef)

    r = await chef.post(f"/api/projects/{pid}/scheduled-reports", json=_body(ids), headers=h)
    assert r.status_code == 201, r.text
    rep = r.json()
    assert rep["next_run_at"] and rep["recipients"]["roles"] == ["chef_projet"]
    assert datetime.fromisoformat(rep["next_run_at"]).astimezone(scheduled.zone("Europe/Paris")).hour == 8

    # Le technicien lit, mais ne règle pas
    tech, csrf_t = await login("tech")
    listing = (await tech.get(f"/api/projects/{pid}/scheduled-reports")).json()
    assert listing["can_manage"] is False and len(listing["items"]) == 1
    assert {p["name"] for p in listing["people"]} == {"chef", "tech", "lecteur"}
    assert listing["channels"] == {"email": True, "teams": True, "webhook": True, "external": False}
    r = await tech.post(f"/api/projects/{pid}/scheduled-reports", json=_body(ids), headers={"X-CSRF-Token": csrf_t})
    assert r.status_code == 403

    # Quelqu'un d'extérieur à l'intervention : refusé
    bad = _body(ids, recipients={"users": [ids["externe"]]})
    assert (await chef.post(f"/api/projects/{pid}/scheduled-reports", json=bad, headers=h)).status_code == 422
    # Adresse sans compte : refusée tant que l'administrateur ne l'a pas permise
    ext = _body(ids, recipients={"emails": ["direction@client.fr"]})
    r = await chef.post(f"/api/projects/{pid}/scheduled-reports", json=ext, headers=h)
    assert r.status_code == 422 and "administrateur" in r.json()["detail"]
    # Aucun destinataire
    none = _body(ids, recipients={})
    assert (await chef.post(f"/api/projects/{pid}/scheduled-reports", json=none, headers=h)).status_code == 422
    # Teams : HTTPS obligatoire, adresse locale refusée
    teams = _body(ids, recipients={"teams_url": "http://127.0.0.1/hook"})
    assert (await chef.post(f"/api/projects/{pid}/scheduled-reports", json=teams, headers=h)).status_code == 422
    # Fuseau inconnu
    tz = _body(ids, timezone="Mars/Olympus")
    assert (await chef.post(f"/api/projects/{pid}/scheduled-reports", json=tz, headers=h)).status_code == 422

    # Modification avec contrôle de version, puis mise en pause
    upd = _body(ids, name="Point du lundi", enabled=False, version=rep["version"])
    r = await chef.put(f"/api/projects/{pid}/scheduled-reports/{rep['id']}", json=upd, headers=h)
    assert r.status_code == 200 and r.json()["next_run_at"] is None and r.json()["name"] == "Point du lundi"
    r = await chef.put(f"/api/projects/{pid}/scheduled-reports/{rep['id']}", json=upd, headers=h)
    assert r.status_code == 409

    assert (await chef.delete(f"/api/projects/{pid}/scheduled-reports/{rep['id']}", headers=h)).status_code == 204
    assert (await chef.get(f"/api/projects/{pid}/scheduled-reports")).json()["items"] == []


async def test_envoi_immediat_contenu_et_pieces_jointes(ctx, monkeypatch):
    pid = ctx["project"]
    await _mail_on(external=True)
    sent: list[notify.Delivery] = []
    monkeypatch.setattr(notify, "send_one", lambda cfg, d: sent.append(d))
    chef, csrf = await login("chef")
    h = {"X-CSRF-Token": csrf}
    ids = await _people(chef)
    a, b = await _plan(pid, chef, h)
    # Une tâche bloquée avec sa raison, une terminée
    r = await chef.post(
        f"/api/projects/{pid}/nodes/{a['id']}/live",
        json={"action": "block", "reason": "Pas d'accès console"},
        headers=h,
    )
    assert r.status_code == 200, r.text
    assert (
        await chef.post(f"/api/projects/{pid}/nodes/{b['id']}/live", json={"action": "done"}, headers=h)
    ).status_code == 200

    body = _body(
        ids,
        recipients={
            "users": [ids["tech"]],
            "roles": ["chef_projet"],
            "emails": ["direction@client.fr"],
            "teams_url": "https://exemple.webhook.office.com/abc",
        },
    )
    rep = (await chef.post(f"/api/projects/{pid}/scheduled-reports", json=body, headers=h)).json()

    preview = (await chef.get(f"/api/projects/{pid}/scheduled-reports/{rep['id']}/preview")).json()
    assert "LYO-REIP" in preview["subject"]
    assert "Pas d'accès console" in preview["body"] and "Relancer le DHCP" in preview["body"]
    assert "Bloqué :" in preview["body"] and "Terminé depuis le dernier point :" in preview["body"]

    monkeypatch.setattr(notify, "check_url", lambda *a, **k: None)
    r = await chef.post(f"/api/projects/{pid}/scheduled-reports/{rep['id']}/send", headers=h)
    assert r.status_code == 200, r.text
    res = r.json()
    assert res["status"] == "ok", res
    assert sorted(x.split(".")[-1] for x in res["attachments"]) == ["csv", "pdf", "pptx", "xlsx"]
    mails = {d.target: d for d in sent if d.channel == "email"}
    assert set(mails) == {"tech@exemple.fr", "chef@exemple.fr", "direction@client.fr"}
    m = mails["direction@client.fr"]
    assert [x.filename.split(".")[-1] for x in m.attachments] == ["xlsx", "csv", "pdf", "pptx"]
    assert m.attachments[0].content[:2] == b"PK"
    assert "Avancement" in m.message.body and m.message.link.startswith("https://mm.exemple.fr")
    teams = [d for d in sent if d.channel == "teams"]
    assert len(teams) == 1 and teams[0].attachments == []

    # La cloche des destinataires avec un compte
    tech, _ = await login("tech")
    inbox = (await tech.get("/api/me/notifications")).json()
    assert any(n["event"] == "report" for n in inbox["items"])

    listing = (await chef.get(f"/api/projects/{pid}/scheduled-reports")).json()["items"][0]
    assert listing["last_status"] == "ok" and listing["last_run_at"]


async def test_anglais_et_echec_partiel(ctx, monkeypatch):
    pid = ctx["project"]
    await _mail_on()
    chef, csrf = await login("chef")
    h = {"X-CSRF-Token": csrf}
    ids = await _people(chef)
    await _plan(pid, chef, h)

    def boom(cfg, d):
        if d.target.startswith("tech"):
            raise OSError("boîte pleine")

    monkeypatch.setattr(notify, "send_one", boom)
    body = _body(ids, lang="en", content={"sections": ["kpi"], "formats": []})
    rep = (await chef.post(f"/api/projects/{pid}/scheduled-reports", json=body, headers=h)).json()
    preview = (await chef.get(f"/api/projects/{pid}/scheduled-reports/{rep['id']}/preview")).json()
    assert preview["body"].startswith("Progress report for intervention LYO-REIP")
    res = (await chef.post(f"/api/projects/{pid}/scheduled-reports/{rep['id']}/send", headers=h)).json()
    assert res["status"] == "partiel" and "boîte pleine" in res["failed"][0]


def _maker():
    @asynccontextmanager
    async def maker():
        gen = app.dependency_overrides[get_db]()
        session = await gen.__anext__()
        try:
            yield session
        finally:
            await gen.aclose()

    return maker


async def test_boucle_envoie_une_fois_et_suit_les_droits(ctx, monkeypatch):
    pid = ctx["project"]
    await _mail_on()
    sent: list[notify.Delivery] = []
    monkeypatch.setattr(notify, "send_one", lambda cfg, d: sent.append(d))
    chef, csrf = await login("chef")
    h = {"X-CSRF-Token": csrf}
    ids = await _people(chef)
    body = _body(ids, content={"sections": ["kpi"], "formats": []}, recipients={"users": [ids["tech"], ids["chef"]]})
    rep = (await chef.post(f"/api/projects/{pid}/scheduled-reports", json=body, headers=h)).json()
    due = datetime.fromisoformat(rep["next_run_at"])
    maker = _maker()

    # Avant l'heure : rien
    assert await scheduled.tick(maker, now=due - timedelta(minutes=1)) == 0
    # À l'heure : un envoi, et la date suivante est la semaine d'après
    assert await scheduled.tick(maker, now=due + timedelta(seconds=5)) == 1
    assert {d.target for d in sent} == {"tech@exemple.fr", "chef@exemple.fr"}
    after = (await chef.get(f"/api/projects/{pid}/scheduled-reports")).json()["items"][0]
    nxt = datetime.fromisoformat(after["next_run_at"])
    nxt = nxt if nxt.tzinfo else nxt.replace(tzinfo=UTC)
    assert nxt - due == timedelta(days=7)
    # Un second passage (autre processus) ne renvoie rien
    assert await scheduled.tick(maker, now=due + timedelta(seconds=30)) == 0

    # Le technicien quitte l'intervention : il ne reçoit plus le rapport
    r = await chef.delete(f"/api/projects/{pid}/members/{ids['tech']}", headers=h)
    assert r.status_code in (200, 204), r.text
    sent.clear()
    assert await scheduled.tick(maker, now=nxt + timedelta(seconds=5)) == 1
    assert {d.target for d in sent} == {"chef@exemple.fr"}


async def test_rapport_d_une_autre_intervention_invisible(ctx):
    pid = ctx["project"]
    await _mail_on()
    chef, csrf = await login("chef")
    h = {"X-CSRF-Token": csrf}
    ids = await _people(chef)
    rep = (await chef.post(f"/api/projects/{pid}/scheduled-reports", json=_body(ids), headers=h)).json()
    other = uuid.uuid4()
    r = await chef.get(f"/api/projects/{other}/scheduled-reports/{rep['id']}/preview")
    assert r.status_code == 404
    ext, _ = await login("externe")
    assert (await ext.get(f"/api/projects/{pid}/scheduled-reports")).status_code == 404
