"""Audit de sécurité du 10/12 : chaque faille trouvée a son test, écrit pour échouer avant le
correctif. Plus les protections ajoutées contre le vol de cookie et les clés d'accès."""

import threading
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer

from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, update

from app import custom, report
from app.db import get_db
from app.main import app
from app.models import Passkey, UserSession

from .cle_logicielle import SoftKey
from .conftest import PASSWORD, login


async def _db():
    gen = app.dependency_overrides[get_db]()
    return gen, await gen.__anext__()


async def _policy(**changes) -> None:
    gen, db = await _db()
    value = (await custom.load(db, "account_security")).model_copy(update=changes)
    await custom.save(db, "account_security", value)
    await db.commit()
    await gen.aclose()


async def _me(client) -> str:
    return (await client.get("/api/auth/me")).json()["user"]["id"]


# --- Élévation de privilèges ---------------------------------------------------------------------


async def test_equipe_piege_ne_donne_aucun_droit(ctx):
    """Avant : n'importe qui créait une équipe, y mettait le chef de projet sans son accord et
    lisait ou modifiait ses temps et ses absences."""
    pid = ctx["project"]
    chef, hc = await login("chef")
    chef_id = await _me(chef)
    task = (
        await chef.post(
            f"/api/projects/{pid}/nodes", json={"kind": "tache", "title": "T"}, headers={"X-CSRF-Token": hc}
        )
    ).json()
    entry = (
        await chef.post(
            f"/api/projects/{pid}/nodes/{task['id']}/time",
            json={"day": "2026-12-01", "minutes": 60, "note": "note confidentielle"},
            headers={"X-CSRF-Token": hc},
        )
    ).json()

    lect, cl = await login("lecteur")
    h = {"X-CSRF-Token": cl}
    team = (await lect.post("/api/teams", json={"name": "Piège"}, headers=h)).json()
    r = await lect.put(f"/api/teams/{team['id']}/members", json={"user_id": chef_id}, headers=h)
    assert r.status_code == 200
    assert [i["display_name"] for i in r.json()["invitations"]] == ["chef"]
    # Rien de plus tant que le chef n'a pas accepté
    assert (await lect.get(f"/api/people/{chef_id}")).json()["access"] == "shared"
    r = await lect.post(
        f"/api/projects/{pid}/nodes/{task['id']}/time",
        json={"user_id": chef_id, "day": "2026-12-02", "minutes": 600},
        headers=h,
    )
    assert r.status_code == 403
    assert (await lect.delete(f"/api/projects/{pid}/time/{entry['id']}", headers=h)).status_code == 403
    r = await lect.put(f"/api/people/{chef_id}/work-pattern", json={"hours_per_day": 1, "work_days": [7]}, headers=h)
    assert r.status_code in (403, 404)

    # Le chef refuse : l'invitation disparaît
    invites = (await chef.get("/api/me/team-invitations")).json()
    assert [i["team_name"] for i in invites] == ["Piège"]
    r = await chef.delete(f"/api/teams/{team['id']}/invitations/{chef_id}", headers={"X-CSRF-Token": hc})
    assert r.status_code == 204
    assert (await chef.get("/api/me/team-invitations")).json() == []

    # Même s'il acceptait, un lecteur manager ne saisit pas de temps pour les autres
    await lect.put(f"/api/teams/{team['id']}/members", json={"user_id": chef_id}, headers=h)
    await chef.post(f"/api/teams/{team['id']}/invitations/accept", headers={"X-CSRF-Token": hc})
    r = await lect.post(
        f"/api/projects/{pid}/nodes/{task['id']}/time",
        json={"user_id": chef_id, "day": "2026-12-02", "minutes": 600},
        headers=h,
    )
    assert r.status_code == 403


async def test_demandeur_ne_s_approuve_pas_son_changement(ctx):
    pid = ctx["project"]
    tech, ct = await login("tech")
    h = {"X-CSRF-Token": ct}
    me = await _me(tech)
    ch = (await tech.post(f"/api/projects/{pid}/changes", json={"title": "Risqué", "prefill": False}, headers=h)).json()
    assert ch["can_designate"] is False
    dates = {"planned_start": "2027-01-10T08:00:00Z", "planned_end": "2027-01-10T10:00:00Z"}
    r = await tech.patch(
        f"/api/changes/{ch['id']}", json={"version": ch["version"], "approvers": [me], **dates}, headers=h
    )
    assert r.status_code == 403
    r = await tech.patch(f"/api/changes/{ch['id']}", json={"version": ch["version"], **dates}, headers=h)
    assert r.status_code == 200
    r = await tech.post(f"/api/changes/{ch['id']}/submit", headers=h)
    assert r.json()["state"] == "soumis" and me not in [p["id"] for p in r.json()["board"]]
    r = await tech.post(f"/api/changes/{ch['id']}/decision", json={"decision": "approuve"}, headers=h)
    assert r.status_code == 403

    # Le chef ne se désigne pas non plus sur sa propre demande
    chef, cc = await login("chef")
    hc = {"X-CSRF-Token": cc}
    chef_id = await _me(chef)
    mine = (
        await chef.post(f"/api/projects/{pid}/changes", json={"title": "Le mien", "prefill": False}, headers=hc)
    ).json()
    r = await chef.patch(
        f"/api/changes/{mine['id']}", json={"version": mine["version"], "approvers": [chef_id]}, headers=hc
    )
    assert r.status_code == 422

    # « standard » proposé par un technicien : circuit normal, pas d'approbation d'office
    std = (
        await tech.post(
            f"/api/projects/{pid}/changes", json={"title": "Std", "category": "standard", "prefill": False}, headers=h
        )
    ).json()
    await tech.patch(f"/api/changes/{std['id']}", json={"version": std["version"], **dates}, headers=h)
    assert (await tech.post(f"/api/changes/{std['id']}/submit", headers=h)).json()["state"] == "soumis"


async def test_vérifications_reseau_trop_large_ignore(ctx):
    ext, ce = await login("externe")
    h = {"X-CSRF-Token": ce}
    pid = (await ext.post("/api/projects", json={"code": "SCAN", "title": "scan"}, headers=h)).json()["id"]
    r = await ext.post(
        f"/api/projects/{pid}/addressing/plans", json={"label": "x", "new_cidr": "10.0.0.0/8"}, headers=h
    )
    assert r.status_code == 201, r.text
    r = await ext.post(
        f"/api/projects/{pid}/checks/try", json={"kind": "tcp", "target": "10.1.2.3", "port": 22}, headers=h
    )
    assert "en dehors des réseaux autorisés" in r.text


async def test_annuaire_restreint(ctx):
    lect, _ = await login("lecteur")
    assert "externe" in {p["display_name"] for p in (await lect.get("/api/users")).json()}
    await _policy(directory_scope="shared")
    names = {p["display_name"] for p in (await lect.get("/api/users")).json()}
    assert "externe" not in names and {"chef", "tech", "lecteur"} <= names
    chef, _ = await login("chef")
    assert "externe" in {p["display_name"] for p in (await chef.get("/api/users")).json()}


# --- Injection, SSRF -------------------------------------------------------------------------------


class _Service(BaseHTTPRequestHandler):
    hits: list[str] = []

    def do_GET(self):  # noqa: N802
        _Service.hits.append(self.path)
        self.send_response(418)
        self.end_headers()

    def log_message(self, *a):
        pass


async def test_service_ia_personnel_sans_ssrf(ctx):
    srv = HTTPServer(("127.0.0.1", 0), _Service)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        admin, ca = await login("admin")
        r = await admin.put(
            "/api/admin/ink-engine",
            json={"allow_personal": True, "allow_personal_url": True},
            headers={"X-CSRF-Token": ca},
        )
        assert r.status_code == 200, r.text
        lect, cl = await login("lecteur")
        url = f"http://127.0.0.1:{srv.server_address[1]}/interne"
        r = await lect.post(
            "/api/me/ink-engine/personal/test",
            json={"kind": "ollama", "url": url, "model": "m"},
            headers={"X-CSRF-Token": cl},
        )
        assert r.json()["ok"] is False and "refusée" in r.json()["message"]
        assert _Service.hits == []
    finally:
        srv.shutdown()


def test_pied_de_page_pdf_echappe():
    out = report.css_text('Acme</style><h1>x"; } body{display:none} · LYO')
    assert "<" not in out and '"' not in out and "{" not in out and ";" not in out
    assert out.endswith(" · LYO")


# --- Force brute ----------------------------------------------------------------------------------


async def test_connexion_reussie_ne_remet_pas_le_compteur_ip_a_zero(ctx):
    transport = ASGITransport(app=app, client=("203.0.113.7", 1))
    async with AsyncClient(transport=transport, base_url="http://test") as cl:
        for i in range(19):
            r = await cl.post("/api/auth/login", json={"email": f"v{i}@exemple.fr", "password": "Spring2026!!"})
            assert r.status_code == 401
        r = await cl.post("/api/auth/login", json={"email": "lecteur@exemple.fr", "password": PASSWORD})
        assert r.status_code == 200
        r = await cl.post("/api/auth/login", json={"email": "w@exemple.fr", "password": "Spring2026!!"})
        assert r.status_code == 401
        r = await cl.post("/api/auth/login", json={"email": "w2@exemple.fr", "password": "Spring2026!!"})
        assert r.status_code == 429


# --- Vol de cookie ---------------------------------------------------------------------------------


async def test_cookie_de_session_httponly_strict(ctx):
    client = AsyncClient(transport=ASGITransport(app=app), base_url="http://test")
    r = await client.post("/api/auth/login", json={"email": "chef@exemple.fr", "password": PASSWORD})
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie and "path=/" in cookie


async def test_cookie_rejoue_depuis_un_autre_navigateur(ctx):
    chef, _ = await login("chef")
    token = chef.cookies.get("mm_session")
    thief = AsyncClient(transport=ASGITransport(app=app), base_url="http://test", headers={"User-Agent": "curl/8.0"})
    thief.cookies.set("mm_session", token)
    assert (await thief.get("/api/auth/me")).status_code == 401
    # La session est fermée pour tout le monde : le vrai titulaire se reconnecte
    assert (await chef.get("/api/auth/me")).status_code == 401
    gen, db = await _db()
    from app.models import AuditLog

    assert (await db.execute(select(AuditLog).where(AuditLog.action == "session_hijack"))).first() is not None
    await gen.aclose()


async def test_cookie_lie_au_reseau(ctx):
    await _policy(session_bind_ip="network")
    a = AsyncClient(transport=ASGITransport(app=app, client=("198.51.100.10", 1)), base_url="http://test")
    r = await a.post("/api/auth/login", json={"email": "chef@exemple.fr", "password": PASSWORD})
    assert r.status_code == 200
    same_net = AsyncClient(transport=ASGITransport(app=app, client=("198.51.100.77", 1)), base_url="http://test")
    same_net.cookies.set("mm_session", a.cookies.get("mm_session"))
    assert (await same_net.get("/api/auth/me")).status_code == 200
    other = AsyncClient(transport=ASGITransport(app=app, client=("203.0.113.5", 1)), base_url="http://test")
    other.cookies.set("mm_session", a.cookies.get("mm_session"))
    assert (await other.get("/api/auth/me")).status_code == 401


async def test_jeton_renouvele(ctx):
    chef, csrf = await login("chef")
    old = chef.cookies.get("mm_session")
    gen, db = await _db()
    await db.execute(update(UserSession).values(created_at=datetime.now(UTC) - timedelta(minutes=16)))
    await db.commit()
    r = await chef.get("/api/auth/me")
    assert r.status_code == 200 and "mm_session=" in r.headers.get("set-cookie", "")
    new = chef.cookies.get("mm_session")
    assert new and new != old
    # Même jeton CSRF : l'interface ne voit rien
    r = await chef.post("/api/teams", json={"name": "Après renouvellement"}, headers={"X-CSRF-Token": csrf})
    assert r.status_code == 201
    # L'ancien jeton sert encore quelques secondes, puis plus du tout
    stale = AsyncClient(transport=ASGITransport(app=app), base_url="http://test")
    stale.cookies.set("mm_session", old)
    assert (await stale.get("/api/auth/me")).status_code == 200
    await db.execute(
        update(UserSession).where(UserSession.replaced_at.is_not(None)).values(expires_at=datetime.now(UTC))
    )
    await db.commit()
    assert (await stale.get("/api/auth/me")).status_code == 401
    # Une seule session dans « Mes sessions »
    assert len((await chef.get("/api/auth/sessions")).json()) == 1
    await gen.aclose()


async def test_mode_administrateur_renforce(ctx):
    admin, ca = await login("admin")
    h = {"X-CSRF-Token": ca}
    body = {"email": "nouveau@exemple.fr", "display_name": "Nouveau"}
    gen, db = await _db()
    await db.execute(update(UserSession).values(auth_at=datetime.now(UTC) - timedelta(minutes=11)))
    await db.commit()
    r = await admin.post("/api/admin/users", json=body, headers=h)
    assert r.status_code == 403 and r.json()["detail"] == "reauth_required"
    assert (await admin.post("/api/auth/reauth", json={"password": "faux-mot-de-passe"}, headers=h)).status_code == 400
    assert (await admin.post("/api/auth/reauth", json={"password": PASSWORD}, headers=h)).status_code == 204
    r = await admin.post("/api/admin/users", json=body, headers=h)
    assert r.status_code in (200, 201), r.text
    await gen.aclose()


# --- Portail client --------------------------------------------------------------------------------


async def test_portail_mot_de_passe_change_ferme_les_sessions(ctx):
    pid = ctx["project"]
    chef, cc = await login("chef")
    h = {"X-CSRF-Token": cc}
    r = await chef.post(
        f"/api/projects/{pid}/portal/accesses",
        json={"name": "Client", "password": "Portail-Client-2026", "days": 30},
        headers=h,
    )
    assert r.status_code == 201, r.text
    access, token = r.json(), r.json()["link"].split("#", 1)[1]
    guest = AsyncClient(transport=ASGITransport(app=app), base_url="http://test")
    r = await guest.post("/api/portal/session", json={"token": token, "password": "Portail-Client-2026"})
    assert r.status_code == 200, r.text
    copy = AsyncClient(transport=ASGITransport(app=app), base_url="http://test")
    copy.cookies = guest.cookies
    assert (await copy.get("/api/portal/overview")).status_code == 200
    r = await chef.patch(
        f"/api/projects/{pid}/portal/accesses/{access['id']}", json={"password": "Nouveau-Portail-2026"}, headers=h
    )
    assert r.status_code == 200, r.text
    assert (await copy.get("/api/portal/overview")).status_code == 401

    # Déconnexion : une copie du cookie ne sert plus
    r = await guest.post("/api/portal/session", json={"token": token, "password": "Nouveau-Portail-2026"})
    stolen = dict(guest.cookies)
    await guest.post("/api/portal/logout", headers={"X-Portal": "1"})
    replay = AsyncClient(transport=ASGITransport(app=app), base_url="http://test", cookies=stolen)
    assert (await replay.get("/api/portal/overview")).status_code == 401


# --- Clés d'accès ----------------------------------------------------------------------------------


async def test_cle_d_acces_enregistrement_connexion_ressaisie(ctx):
    admin, ca = await login("admin")
    h = {"X-CSRF-Token": ca}
    key = SoftKey()
    r = await admin.post("/api/auth/passkeys/begin", headers=h)
    assert r.status_code == 200, r.text
    begin = r.json()
    assert begin["options"]["authenticatorSelection"]["userVerification"] == "required"
    r = await admin.post(
        "/api/auth/passkeys/finish",
        json={"flow": begin["flow"], "credential": key.create(begin["options"]), "name": "Portable"},
        headers=h,
    )
    assert r.status_code == 201, r.text
    assert [k["name"] for k in (await admin.get("/api/auth/passkeys")).json()] == ["Portable"]
    # Le même défi ne sert pas deux fois
    r = await admin.post(
        "/api/auth/passkeys/finish", json={"flow": begin["flow"], "credential": key.create(begin["options"])}, headers=h
    )
    assert r.status_code == 400

    # Connexion sans mot de passe
    web = AsyncClient(transport=ASGITransport(app=app), base_url="http://test")
    begin = (await web.post("/api/auth/passkey/begin")).json()
    r = await web.post(
        "/api/auth/passkey/finish", json={"flow": begin["flow"], "credential": key.get(begin["options"])}
    )
    assert r.status_code == 200, r.text
    assert r.json()["user"]["is_admin"] is True
    assert (await web.get("/api/auth/me")).status_code == 200

    # Réponse fabriquée pour un autre site (hameçonnage) : refusée
    phish = AsyncClient(transport=ASGITransport(app=app), base_url="http://test")
    begin = (await phish.post("/api/auth/passkey/begin")).json()
    forged = key.get(begin["options"], origin="https://mind-mapper.example.net")
    assert (
        await phish.post("/api/auth/passkey/finish", json={"flow": begin["flow"], "credential": forged})
    ).status_code == 401
    # Sans vérification de l'utilisateur (ni code, ni biométrie) : refusée
    begin = (await phish.post("/api/auth/passkey/begin")).json()
    no_uv = key.get(begin["options"], uv=False)
    assert (
        await phish.post("/api/auth/passkey/finish", json={"flow": begin["flow"], "credential": no_uv})
    ).status_code == 401

    # Ressaisie par clé d'accès pour le mode administrateur renforcé
    gen, db = await _db()
    await db.execute(update(UserSession).values(auth_at=datetime.now(UTC) - timedelta(minutes=30)))
    await db.commit()
    csrf = r.json()["csrf_token"] if False else (await web.get("/api/auth/me")).json()["csrf_token"]
    hw = {"X-CSRF-Token": csrf}
    assert (await web.put("/api/admin/settings", json={}, headers=hw)).json().get("detail") == "reauth_required"
    begin = (await web.post("/api/auth/reauth/passkey/begin", headers=hw)).json()
    r = await web.post(
        "/api/auth/reauth/passkey/finish",
        json={"flow": begin["flow"], "credential": key.get(begin["options"])},
        headers=hw,
    )
    assert r.status_code == 204, r.text

    # Clés imposées aux administrateurs : le mot de passe seul ne suffit plus
    await _policy(passkey_admins_only=True)
    r = await AsyncClient(transport=ASGITransport(app=app), base_url="http://test").post(
        "/api/auth/login", json={"email": "admin@exemple.fr", "password": PASSWORD}
    )
    assert r.status_code == 401 and r.json()["detail"]["code"] == "passkey_required"
    # Un compte non administrateur n'est pas concerné
    await login("chef")
    stored = (await db.execute(select(Passkey))).scalar_one()
    assert stored.sign_count == key.count
    await gen.aclose()
