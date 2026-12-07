from httpx import ASGITransport, AsyncClient

from app.main import app

from .conftest import login

PNG = (
    "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJ"
    "AAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
)


async def test_reglages_publics_sans_connexion(ctx):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="https://test") as anon:
        st = (await anon.get("/api/settings")).json()
    assert st["branding"]["app_name"] == "Mind Mapper"
    assert st["statuses"]["termine"]["label"] == "Terminé"
    assert any(k["key"] == "societe" for k in st["kinds"])
    assert "tree" not in st["kinds"][0]


async def test_personnalisation_par_admin(ctx):
    chef, csrf_c = await login("chef")
    assert (await chef.get("/api/admin/settings")).status_code == 403
    r = await chef.put("/api/admin/settings", json={"branding": {"app_name": "X"}}, headers={"X-CSRF-Token": csrf_c})
    assert r.status_code == 403

    admin, csrf = await login("admin")
    h = {"X-CSRF-Token": csrf}
    full = (await admin.get("/api/admin/settings")).json()
    assert full["customized"] == [] and full["kinds"]["items"][0]["tree"]

    body = {
        "branding": {"app_name": "Pilote Infra", "accent": "#0055aa", "logo": PNG},
        "statuses": {**full["statuses"], "bloque": {"label": "En attente client", "color": "#aa5500"}},
        "kinds": {
            "items": [
                *full["kinds"]["items"],
                {
                    "key": "datacenter",
                    "label": "Déménagement de datacenter",
                    "tree": [
                        {"title": "Inventaire baies", "tasks": [{"title": "Photos des baies", "key_point": True}]}
                    ],
                },
            ]
        },
    }
    r = await admin.put("/api/admin/settings", json=body, headers=h)
    assert r.status_code == 200 and r.json()["customized"] == ["branding", "kinds", "statuses"]
    st = (await admin.get("/api/settings")).json()
    assert st["branding"]["app_name"] == "Pilote Infra" and st["statuses"]["bloque"]["label"] == "En attente client"

    # Le nouveau type sert à créer une intervention, avec sa carte de départ
    p = (
        await chef.post(
            "/api/projects",
            json={"code": "DC-1", "title": "Datacenter", "kind": "datacenter"},
            headers={"X-CSRF-Token": csrf_c},
        )
    ).json()
    titles = [n["title"] for n in (await chef.get(f"/api/projects/{p['id']}/nodes")).json()]
    assert sorted(titles) == ["Inventaire baies", "Photos des baies"]

    # Refus : couleur invalide, logo qui n'est pas une image, codes en double, liste vide
    bad = [
        {"branding": {"app_name": "A", "accent": "rouge"}},
        {"branding": {"app_name": "A", "accent": "#000000", "logo": "data:text/html;base64,PHNjcmlwdD4="}},
        {"kinds": {"items": [{"key": "aa", "label": "A"}, {"key": "aa", "label": "B"}]}},
        {"kinds": {"items": []}},
    ]
    for b in bad:
        assert (await admin.put("/api/admin/settings", json=b, headers=h)).status_code == 422, b

    r = await admin.delete("/api/admin/settings/branding", headers=h)
    assert r.status_code == 200 and r.json()["branding"]["app_name"] == "Mind Mapper"
    assert (await admin.delete("/api/admin/settings/autre", headers=h)).status_code == 404


async def test_type_supprime_ne_revient_pas_type_nouveau_apparait(ctx, monkeypatch):
    from app import kinds

    admin, csrf = await login("admin")
    h = {"X-CSRF-Token": csrf}
    items = [k for k in (await admin.get("/api/admin/settings")).json()["kinds"]["items"] if k["key"] != "wifi"]
    assert any(k["key"] == "segmentation" for k in items)
    assert (await admin.put("/api/admin/settings", json={"kinds": {"items": items}}, headers=h)).status_code == 200
    # Une version suivante de l'application apporte un nouveau type
    monkeypatch.setitem(kinds.LABELS, "cloud", "Migration vers le cloud")
    keys = [k["key"] for k in (await admin.get("/api/settings")).json()["kinds"]]
    assert "wifi" not in keys and "cloud" in keys


async def test_theme_reprend_la_couleur_et_se_personnalise(ctx):
    admin, csrf = await login("admin")
    h = {"X-CSRF-Token": csrf}
    # Une installation existante garde sa couleur principale en passant au thème
    await admin.put("/api/admin/settings", json={"branding": {"app_name": "MM", "accent": "#0055aa"}}, headers=h)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="https://test") as anon:
        theme = (await anon.get("/api/settings")).json()["theme"]
    assert theme["accent"] == "#0055aa" and theme["default_mode"] == "system" and theme["light"] is None

    palette = {"bg": "#f4f6fb", "surface": "#ffffff", "ink": "#111827", "muted": "#4b5563", "line": "#d1d5db"}
    body = {
        "theme": {
            "default_mode": "dark",
            "allow_user_mode": False,
            "preset": "ardoise",
            "accent": "#7c3aed",
            "light": palette,
            "radius": 4,
            "density": "compacte",
            "font": "atkinson",
            "heading_font": "inter",
            "motion": False,
        }
    }
    r = await admin.put("/api/admin/settings", json=body, headers=h)
    assert r.status_code == 200 and "theme" in r.json()["customized"]
    t = (await admin.get("/api/settings")).json()["theme"]
    assert t["light"] == palette and t["dark"] is None and t["font"] == "atkinson" and not t["motion"]

    bad = [
        {"theme": {"accent": "violet"}},
        {"theme": {"radius": 80}},
        {"theme": {"font": "comic-sans"}},
        {"theme": {"default_mode": "nuit"}},
        {"theme": {"light": {**palette, "ink": "noir"}}},
    ]
    for b in bad:
        assert (await admin.put("/api/admin/settings", json=b, headers=h)).status_code == 422, b

    r = await admin.delete("/api/admin/settings/theme", headers=h)
    assert r.json()["theme"]["preset"] == "glacier"


async def test_mode_personnel(ctx):
    tech, csrf = await login("tech")
    assert (await tech.get("/api/auth/me")).json()["user"]["theme_mode"] is None
    assert (await tech.put("/api/me/preferences", json={"theme_mode": "dark"})).status_code == 403
    r = await tech.put("/api/me/preferences", json={"theme_mode": "dark"}, headers={"X-CSRF-Token": csrf})
    assert r.status_code == 200 and r.json()["theme_mode"] == "dark"
    assert (await tech.get("/api/auth/me")).json()["user"]["theme_mode"] == "dark"
    r = await tech.put("/api/me/preferences", json={"theme_mode": "nuit"}, headers={"X-CSRF-Token": csrf})
    assert r.status_code == 422
    r = await tech.put("/api/me/preferences", json={"theme_mode": None}, headers={"X-CSRF-Token": csrf})
    assert r.json()["theme_mode"] is None
