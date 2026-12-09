"""Portail client : accès invité, lecture seule, documents publiés, signature de la recette."""

from contextlib import aclosing

from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.db import get_db
from app.main import app
from app.models import Acceptance, AcceptanceState, NodeKind, NodeStatus, PlanNode

from .conftest import login


def guest() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app, client=("203.0.113.5", 4000)), base_url="http://test")


async def db_session():
    gen = app.dependency_overrides[get_db]()
    return gen, await gen.__anext__()


async def _plan(pid):
    gen, db = await db_session()
    phase = PlanNode(project_id=pid, kind=NodeKind.phase, title="Préparation", status=NodeStatus.termine)
    db.add(phase)
    await db.flush()
    jalon = PlanNode(project_id=pid, kind=NodeKind.jalon, title="Bascule", parent_id=phase.id)
    secret = PlanNode(project_id=pid, kind=NodeKind.tache, title="Mot de passe root du pare-feu", description="interne")
    db.add_all([jalon, secret])
    await db.flush()
    acc = Acceptance(project_id=pid, node_id=None, state=AcceptanceState.a_recetter, requested_at=None)
    db.add(acc)
    await db.commit()
    ids = {"phase": phase.id, "acc": acc.id}
    await gen.aclose()
    return ids


async def _create(ctx, **body):
    chef, csrf = await login("chef")
    async with aclosing(chef):
        r = await chef.post(
            f"/api/projects/{ctx['project']}/portal/accesses",
            json={"name": "Mme Client", "company": "ACME", **body},
            headers={"X-CSRF-Token": csrf},
        )
        assert r.status_code == 201, r.text
        return r.json()


def _token(link: str) -> str:
    return link.split("#", 1)[1]


async def test_acces_invite_en_lecture_seule(ctx):
    ids = await _plan(ctx["project"])
    created = await _create(ctx)
    assert created["link"].startswith("http://test/portail#")
    async with guest() as g:
        # Sans session : rien
        assert (await g.get("/api/portal/overview")).status_code == 401
        assert (await g.post("/api/portal/session", json={"token": "x" * 43})).status_code == 401
        r = await g.post("/api/portal/session", json={"token": _token(created["link"])})
        assert r.status_code == 200, r.text
        assert r.json()["project_code"] == "LYO-REIP"
        ov = (await g.get("/api/portal/overview")).json()
        assert [p["title"] for p in ov["phases"]] == ["Préparation"]
        assert [m["title"] for m in ov["milestones"]] == ["Bascule"]
        assert ov["acceptances"][0]["kind"] == "projet" and ov["acceptances"][0]["can_sign"] is False
        text = str(ov)
        assert "Mot de passe root" not in text and "chef@exemple.fr" not in text
        # Les routes de l'équipe restent fermées au client
        assert (await g.get(f"/api/projects/{ctx['project']}/nodes")).status_code == 401
        # Pas de signature sans le droit
        r = await g.post(
            f"/api/portal/acceptances/{ids['acc']}/decision",
            json={"decision": "valide", "signed_name": "Mme Client", "confirm": True},
            headers={"X-Portal": "1"},
        )
        assert r.status_code == 403


async def test_mot_de_passe_blocage_et_revocation(ctx):
    created = await _create(ctx, password="Portail-Client-2026")  # noqa: S106
    token = _token(created["link"])
    async with guest() as g:
        r = await g.post("/api/portal/session", json={"token": token})
        assert r.status_code == 401 and r.json()["detail"]["code"] == "password_required"
        for _ in range(5):
            r = await g.post("/api/portal/session", json={"token": token, "password": "mauvais-mot-de-passe"})
        r = await g.post("/api/portal/session", json={"token": token, "password": "Portail-Client-2026"})
        assert r.status_code == 429
    chef, csrf = await login("chef")
    async with aclosing(chef):
        url = f"/api/projects/{ctx['project']}/portal/accesses/{created['id']}"
        # Nouveau lien : débloque, l'ancien lien ne marche plus
        r = await chef.post(f"{url}/link", headers={"X-CSRF-Token": csrf})
        new_token = _token(r.json()["link"])
        async with guest() as g:
            assert (
                await g.post("/api/portal/session", json={"token": token, "password": "Portail-Client-2026"})
            ).status_code == 401
            r = await g.post("/api/portal/session", json={"token": new_token, "password": "Portail-Client-2026"})
            assert r.status_code == 200
            assert (await g.get("/api/portal/overview")).status_code == 200
            # Révoqué : la session ouverte tombe aussitôt
            await chef.post(f"{url}/revoke", headers={"X-CSRF-Token": csrf})
            assert (await g.get("/api/portal/overview")).status_code == 401
        # Un technicien ne gère pas le portail
    tech, csrf = await login("tech")
    async with aclosing(tech):
        assert (await tech.get(f"/api/projects/{ctx['project']}/portal")).status_code == 403


async def test_documents_publies(ctx):
    created = await _create(ctx)
    chef, csrf = await login("chef")
    base = f"/api/projects/{ctx['project']}/portal/documents"
    async with aclosing(chef):
        r = await chef.post(f"{base}?filename=DAT%20Lyon.pdf", content=b"%PDF-1.7 test", headers={"X-CSRF-Token": csrf})
        assert r.status_code == 201, r.text
        doc = r.json()
        assert doc["title"] == "DAT Lyon"
        fake = await chef.post(f"{base}?filename=x.pdf", content=b"MZ\x90\x00", headers={"X-CSRF-Token": csrf})
        assert fake.status_code == 422
        exe = await chef.post(f"{base}?filename=x.exe", content=b"MZ", headers={"X-CSRF-Token": csrf})
        assert exe.status_code == 422
        hidden = await chef.post(f"{base}?filename=interne.txt", content=b"brouillon", headers={"X-CSRF-Token": csrf})
        await chef.patch(f"{base}/{hidden.json()['id']}", json={"published": False}, headers={"X-CSRF-Token": csrf})
    async with guest() as g:
        await g.post("/api/portal/session", json={"token": _token(created["link"])})
        ov = (await g.get("/api/portal/overview")).json()
        assert [d["title"] for d in ov["documents"]] == ["DAT Lyon"]
        r = await g.get(f"/api/portal/documents/{doc['id']}")
        assert r.status_code == 200 and r.content == b"%PDF-1.7 test"
        assert r.headers["content-disposition"].startswith("attachment")
        assert (await g.get(f"/api/portal/documents/{hidden.json()['id']}")).status_code == 404


async def test_signature_de_la_recette(ctx):
    ids = await _plan(ctx["project"])
    created = await _create(ctx, can_sign=True)
    async with guest() as g:
        await g.post("/api/portal/session", json={"token": _token(created["link"])})
        url = f"/api/portal/acceptances/{ids['acc']}/decision"
        body = {"decision": "reserves", "signed_name": "Claire Martin, DSI ACME", "confirm": True}
        # Sans l'en-tête du portail (formulaire d'un autre site) : refusé
        assert (await g.post(url, json=body)).status_code == 403
        r = await g.post(url, json={**body, "confirm": False}, headers={"X-Portal": "1"})
        assert r.status_code == 422
        r = await g.post(url, json=body, headers={"X-Portal": "1"})
        assert r.status_code == 422  # au moins une réserve
        body["reserves"] = [{"label": "Étiquetage des baies", "severity": "mineure"}]
        r = await g.post(url, json=body, headers={"X-Portal": "1"})
        assert r.status_code == 200, r.text
        assert r.json()["state"] == "reserves" and r.json()["decided_by"] == "Claire Martin, DSI ACME"
        again = await g.post(url, json=body, headers={"X-Portal": "1"})
        assert again.status_code == 409
    # L'équipe voit qui a signé
    chef, _ = await login("chef")
    async with aclosing(chef):
        items = (await chef.get(f"/api/projects/{ctx['project']}/acceptances")).json()["items"]
    item = next(i for i in items if i["id"] == str(ids["acc"]))
    assert item["signed_by_client"] == "Claire Martin, DSI ACME"
    assert item["history"][-1]["by"] == "Claire Martin, DSI ACME (client)"
    gen, db = await db_session()
    acc = (await db.execute(select(Acceptance).where(Acceptance.id == ids["acc"]))).scalar_one()
    assert acc.decided_by is None and str(acc.decided_by_portal) == created["id"]
    await gen.aclose()
