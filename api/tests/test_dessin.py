"""Dessin sur la carte : annotations, application d'un dessin reconnu, écriture apprise,
moteur renforcé facultatif."""

import base64
import json

import httpx

from app import ink_engine

from .conftest import login

PNG = "data:image/png;base64," + base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"0" * 40).decode()


async def test_annotations_et_droits(ctx):
    pid = ctx["project"]
    url = f"/api/projects/{pid}/annotations"
    chef, csrf = await login("chef")
    h = {"X-CSRF-Token": csrf}
    ink = {
        "kind": "ink",
        "x": 10,
        "y": 20,
        "w": 100,
        "h": 50,
        "strokes": [{"p": [0, 0, 10.04, 5, 20, 8], "c": "#ff0000"}],
    }
    r = await chef.post(url, json=ink, headers=h)
    assert r.status_code == 201, r.text
    a = r.json()
    assert a["data"]["strokes"][0]["p"][2] == 10.0
    note = (
        await chef.post(url, json={"kind": "note", "x": 0, "y": 0, "w": 80, "h": 40, "text": " Idée "}, headers=h)
    ).json()
    assert note["data"] == {"text": "Idée", "shape": "bubble"}
    # Mauvais dessins refusés
    for bad in (
        {"kind": "ink", "x": 0, "y": 0, "w": 1, "h": 1, "strokes": []},
        {"kind": "ink", "x": 0, "y": 0, "w": 1, "h": 1, "strokes": [{"p": [1, 2, 3]}]},
        {"kind": "note", "x": 0, "y": 0, "w": 1, "h": 1, "text": "  "},
    ):
        assert (await chef.post(url, json=bad, headers=h)).status_code == 422, bad
    # Déplacement, version
    r = await chef.patch(
        f"{url}/{note['id']}", json={"version": note["version"], "x": 50, "text": "Penser au DNS"}, headers=h
    )
    assert r.status_code == 200 and r.json()["x"] == 50 and r.json()["data"]["text"] == "Penser au DNS"
    assert (
        await chef.patch(f"{url}/{note['id']}", json={"version": note["version"], "x": 1}, headers=h)
    ).status_code == 409
    # Le technicien voit mais ne dessine pas ; un non-membre ne voit rien
    tech, csrf_t = await login("tech")
    assert len((await tech.get(url)).json()) == 2
    assert (await tech.post(url, json=ink, headers={"X-CSRF-Token": csrf_t})).status_code == 403
    externe, _ = await login("externe")
    assert (await externe.get(url)).status_code == 404
    # Suppression puis remise à l'identique (annuler)
    assert (await chef.delete(f"{url}/{a['id']}", headers=h)).status_code == 204
    again = (await chef.post(url, json={**ink, "id": a["id"]}, headers=h)).json()
    assert again["id"] == a["id"]
    assert (await chef.post(url, json={**ink, "id": a["id"]}, headers=h)).status_code == 409


async def test_appliquer_un_dessin(ctx):
    pid = ctx["project"]
    chef, csrf = await login("chef")
    h = {"X-CSRF-Token": csrf}
    tile = (
        await chef.post(
            f"/api/projects/{pid}/nodes", json={"parent_id": None, "kind": "phase", "title": "Existante"}, headers=h
        )
    ).json()
    body = {
        "nodes": [
            {"ref": "f2", "parent": "f1", "kind": "tache", "title": "Serveurs", "x": 0, "y": 100},
            {"ref": "f1", "parent": None, "kind": "phase", "title": "  Migration   ", "x": 300, "y": 0},
            {
                "ref": "t1",
                "parent": tile["id"],
                "kind": "tache",
                "title": "Adresses",
                "columns": ["Nom", "IP"],
                "checklist": [{"label": "DNS", "cells": ["DNS", "10.0.0.2"]}, {"label": "dns", "cells": ["x", "y"]}],
            },
            {
                "ref": "x1",
                "parent": "f1",
                "kind": "jalon",
                "title": "Go",
                "is_key_point": True,
                "checklist": [{"label": "sauvegarde"}, {"label": "inventaire"}],
            },
        ],
        "dependencies": [{"before": "f2", "after": "x1"}, {"before": tile["id"], "after": "f1"}],
        "annotations": [{"kind": "note", "x": 0, "y": 0, "w": 50, "h": 30, "text": "Penser au client"}],
    }
    r = await chef.post(f"/api/projects/{pid}/sketch/apply", json=body, headers=h)
    assert r.status_code == 201, r.text
    out = r.json()
    nodes = {n["id"]: n for n in (await chef.get(f"/api/projects/{pid}/nodes")).json()}
    mig = nodes[out["nodes"]["f1"]]
    assert mig["title"] == "Migration" and mig["x"] == 300
    assert nodes[out["nodes"]["f2"]]["parent_id"] == mig["id"]
    table = nodes[out["nodes"]["t1"]]
    assert table["parent_id"] == tile["id"] and table["checklist_columns"] == ["Nom", "IP"]
    assert [(c["label"], c["cells"]) for c in table["checklist"]] == [("DNS", ["DNS", "10.0.0.2"])]
    go = nodes[out["nodes"]["x1"]]
    assert go["kind"] == "jalon" and go["is_key_point"] and len(go["checklist"]) == 2
    deps = {(d["node_id"], d["depends_on_id"]) for d in (await chef.get(f"/api/projects/{pid}/dependencies")).json()}
    assert (go["id"], out["nodes"]["f2"]) in deps and (mig["id"], tile["id"]) in deps
    assert len(out["annotations"]) == 1

    # Tout ou rien : une boucle de dépendances annule tout
    count = len(nodes)
    bad = {
        "nodes": [{"ref": "a", "kind": "tache", "title": "A"}],
        "dependencies": [{"before": "a", "after": out["nodes"]["f2"]}, {"before": out["nodes"]["x1"], "after": "a"}],
    }
    r = await chef.post(f"/api/projects/{pid}/sketch/apply", json=bad, headers=h)
    assert r.status_code == 422
    assert len((await chef.get(f"/api/projects/{pid}/nodes")).json()) == count
    # Boucle de rattachements, repère inconnu, rien à faire
    for bad in (
        {
            "nodes": [
                {"ref": "a", "parent": "b", "kind": "tache", "title": "A"},
                {"ref": "b", "parent": "a", "kind": "tache", "title": "B"},
            ]
        },
        {"nodes": [{"ref": "a", "parent": "inconnu", "kind": "tache", "title": "A"}]},
        {},
    ):
        assert (await chef.post(f"/api/projects/{pid}/sketch/apply", json=bad, headers=h)).status_code == 422, bad
    # En anglais
    r = await chef.post(f"/api/projects/{pid}/sketch/apply", json={}, headers={**h, "Accept-Language": "en"})
    assert r.json()["detail"] == "Nothing to apply"
    # Le technicien n'applique pas
    tech, csrf_t = await login("tech")
    r = await tech.post(f"/api/projects/{pid}/sketch/apply", json=body, headers={"X-CSRF-Token": csrf_t})
    assert r.status_code == 403


async def test_ecriture_apprise(ctx):
    chef, csrf = await login("chef")
    h = {"X-CSRF-Token": csrf}
    assert (await chef.get("/api/me/ink-samples")).json() == {"samples": []}
    s = {"samples": [{"ch": "a", "strokes": [[0.1, 0.5, 0.3, 0.9, 0.12345, 0.5]]}]}
    r = await chef.put("/api/me/ink-samples", json=s, headers=h)
    assert r.status_code == 200
    assert (await chef.get("/api/me/ink-samples")).json()["samples"][0]["strokes"][0][4] == 0.123
    assert (
        await chef.put("/api/me/ink-samples", json={"samples": [{"ch": "a", "strokes": [[1]]}]}, headers=h)
    ).status_code == 422
    tech, _ = await login("tech")
    assert (await tech.get("/api/me/ink-samples")).json() == {"samples": []}


async def test_moteur_renforce_reglage(ctx):
    pid = ctx["project"]
    admin, csrf = await login("admin")
    h = {"X-CSRF-Token": csrf}
    cfg = (await admin.get("/api/admin/ink-engine")).json()
    assert cfg["enabled"] is False and cfg["has_key"] is False
    chef, csrf_c = await login("chef")
    assert (await chef.get("/api/me/ink-engine")).json()["enabled"] is False
    assert (await chef.get("/api/admin/ink-engine")).status_code == 403
    # Désactivé : la lecture est refusée proprement
    r = await chef.post(f"/api/projects/{pid}/sketch/read", json={"image": PNG}, headers={"X-CSRF-Token": csrf_c})
    assert r.status_code == 409
    # Activer sans adresse : refusé ; adresse invalide : refusée
    assert (await admin.put("/api/admin/ink-engine", json={"enabled": True}, headers=h)).status_code == 422
    assert (await admin.put("/api/admin/ink-engine", json={"url": "file:///etc/passwd"}, headers=h)).status_code == 422
    r = await admin.put(
        "/api/admin/ink-engine",
        json={
            "enabled": True,
            "kind": "ollama",
            "url": "http://10.0.0.5:11434",
            "model": "llama3.2-vision",
            "api_key": "k",
        },
        headers=h,
    )
    assert r.status_code == 200 and r.json()["has_key"] is True
    assert (await chef.get("/api/me/ink-engine")).json()["enabled"] is True
    # Essai vers un serveur absent : message lisible, pas d'erreur 500
    r = await admin.post(
        "/api/admin/ink-engine/test", json={"kind": "ollama", "url": "http://127.0.0.1:9", "model": "m"}, headers=h
    )
    assert r.status_code == 200 and r.json()["ok"] is False


async def test_moteur_renforce_formats():
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.url.path, json.loads(request.content or b"{}"), request.headers.get("authorization")))
        if request.url.path == "/api/generate":
            return httpx.Response(200, json={"response": '```\n"Migration serveur"\nVLAN 20\n```'})
        if request.url.path == "/v1/chat/completions":
            return httpx.Response(200, json={"choices": [{"message": {"content": "Bascule"}}]})
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": "llama3.2-vision:latest"}]})
        return httpx.Response(404)

    t = httpx.MockTransport(handler)
    png = ink_engine.decode_png(PNG)
    s = ink_engine.EngineSettings(enabled=True, kind="ollama", url="http://h:11434/", model="llama3.2-vision")
    assert await ink_engine.read(s, png, transport=t) == ["Migration serveur", "VLAN 20"]
    assert seen[-1][1]["images"] and seen[-1][1]["stream"] is False
    assert await ink_engine.check(s, transport=t) == "Serveur joignable, modèle disponible"
    o = ink_engine.EngineSettings(enabled=True, kind="openai", url="http://h:8000/v1", model="qwen")
    assert await ink_engine.read(o, png, transport=t) == ["Bascule"]
    assert seen[-1][0] == "/v1/chat/completions"
    try:
        ink_engine.decode_png("data:image/jpeg;base64,AAAA")
        raise AssertionError("JPEG accepté")
    except ink_engine.EngineError:
        pass


async def test_service_personnel(ctx):
    pid = ctx["project"]
    chef, csrf = await login("chef")
    h = {"X-CSRF-Token": csrf}
    cur = (await chef.get("/api/me/ink-engine/personal")).json()
    assert cur["enabled"] is False and cur["allowed"] is True and cur["url_allowed"] is False
    # Service en ligne à adresse fixe : l'adresse saisie est ignorée, la clé est chiffrée
    r = await chef.put(
        "/api/me/ink-engine/personal",
        json={
            "enabled": True,
            "kind": "anthropic",
            "url": "http://10.0.0.1",
            "model": "claude-sonnet-5-5",
            "api_key": "sk-x",
        },
        headers=h,
    )
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["has_key"] is True and out["url"] == "" and "sk-x" not in r.text
    state = (await chef.get("/api/me/ink-engine")).json()
    assert state["personal"] is True and state["enabled"] is False
    # La clé n'est pas relue, et elle est bien chiffrée en base
    assert "sk-x" not in (await chef.get("/api/me/ink-engine/personal")).text
    # Adresse libre : refusée tant que l'administrateur ne l'ouvre pas (le serveur appellerait le réseau interne)
    r = await chef.put(
        "/api/me/ink-engine/personal",
        json={"enabled": True, "kind": "ollama", "url": "http://127.0.0.1:11434", "model": "m"},
        headers=h,
    )
    assert r.status_code == 403
    r = await chef.post(
        "/api/me/ink-engine/personal/test",
        json={"kind": "ollama", "url": "http://127.0.0.1:9", "model": "m"},
        headers=h,
    )
    assert r.status_code == 403
    # Nom de modèle qui remonterait dans l'adresse : refusé
    r = await chef.put("/api/me/ink-engine/personal", json={"kind": "gemini", "model": "../../x"}, headers=h)
    assert r.status_code == 422
    # L'administrateur ferme les services personnels : plus proposés, lecture refusée
    admin, csrf_a = await login("admin")
    r = await admin.put("/api/admin/ink-engine", json={"allow_personal": False}, headers={"X-CSRF-Token": csrf_a})
    assert r.status_code == 200 and r.json()["allow_personal"] is False
    assert (await chef.get("/api/me/ink-engine")).json()["personal"] is False
    r = await chef.post(
        f"/api/projects/{pid}/sketch/read", json={"image": PNG, "engine": "personal", "mode": "drawing"}, headers=h
    )
    assert r.status_code == 409
    # Il les rouvre avec les adresses libres : un Ollama personnel devient possible
    await admin.put(
        "/api/admin/ink-engine",
        json={"allow_personal": True, "allow_personal_url": True},
        headers={"X-CSRF-Token": csrf_a},
    )
    r = await chef.put(
        "/api/me/ink-engine/personal",
        json={"enabled": True, "kind": "ollama", "url": "http://127.0.0.1:11434", "model": "m"},
        headers=h,
    )
    assert r.status_code == 200 and r.json()["has_key"] is False
    # Oublier le service
    assert (await chef.delete("/api/me/ink-engine/personal", headers=h)).status_code == 204
    assert (await chef.get("/api/me/ink-engine/personal")).json()["enabled"] is False


async def test_services_en_ligne_formats():
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content or b"{}")
        seen.append((request.url.host, request.url.path, body, dict(request.headers)))
        if request.url.path == "/v1/messages":
            return httpx.Response(200, json={"content": [{"type": "text", "text": "Plan de retour"}]})
        if request.url.path.endswith(":generateContent"):
            dessin = {
                "elements": [
                    {"id": "a", "type": "phase", "title": "Messagerie", "box": [10, 10, 100, 40]},
                    {"id": "b", "type": "dessin", "title": "", "box": [200, 50, 5000, 80]},
                    {"id": "c", "type": "inconnu", "box": [0, 0, 1, 1]},
                ],
                "links": [{"from": "a", "to": "b", "type": "dep"}, {"from": "a", "to": "z", "type": "dep"}],
            }
            return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": json.dumps(dessin)}]}}]})
        if request.url.path == "/v1/models":
            return httpx.Response(200, json={"data": [{"id": "claude-sonnet-5-5"}]})
        if request.url.path == "/v1/chat/completions":
            return httpx.Response(401, json={})
        return httpx.Response(404)

    t = httpx.MockTransport(handler)
    png = ink_engine.decode_png(PNG)
    a = ink_engine.EngineSettings(enabled=True, kind="anthropic", model="claude-sonnet-5-5")
    assert await ink_engine.read(a, png, transport=t) == ["Plan de retour"]
    host, path, body, headers = seen[-1]
    assert host == "api.anthropic.com" and body["messages"][0]["content"][0]["type"] == "image"
    assert "anthropic-version" in headers
    assert await ink_engine.check(a, transport=t) == "Serveur joignable, modèle disponible"
    g = ink_engine.EngineSettings(enabled=True, kind="gemini", model="gemini-2.5-flash")
    d = await ink_engine.read_drawing(g, png, transport=t)
    assert seen[-1][0] == "generativelanguage.googleapis.com"
    assert seen[-1][2]["generationConfig"]["responseMimeType"] == "application/json"
    # Élément de type inconnu écarté, boîte ramenée dans l'image, lien vers un absent écarté
    assert [e.id for e in d.elements] == ["a", "b"]
    assert [(x.from_, x.to) for x in d.links] == [("a", "b")]
    m = ink_engine.EngineSettings(enabled=True, kind="mistral", model="pixtral-large-latest")
    try:
        await ink_engine.read(m, png, transport=t)
        raise AssertionError("clé refusée non signalée")
    except ink_engine.EngineError as e:
        assert "Clé d'API refusée" in str(e)
    assert seen[-1][0] == "api.mistral.ai"


def test_dessin_reponse_bruitee():
    element = '{"id": "x", "type": "tache", "title": " Bascule ", "box": [-5, 2, 30, 10]}'
    texte = 'Voici :\n```json\n{"elements": [' + element + "]}\n```"
    d = ink_engine.parse_drawing(texte, 100, 100)
    assert d.elements[0].title == "Bascule" and d.elements[0].box[0] == 0
    try:
        ink_engine.parse_drawing("pas de JSON", 10, 10)
        raise AssertionError("réponse sans JSON acceptée")
    except ink_engine.EngineError:
        pass
