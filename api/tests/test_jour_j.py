"""Mode jour J (tableau en direct, bouton bloqué) et notifications."""

import pytest

from app import notify

from .conftest import login


async def _people(client) -> dict[str, str]:
    return {p["display_name"]: p["id"] for p in (await client.get("/api/users")).json()}


async def _setup(pid):
    """Une phase, deux tâches : B dépend de A. A est confiée au technicien, B au chef."""
    chef, csrf = await login("chef")
    h = {"X-CSRF-Token": csrf}
    ids = await _people(chef)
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
    r = await chef.post(
        f"/api/projects/{pid}/dependencies", json={"node_id": b["id"], "depends_on_id": a["id"]}, headers=h
    )
    assert r.status_code == 201, r.text
    assert (
        await chef.put(f"/api/projects/{pid}/nodes/{a['id']}/assignees/{ids['tech']}", headers=h)
    ).status_code == 200
    assert (
        await chef.put(f"/api/projects/{pid}/nodes/{b['id']}/assignees/{ids['chef']}", headers=h)
    ).status_code == 200
    return chef, h, a, b, ids


async def test_tableau_et_cycle_d_une_tache(ctx):
    pid = ctx["project"]
    chef, h, a, b, _ = await _setup(pid)
    tech, csrf_t = await login("tech")
    ht = {"X-CSRF-Token": csrf_t}

    board = (await tech.get(f"/api/projects/{pid}/live")).json()
    assert board["totals"] == {"a_faire": 2, "en_cours": 0, "termine": 0, "bloque": 0, "total": 2, "percent": 0}
    assert board["can_act"] is True and board["can_edit"] is False
    person = next(p for p in board["people"] if p["display_name"] == "tech")
    assert person["next"]["title"] == "Couper le cœur" and person["next"]["phase"] == "Bascule"
    chef_card = next(p for p in board["people"] if p["display_name"] == "chef")
    assert chef_card["next"]["waiting_on"] == ["Couper le cœur"]

    r = await tech.post(f"/api/projects/{pid}/nodes/{a['id']}/live", json={"action": "start"}, headers=ht)
    assert r.status_code == 200 and r.json()["started_at"]

    # Bloqué : la raison remonte au tableau et le chef de projet est prévenu
    r = await tech.post(
        f"/api/projects/{pid}/nodes/{a['id']}/live",
        json={"action": "block", "reason": "Pas d'accès console"},
        headers=ht,
    )
    assert r.json()["status"] == "bloque"
    board = (await chef.get(f"/api/projects/{pid}/live")).json()
    assert board["blocked"][0]["blocked_reason"] == "Pas d'accès console"
    assert board["blocked"][0]["blocked_by"] == "tech"
    inbox = (await chef.get("/api/me/notifications")).json()
    assert inbox["unread"] == 1 and inbox["items"][0]["event"] == "blocked"
    assert "Pas d'accès console" in inbox["items"][0]["body"]
    assert inbox["items"][0]["project_code"] == "LYO-REIP"
    # L'auteur ne se prévient pas lui-même
    assert not [n for n in (await tech.get("/api/me/notifications")).json()["items"] if n["event"] == "blocked"]

    r = await tech.post(f"/api/projects/{pid}/nodes/{b['id']}/live", json={"action": "unblock"}, headers=ht)
    assert r.status_code == 409
    await tech.post(f"/api/projects/{pid}/nodes/{a['id']}/live", json={"action": "unblock"}, headers=ht)
    r = await tech.post(f"/api/projects/{pid}/nodes/{a['id']}/live", json={"action": "done"}, headers=ht)
    assert r.json()["finished_at"]

    board = (await chef.get(f"/api/projects/{pid}/live")).json()
    assert board["totals"]["termine"] == 1 and board["totals"]["percent"] == 50
    assert board["recent"][0]["title"] == "Couper le cœur"
    assert board["blocked"] == []
    # B ne doit plus rien attendre, et son responsable est prévenu qu'il peut démarrer
    chef_card = next(p for p in board["people"] if p["display_name"] == "chef")
    assert chef_card["next"]["waiting_on"] == []
    events = [n for n in (await chef.get("/api/me/notifications")).json()["items"] if n["event"] == "dependency_done"]
    assert events and "Relancer le DHCP" in events[0]["body"]

    # Le lecteur voit le tableau mais ne peut pas agir
    lecteur, csrf_l = await login("lecteur")
    assert (await lecteur.get(f"/api/projects/{pid}/live")).json()["can_act"] is False
    r = await lecteur.post(
        f"/api/projects/{pid}/nodes/{b['id']}/live", json={"action": "start"}, headers={"X-CSRF-Token": csrf_l}
    )
    assert r.status_code == 403
    externe, _ = await login("externe")
    assert (await externe.get(f"/api/projects/{pid}/live")).status_code == 404


async def test_statut_change_depuis_la_carte(ctx):
    """Passer une tâche à « bloqué » depuis la carte prévient aussi les chefs de projet."""
    pid = ctx["project"]
    chef, h, a, b, _ = await _setup(pid)
    tech, csrf_t = await login("tech")
    node = next(n for n in (await tech.get(f"/api/projects/{pid}/nodes")).json() if n["id"] == a["id"])
    r = await tech.patch(
        f"/api/projects/{pid}/nodes/{a['id']}",
        json={"version": node["version"], "status": "bloque"},
        headers={"X-CSRF-Token": csrf_t},
    )
    assert r.status_code == 200
    assert any(n["event"] == "blocked" for n in (await chef.get("/api/me/notifications")).json()["items"])


async def test_affectation_et_lecture(ctx):
    pid = ctx["project"]
    await _setup(pid)
    tech, csrf_t = await login("tech")
    ht = {"X-CSRF-Token": csrf_t}
    inbox = (await tech.get("/api/me/notifications")).json()
    assigned = [n for n in inbox["items"] if n["event"] == "assigned"]
    assert assigned and assigned[0]["title"] == "Nouvelle tâche : Couper le cœur"
    assert assigned[0]["body"] == "chef vous a affecté à « Couper le cœur »."

    assert (
        await tech.post("/api/me/notifications/read", json={"ids": [assigned[0]["id"]]}, headers=ht)
    ).status_code == 204
    assert (await tech.get("/api/me/notifications")).json()["unread"] == inbox["unread"] - 1
    await tech.post("/api/me/notifications/read", json={}, headers=ht)
    assert (await tech.get("/api/me/notifications")).json()["unread"] == 0
    assert (await tech.delete("/api/me/notifications", headers=ht)).status_code == 204
    assert (await tech.get("/api/me/notifications")).json()["items"] == []


async def test_notification_en_anglais(ctx):
    pid = ctx["project"]
    tech, csrf_t = await login("tech")
    await tech.put("/api/me/preferences", json={"lang": "en"}, headers={"X-CSRF-Token": csrf_t})
    await _setup(pid)
    items = (await tech.get("/api/me/notifications")).json()["items"]
    assert items[0]["title"] == "New task: Couper le cœur"


async def test_evenement_coupe(ctx):
    pid = ctx["project"]
    chef, csrf = await login("chef")
    r = await chef.put(
        "/api/me/notification-settings",
        json={"email": False, "events": {"assigned": True, "dependency_done": True, "blocked": False}},
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 200 and r.json()["events"]["blocked"] is False
    _, _, a, _, _ = await _setup(pid)
    tech, csrf_t = await login("tech")
    await tech.post(
        f"/api/projects/{pid}/nodes/{a['id']}/live", json={"action": "block"}, headers={"X-CSRF-Token": csrf_t}
    )
    assert not [n for n in (await chef.get("/api/me/notifications")).json()["items"] if n["event"] == "blocked"]


async def test_fenetre_d_intervention(ctx):
    pid = ctx["project"]
    chef, csrf = await login("chef")
    h = {"X-CSRF-Token": csrf}
    body = {"window_start": "2026-12-12T21:00:00Z", "window_end": "2026-12-13T05:00:00Z"}
    r = await chef.put(f"/api/projects/{pid}/window", json=body, headers=h)
    assert r.status_code == 200
    bad = {"window_start": "2026-12-13T06:00:00+01:00", "window_end": "2026-12-12T22:00:00+01:00"}
    assert (await chef.put(f"/api/projects/{pid}/window", json=bad, headers=h)).status_code == 422
    tech, csrf_t = await login("tech")
    assert (
        await tech.put(f"/api/projects/{pid}/window", json=body, headers={"X-CSRF-Token": csrf_t})
    ).status_code == 403
    board = (await chef.get(f"/api/projects/{pid}/live")).json()
    assert board["project"]["window_end"].startswith("2026-12-13T05:00:00")


# --- Canaux externes ---------------------------------------------------------------------


async def test_reglages_admin_et_mot_de_passe_cache(ctx):
    admin, csrf = await login("admin")
    h = {"X-CSRF-Token": csrf}
    r = await admin.put(
        "/api/admin/notifications", json={"email": True, "smtp": {"host": "smtp.exemple.fr"}}, headers=h
    )
    assert r.status_code == 422
    cfg = {
        "email": True,
        "teams": True,
        "webhook": True,
        "public_url": "https://mindmapper.exemple.fr",
        "smtp": {"host": "smtp.exemple.fr", "port": 587, "sender": "mm@exemple.fr", "password": "s3cret"},
    }
    r = await admin.put("/api/admin/notifications", json=cfg, headers=h)
    assert r.status_code == 200
    assert "password" not in r.json()["smtp"] and r.json()["smtp"]["has_password"] is True
    # Sans mot de passe dans la requête, on garde celui enregistré
    cfg["smtp"].pop("password")
    assert (await admin.put("/api/admin/notifications", json=cfg, headers=h)).json()["smtp"]["has_password"] is True
    chef, csrf_c = await login("chef")
    assert (await chef.get("/api/admin/notifications")).status_code == 403
    mine = (await chef.get("/api/me/notification-settings")).json()
    assert mine["available"] == {"email": True, "teams": True, "webhook": True, "allow_private": False}


@pytest.mark.parametrize(
    ("url", "private", "https_only", "ok"),
    [
        ("https://exemple.fr/hook", False, True, True),
        ("http://exemple.fr/hook", False, False, False),
        ("http://10.0.0.5/hook", True, False, True),
        ("https://10.0.0.5/hook", False, False, False),
        ("https://127.0.0.1/hook", True, False, False),
        ("https://[::1]/hook", True, False, False),
        ("https://169.254.169.254/latest", True, False, False),
        ("https://localhost/hook", True, False, False),
        ("https://user:pw@exemple.fr/hook", False, False, False),
        ("ftp://exemple.fr/x", False, False, False),
        ("https://[::ffff:127.0.0.1]/hook", True, False, False),
    ],
)
def test_adresses_de_webhook(url, private, https_only, ok):
    try:
        notify.check_url(url, allow_private=private, https_only=https_only, resolve=False)
        assert ok
    except notify.UnsafeTarget:
        assert not ok


async def test_webhook_local_refuse_au_reglage(ctx):
    chef, csrf = await login("chef")
    r = await chef.put(
        "/api/me/notification-settings",
        json={"webhook_url": "https://127.0.0.1:8000/api/admin/users"},
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 422


async def test_envois_externes(ctx, monkeypatch):
    """Mail, Teams et webhook partent après la réponse, chacun avec son format."""
    sent: list[notify.Delivery] = []
    monkeypatch.setattr(notify, "send_one", lambda cfg, d: sent.append(d))
    admin, csrf = await login("admin")
    cfg = {
        "email": True,
        "teams": True,
        "webhook": True,
        "public_url": "https://mm.exemple.fr/",
        "smtp": {"host": "smtp.exemple.fr", "sender": "mm@exemple.fr"},
    }
    assert (await admin.put("/api/admin/notifications", json=cfg, headers={"X-CSRF-Token": csrf})).status_code == 200
    tech, csrf_t = await login("tech")
    r = await tech.put(
        "/api/me/notification-settings",
        json={
            "email": True,
            "teams_url": "https://exemple.webhook.office.com/x",
            "webhook_url": "https://n8n.exemple.fr/h",
        },
        headers={"X-CSRF-Token": csrf_t},
    )
    assert r.status_code == 200, r.text
    pid = ctx["project"]
    await _setup(pid)
    channels = sorted(d.channel for d in sent if d.message.event == "assigned")
    assert channels == ["email", "teams", "webhook"]
    msg = sent[0].message
    assert msg.link == f"https://mm.exemple.fr/?projet={pid}"
    card = notify.teams_payload(msg)
    assert card["attachments"][0]["contentType"] == "application/vnd.microsoft.card.adaptive"
    assert notify.webhook_payload(msg)["task"]["title"] == "Couper le cœur"

    results = (await tech.post("/api/me/notification-settings/test", headers={"X-CSRF-Token": csrf_t})).json()
    assert {r["channel"]: r["ok"] for r in results} == {"app": True, "email": True, "teams": True, "webhook": True}


async def test_echec_d_envoi_rapporte(ctx, monkeypatch):
    def boom(cfg, d):
        raise OSError("connexion refusée")

    monkeypatch.setattr(notify, "send_one", boom)
    admin, csrf = await login("admin")
    h = {"X-CSRF-Token": csrf}
    cfg = {"email": True, "smtp": {"host": "smtp.exemple.fr", "sender": "mm@exemple.fr"}}
    await admin.put("/api/admin/notifications", json=cfg, headers=h)
    r = (await admin.post("/api/admin/notifications/test", json={"to": "chef@exemple.fr"}, headers=h)).json()
    assert r == {"channel": "email", "ok": False, "error": "connexion refusée"}


def test_vrai_mail_et_vrai_webhook():
    """Un vrai échange SMTP (sans chiffrement) et un vrai POST HTTP, sur des serveurs locaux de test."""
    import json
    import socketserver
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer

    received: dict = {}

    class Smtp(socketserver.StreamRequestHandler):
        def handle(self):
            self.wfile.write(b"220 test\r\n")
            data = False
            lines = []
            for raw in self.rfile:
                line = raw.decode().rstrip("\r\n")
                if data:
                    if line == ".":
                        data = False
                        received["mail"] = "\n".join(lines)
                        self.wfile.write(b"250 ok\r\n")
                    else:
                        lines.append(line)
                    continue
                cmd = line.split(" ")[0].upper()
                if cmd in ("EHLO", "HELO"):
                    self.wfile.write(b"250 test\r\n")
                elif cmd == "DATA":
                    data = True
                    self.wfile.write(b"354 go\r\n")
                elif cmd == "QUIT":
                    self.wfile.write(b"221 bye\r\n")
                    return
                else:
                    self.wfile.write(b"250 ok\r\n")

    class Hook(BaseHTTPRequestHandler):
        def do_POST(self):  # noqa: N802
            received["hook"] = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            self.send_response(200)
            self.end_headers()

        def log_message(self, *args):
            pass

    smtp = socketserver.TCPServer(("127.0.0.1", 0), Smtp)
    http = HTTPServer(("127.0.0.1", 0), Hook)
    for srv in (smtp, http):
        threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        cfg = notify.Smtp(host="127.0.0.1", port=smtp.server_address[1], security="none", sender="mm@exemple.fr")
        msg = notify.Message(event="blocked", title="Tâche bloquée : Cœur", body="Karim signale un blocage.")
        notify._send_mail(cfg, "chef@exemple.fr", "Chef", msg)
        assert "Subject: [Mind Mapper] " in received["mail"] and "Karim signale un blocage." in received["mail"]
        assert "chef@exemple.fr" in received["mail"]
        notify._post_json(f"http://127.0.0.1:{http.server_address[1]}/h", notify.webhook_payload(msg), "127.0.0.1")
        assert received["hook"]["event"] == "blocked" and received["hook"]["source"] == "mind-mapper"
    finally:
        smtp.shutdown()
        http.shutdown()


async def test_realise_des_taches(ctx):
    """Début et fin réels, notés à chaque changement de statut, lisibles par tout membre."""
    pid = ctx["project"]
    chef, h, a, b, _ = await _setup(pid)
    tech, csrf_t = await login("tech")
    ht = {"X-CSRF-Token": csrf_t}
    assert (await chef.get(f"/api/projects/{pid}/actuals")).json() == []
    await tech.post(f"/api/projects/{pid}/nodes/{a['id']}/live", json={"action": "start"}, headers=ht)
    await tech.post(f"/api/projects/{pid}/nodes/{a['id']}/live", json={"action": "done"}, headers=ht)
    lecteur, _ = await login("lecteur")
    rows = (await lecteur.get(f"/api/projects/{pid}/actuals")).json()
    assert [r["node_id"] for r in rows] == [a["id"]]
    assert rows[0]["started_at"] and rows[0]["finished_at"] and rows[0]["started_at"] <= rows[0]["finished_at"]
    externe, _ = await login("externe")
    assert (await externe.get(f"/api/projects/{pid}/actuals")).status_code == 404
