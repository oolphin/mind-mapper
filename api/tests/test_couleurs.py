"""Couleurs de repérage sur les tâches et sur l'intervention."""

import io
import json
import warnings

from openpyxl import load_workbook

from .conftest import login
from .test_suppressions import _tree


async def test_couleur_tache_et_retrait(ctx):
    pid = ctx["project"]
    chef, csrf = await login("chef")
    h = {"X-CSRF-Token": csrf}
    root, child, sub = await _tree(chef, csrf, pid)

    # Choisie en majuscules, rangée en minuscules
    r = await chef.patch(
        f"/api/projects/{pid}/nodes/{root['id']}", json={"color": "#1A63C4", "version": root["version"]}, headers=h
    )
    assert r.status_code == 200, r.text
    assert r.json()["color"] == "#1a63c4"

    # Tout ce qui n'est pas #rrggbb est refusé (pas de nom CSS, pas d'url, pas de var())
    for bad in ("red", "#12345", "url(x)", "#1a63c4;background:red", "var(--accent)"):
        r = await chef.patch(
            f"/api/projects/{pid}/nodes/{child['id']}", json={"color": bad, "version": child["version"]}, headers=h
        )
        assert r.status_code == 422, bad

    # Le technicien suit l'avancement mais ne colorie pas la carte
    tech, csrf_t = await login("tech")
    r = await tech.patch(
        f"/api/projects/{pid}/nodes/{child['id']}",
        json={"color": "#0b7a55", "version": child["version"]},
        headers={"X-CSRF-Token": csrf_t},
    )
    assert r.status_code == 403

    # null retire la couleur
    node = r = await chef.patch(
        f"/api/projects/{pid}/nodes/{root['id']}", json={"color": None, "version": root["version"] + 1}, headers=h
    )
    assert node.status_code == 200 and node.json()["color"] is None


async def test_couleur_intervention(ctx):
    pid = ctx["project"]
    chef, csrf = await login("chef")
    h = {"X-CSRF-Token": csrf}
    r = await chef.put(f"/api/projects/{pid}/color", json={"color": "#C4004F"}, headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["color"] == "#c4004f"
    listed = {p["id"]: p for p in (await chef.get("/api/projects")).json()}
    assert listed[str(pid)]["color"] == "#c4004f"
    assert (await chef.put(f"/api/projects/{pid}/color", json={"color": "rose"}, headers=h)).status_code == 422

    tech, csrf_t = await login("tech")
    r = await tech.put(f"/api/projects/{pid}/color", json={"color": None}, headers={"X-CSRF-Token": csrf_t})
    assert r.status_code == 403

    r = await chef.put(f"/api/projects/{pid}/color", json={"color": None}, headers=h)
    assert r.status_code == 200 and r.json()["color"] is None


async def test_couleur_mes_taches_heritee(ctx):
    """Une sous-tâche sans couleur prend celle de son parent le plus proche dans « Mes tâches »."""
    pid = ctx["project"]
    chef, csrf = await login("chef")
    h = {"X-CSRF-Token": csrf}
    root, child, sub = await _tree(chef, csrf, pid)
    await chef.patch(
        f"/api/projects/{pid}/nodes/{root['id']}", json={"color": "#7c3aed", "version": root["version"]}, headers=h
    )
    await chef.put(f"/api/projects/{pid}/color", json={"color": "#0b7a55"}, headers=h)
    me = next(u for u in (await chef.get("/api/users")).json() if u["display_name"] == "chef")
    await chef.put(f"/api/projects/{pid}/nodes/{sub['id']}/assignees/{me['id']}", json={}, headers=h)
    mine = (await chef.get("/api/me/tasks")).json()
    assert len(mine) == 1
    assert mine[0]["color"] == "#7c3aed" and mine[0]["project_color"] == "#0b7a55"


async def test_couleur_export_import_corbeille(ctx):
    pid = ctx["project"]
    chef, csrf = await login("chef")
    h = {"X-CSRF-Token": csrf}
    root, child, sub = await _tree(chef, csrf, pid)
    await chef.patch(
        f"/api/projects/{pid}/nodes/{child['id']}", json={"color": "#ea580c", "version": child["version"]}, headers=h
    )
    await chef.put(f"/api/projects/{pid}/color", json={"color": "#2563eb"}, headers=h)

    data = (await chef.get(f"/api/projects/{pid}/export")).json()
    assert data["project"]["color"] == "#2563eb"
    by_title = {n["title"]: n for n in data["nodes"]}
    assert by_title["Tâche"]["color"] == "#ea580c" and "color" not in by_title["Phase"]
    r = await chef.post("/api/projects/import", content=json.dumps(data), headers=h)
    assert r.status_code == 201, r.text
    new = r.json()["id"]
    copy = {n["title"]: n for n in (await chef.get(f"/api/projects/{new}/nodes")).json()}
    assert copy["Tâche"]["color"] == "#ea580c" and copy["Phase"]["color"] is None
    listed = {p["id"]: p for p in (await chef.get("/api/projects")).json()}
    assert listed[new]["color"] == "#2563eb"

    # Une couleur mal formée dans un fichier est refusée à la vérification
    data["nodes"][0]["color"] = "javascript:alert(1)"
    assert (await chef.post("/api/projects/import?check=true", content=json.dumps(data), headers=h)).status_code == 422

    # Corbeille : la couleur revient avec la tâche
    r = await chef.delete(f"/api/projects/{pid}/nodes/{child['id']}", headers=h)
    assert r.status_code == 200, r.text
    r = await chef.post(f"/api/projects/{pid}/trash/{r.json()['trash_id']}/restore", headers=h)
    assert r.status_code == 200, r.text
    back = {n["title"]: n for n in (await chef.get(f"/api/projects/{pid}/nodes")).json()}
    assert back["Tâche"]["color"] == "#ea580c"


async def test_couleur_dans_les_exports(ctx):
    pid = ctx["project"]
    chef, csrf = await login("chef")
    h = {"X-CSRF-Token": csrf}
    root, child, sub = await _tree(chef, csrf, pid)
    await chef.patch(
        f"/api/projects/{pid}/nodes/{root['id']}", json={"color": "#7c3aed", "version": root["version"]}, headers=h
    )
    body = {"columns": ["title", "color", "status"]}
    r = await chef.post(f"/api/projects/{pid}/exports/xlsx", json=body, headers=h)
    assert r.status_code == 200, r.text
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        wb = load_workbook(io.BytesIO(r.content))
    ws = wb["Tâches"]
    heads = [c.value for c in ws[1]]
    assert heads[:3] == ["Tâche", "Couleur", "Statut"]
    rows = {ws.cell(row=i, column=1).value: i for i in range(2, ws.max_row + 1)}
    # La couleur de la phase se lit sur ses sous-tâches (héritée)
    assert ws.cell(row=rows["Phase"], column=2).value == "#7c3aed"
    assert ws.cell(row=rows["Sous-tâche"], column=2).value == "#7c3aed"
    title = ws.cell(row=rows["Phase"], column=1)
    assert title.border.left.color.rgb.upper().endswith("7C3AED")

    r = await chef.post(f"/api/projects/{pid}/exports/csv", json=body, headers=h)
    assert "#7c3aed" in r.content.decode("utf-8-sig")
    for fmt in ("pdf", "pptx"):
        r = await chef.post(f"/api/projects/{pid}/exports/{fmt}", json=body, headers=h)
        assert r.status_code == 200, (fmt, r.text)


async def test_couleurs_de_l_organisation(ctx):
    admin, csrf = await login("admin")
    h = {"X-CSRF-Token": csrf}
    # Par défaut : la palette standard, aucune couleur perso, couleur libre permise
    pub = (await admin.get("/api/settings")).json()
    assert pub["colors"] == {"palette": "standard", "custom": [], "allow_free": True}

    body = {
        "colors": {
            "palette": "pastel",
            "custom": [{"name": " Charte LAB-INF0 ", "hex": "#FFD800"}, {"name": "Réseau", "hex": "#0f6fde"}],
            "allow_free": False,
        }
    }
    r = await admin.put("/api/admin/settings", json=body, headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["colors"]["custom"][0] == {"name": "Charte LAB-INF0", "hex": "#ffd800"}
    assert "colors" in r.json()["customized"]
    pub = (await admin.get("/api/settings")).json()
    assert pub["colors"]["palette"] == "pastel" and len(pub["colors"]["custom"]) == 2

    # La même couleur deux fois, un code non hexadécimal, un jeu inconnu : refusés
    for bad in (
        {"custom": [{"hex": "#ffd800"}, {"hex": "#FFD800"}]},
        {"custom": [{"hex": "rgb(255,216,0)"}]},
        {"palette": "fluo"},
    ):
        assert (await admin.put("/api/admin/settings", json={"colors": bad}, headers=h)).status_code == 422, bad

    # Suppression : retour aux réglages d'origine
    r = await admin.delete("/api/admin/settings/colors", headers=h)
    assert r.status_code == 200 and r.json()["colors"]["custom"] == []

    # Réservé à l'administrateur
    chef, csrf_c = await login("chef")
    r = await chef.put("/api/admin/settings", json=body, headers={"X-CSRF-Token": csrf_c})
    assert r.status_code == 403


async def test_palettes_de_theme_perso(ctx):
    admin, csrf = await login("admin")
    h = {"X-CSRF-Token": csrf}
    light = {"bg": "#fff8e1", "surface": "#ffffff", "ink": "#1f1a00", "muted": "#5c5323", "line": "#e8dca8"}
    dark = {"bg": "#14120a", "surface": "#1e1b10", "ink": "#f5efd6", "muted": "#c2b98f", "line": "#3a3520"}
    theme = (await admin.get("/api/admin/settings")).json()["theme"]
    theme |= {
        "preset": "perso-charte",
        "palettes": [{"key": "perso-charte", "label": "Charte", "light": light, "dark": dark}],
    }
    r = await admin.put("/api/admin/settings", json={"theme": theme}, headers=h)
    assert r.status_code == 200, r.text
    pub = (await admin.get("/api/settings")).json()["theme"]
    assert pub["preset"] == "perso-charte" and pub["palettes"][0]["light"]["bg"] == "#fff8e1"

    double = dict(theme, palettes=theme["palettes"] * 2)
    assert (await admin.put("/api/admin/settings", json={"theme": double}, headers=h)).status_code == 422
    bad_key = dict(theme, palettes=[dict(theme["palettes"][0], key="glacier")])
    assert (await admin.put("/api/admin/settings", json={"theme": bad_key}, headers=h)).status_code == 422
