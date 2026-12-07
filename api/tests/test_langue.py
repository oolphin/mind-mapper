"""Interface en français ou en anglais : messages de l'API, libellés d'origine, préférence du compte."""

import ast
import pathlib

from httpx import ASGITransport, AsyncClient

from app import custom, kinds
from app.i18n import pick_lang, translate
from app.main import app

from .conftest import login

EN = {"Accept-Language": "en"}


def test_choix_de_la_langue():
    assert pick_lang(None) == "fr"
    assert pick_lang("en-GB,en;q=0.9") == "en"
    assert pick_lang("de-DE,de;q=0.9,en;q=0.5") == "en"
    assert pick_lang("fr-FR,fr;q=0.9,en;q=0.8") == "fr"
    assert pick_lang("en;q=0.2,fr;q=0.8") == "fr"
    assert pick_lang("es") == "fr"


def test_messages_variables_et_assembles():
    assert translate("Session expirée", "fr") == "Session expirée"
    assert translate("Session expirée", "en") == "Session expired"
    assert (
        translate("nouveau réseau : 10.0.0.5/24 n'est pas l'adresse du réseau, vouliez-vous dire 10.0.0.0/24 ?", "en")
        == "new network: 10.0.0.5/24 is not the network address, did you mean 10.0.0.0/24?"
    )
    assert (
        translate("ligne 4 (srv-01) : nouvelle IP invalide, doublon avec srv-02", "en")
        == "row 4 (srv-01): invalid new IP, duplicate of srv-02"
    )
    assert translate("Trop de tentatives. Réessayez dans 1 minute.", "en").endswith("in 1 minute.")
    assert translate("Trop de tentatives. Réessayez dans 15 minutes.", "en").endswith("in 15 minutes.")
    # Texte inconnu : rendu tel quel
    assert translate("Réunion de lancement", "en") == "Réunion de lancement"


def test_chaque_message_d_erreur_a_sa_traduction():
    """Un message ajouté dans HTTPException sans traduction anglaise fait échouer ce test."""
    missing = []
    for path in pathlib.Path("app").rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "HTTPException" and len(node.args) > 1:
                arg = node.args[1]
                if isinstance(arg, ast.Constant) and isinstance(arg.value, str) and " " in arg.value:
                    if translate(arg.value, "en") == arg.value:
                        missing.append(f"{path}: {arg.value}")
    assert missing == []


def test_libelles_d_origine_tous_traduits():
    for key in kinds.LABELS:
        assert kinds.label(key, "en") != kinds.LABELS[key] or key == "wifi"
        for phase, tasks in kinds.starter_tree(key):
            assert phase in kinds.EN
            assert all(t in kinds.EN for t, _ in tasks)
    for tpl in custom.default_checklists().items:
        assert tpl.label_en and len(tpl.items_en) == len(tpl.items)


async def test_erreurs_traduites_et_francais_par_defaut(ctx):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as anon:
        assert (await anon.get("/api/auth/me")).json()["detail"] == "Authentification requise"
        assert (await anon.get("/api/auth/me", headers=EN)).json()["detail"] == "Authentication required"
        r = await anon.post("/api/auth/login", json={"email": "chef@exemple.fr", "password": "faux"}, headers=EN)
        assert r.status_code == 401 and r.json()["detail"] == "Invalid credentials"


async def test_contenu_saisi_jamais_traduit(ctx):
    chef, csrf = await login("chef")
    h = {"X-CSRF-Token": csrf, **EN}
    pid = ctx["project"]
    r = await chef.post(f"/api/projects/{pid}/nodes", json={"kind": "phase", "title": "Session expirée"}, headers=h)
    assert r.status_code == 201
    titles = [n["title"] for n in (await chef.get(f"/api/projects/{pid}/nodes", headers=EN)).json()]
    assert "Session expirée" in titles


async def test_problemes_de_plan_traduits(ctx):
    chef, csrf = await login("chef")
    pid = ctx["project"]
    body = {"label": "Bureaux", "old_cidr": None, "new_cidr": "10.1.2.3/24", "new_gateway": None}
    r = await chef.post(f"/api/projects/{pid}/addressing/plans", json=body, headers={"X-CSRF-Token": csrf, **EN})
    assert r.status_code == 422
    assert "is not the network address, did you mean 10.1.2.0/24?" in str(r.json())


async def test_preference_de_langue_sur_le_compte(ctx):
    chef, csrf = await login("chef")
    h = {"X-CSRF-Token": csrf}
    await chef.put("/api/me/preferences", json={"theme_mode": "dark"}, headers=h)
    me = (await chef.put("/api/me/preferences", json={"lang": "en"}, headers=h)).json()
    assert me["lang"] == "en" and me["theme_mode"] == "dark"
    me = (await chef.put("/api/me/preferences", json={"theme_mode": "light"}, headers=h)).json()
    assert me["lang"] == "en" and me["theme_mode"] == "light"
    assert (await chef.put("/api/me/preferences", json={"lang": "de"}, headers=h)).status_code == 422


async def test_reglages_publics_en_anglais(ctx):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as anon:
        fr = (await anon.get("/api/settings")).json()
        en = (await anon.get("/api/settings", headers=EN)).json()
    assert fr["statuses"]["termine"]["label"] == "Terminé"
    assert en["statuses"]["termine"]["label"] == "Done"
    assert {k["key"]: k["label"] for k in en["kinds"]}["serveurs"] == "Server migration"
    assert {c["key"]: c["label"] for c in en["checklists"]}["switch"] == "Switch replacement"


async def test_libelle_personnalise_garde_tel_quel(ctx):
    admin, csrf = await login("admin")
    h = {"X-CSRF-Token": csrf}
    full = (await admin.get("/api/admin/settings")).json()
    statuses = {**full["statuses"], "bloque": {"label": "En attente client", "color": "#aa5500"}}
    items = full["kinds"]["items"]
    for k in items:
        if k["key"] == "wifi":
            k["label"], k["label_en"] = "Wifi invités", None
        if k["key"] == "serveurs":
            k["label_en"] = "Datacenter move"
    r = await admin.put("/api/admin/settings", json={"statuses": statuses, "kinds": {"items": items}}, headers=h)
    assert r.status_code == 200
    en = (await admin.get("/api/settings", headers=EN)).json()
    assert en["statuses"]["bloque"]["label"] == "En attente client"
    assert en["statuses"]["termine"]["label"] == "Done"
    labels = {k["key"]: k["label"] for k in en["kinds"]}
    assert labels["wifi"] == "Wifi invités"
    assert labels["serveurs"] == "Datacenter move"


async def test_carte_de_depart_et_modele_en_anglais(ctx):
    chef, csrf = await login("chef")
    h = {"X-CSRF-Token": csrf, **EN}
    p = (
        await chef.post("/api/projects", json={"code": "SRV-EN", "title": "Move", "kind": "serveurs"}, headers=h)
    ).json()
    nodes = (await chef.get(f"/api/projects/{p['id']}/nodes")).json()
    titles = {n["title"] for n in nodes}
    assert {"Scoping", "Migration", "Closure", "Backups checked"} <= titles
    task = next(n for n in nodes if n["title"] == "Backups checked")
    url = f"/api/projects/{p['id']}/nodes/{task['id']}/checklist/template"
    node = (await chef.post(url, json={"template": "switch"}, headers=h)).json()
    assert node["checklist"][0]["label"] == "Back up the current configuration"
    # Sans en-tête, la carte reste en français
    hf = {"X-CSRF-Token": csrf}
    p2 = await chef.post("/api/projects", json={"code": "SRV-FR", "title": "Bascule", "kind": "serveurs"}, headers=hf)
    titles = {n["title"] for n in (await chef.get(f"/api/projects/{p2.json()['id']}/nodes")).json()}
    assert "Sauvegardes vérifiées" in titles
