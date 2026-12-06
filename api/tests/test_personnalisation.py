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
