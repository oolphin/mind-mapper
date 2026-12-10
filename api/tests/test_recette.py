"""Validation de recette : demande, décision, réserves, droits, corbeille, rapport."""

from .conftest import login


async def _people(client) -> dict[str, str]:
    return {p["display_name"]: p["id"] for p in (await client.get("/api/users")).json()}


async def _setup(pid):
    chef, csrf = await login("chef")
    h = {"X-CSRF-Token": csrf}
    phase = (
        await chef.post(
            f"/api/projects/{pid}/nodes", json={"parent_id": None, "kind": "phase", "title": "Bascule"}, headers=h
        )
    ).json()
    task = (
        await chef.post(
            f"/api/projects/{pid}/nodes",
            json={"parent_id": phase["id"], "kind": "tache", "title": "Migrer le DHCP"},
            headers=h,
        )
    ).json()
    return chef, h, phase, task


async def _finish(client, h, pid, node):
    r = await client.post(f"/api/projects/{pid}/nodes/{node['id']}/live", json={"action": "done"}, headers=h)
    assert r.status_code == 200, r.text


async def test_cycle_complet_avec_reserves(ctx):
    pid = ctx["project"]
    chef, h, phase, task = await _setup(pid)
    tech, csrf_t = await login("tech")
    ht = {"X-CSRF-Token": csrf_t}

    # Une tâche pas encore terminée ne se recette pas
    r = await tech.post(f"/api/projects/{pid}/acceptances", json={"node_id": task["id"]}, headers=ht)
    assert r.status_code == 409

    await _finish(tech, ht, pid, task)
    r = await tech.post(
        f"/api/projects/{pid}/acceptances", json={"node_id": task["id"], "note": "Baux vérifiés"}, headers=ht
    )
    assert r.status_code == 201, r.text
    acc = r.json()
    assert acc["state"] == "a_recetter" and acc["round"] == 1
    assert [p["name"] for p in acc["default_validators"]] == ["chef"]
    assert acc["can_decide"] is False and acc["can_cancel"] is True

    # Le chef de projet est prévenu
    inbox = (await chef.get("/api/me/notifications")).json()
    assert inbox["items"][0]["event"] == "acceptance"
    assert "Migrer le DHCP" in inbox["items"][0]["title"]

    # La pastille arrive avec la tâche, dans toutes les vues
    nodes = (await chef.get(f"/api/projects/{pid}/nodes")).json()
    brief = next(n for n in nodes if n["id"] == task["id"])["acceptance"]
    assert brief["state"] == "a_recetter" and brief["reserves_open"] == 0

    # Le technicien ne peut pas trancher
    r = await tech.post(
        f"/api/projects/{pid}/acceptances/{acc['id']}/decision", json={"decision": "valide"}, headers=ht
    )
    assert r.status_code == 403

    # Avec réserves sans réserve : refusé
    url = f"/api/projects/{pid}/acceptances/{acc['id']}"
    r = await chef.post(f"{url}/decision", json={"decision": "reserves"}, headers=h)
    assert r.status_code == 422
    r = await chef.post(
        f"{url}/decision",
        json={
            "decision": "reserves",
            "comment": "Fonctionnel, deux points à reprendre",
            "reserves": [{"label": "Étiqueter les ports"}, {"label": "Mettre à jour le DAT", "severity": "majeure"}],
        },
        headers=h,
    )
    assert r.status_code == 200, r.text
    acc = r.json()
    assert acc["state"] == "reserves" and acc["reserves_open"] == 2 and acc["decided_by"]["name"] == "chef"

    inbox = (await tech.get("/api/me/notifications")).json()
    assert inbox["items"][0]["title"].startswith("Recette validée avec réserves")

    # Lever les deux réserves : la recette passe à validé d'elle-même
    for res in acc["reserves"]:
        r = await chef.patch(f"{url}/reserves/{res['id']}", json={"lifted": True, "comment": "Fait"}, headers=h)
        assert r.status_code == 200, r.text
    acc = r.json()
    assert acc["state"] == "valide" and acc["reserves_open"] == 0
    assert [h_["action"] for h_ in acc["history"]] == [
        "request",
        "reserves",
        "reserve_lift",
        "reserve_lift",
        "reserves_lifted",
    ]

    # Une réserve levée ne se supprime pas
    r = await chef.delete(f"{url}/reserves/{acc['reserves'][0]['id']}", headers=h)
    assert r.status_code == 409

    # Journal d'audit
    journal = (await chef.get(f"/api/projects/{pid}/report")).json()["journal"]["entries"]
    assert any(e["action"] == "Recette demandée" for e in journal)

    # Le procès-verbal est dans le rapport
    rep = (await chef.get(f"/api/projects/{pid}/report")).json()
    pv = rep["acceptance"]
    assert pv["items"][0]["scope"] == "Migrer le DHCP" and pv["items"][0]["state"] == "valide"
    assert len(pv["items"][0]["reserves"]) == 2


async def test_refus_puis_nouveau_passage(ctx):
    pid = ctx["project"]
    chef, h, phase, task = await _setup(pid)
    tech, csrf_t = await login("tech")
    ht = {"X-CSRF-Token": csrf_t}
    # Recette de la phase : pas besoin qu'elle soit terminée
    acc = (await tech.post(f"/api/projects/{pid}/acceptances", json={"node_id": phase["id"]}, headers=ht)).json()
    url = f"/api/projects/{pid}/acceptances/{acc['id']}"
    r = await chef.post(f"{url}/decision", json={"decision": "refuse"}, headers=h)
    assert r.status_code == 422  # un refus dit pourquoi
    r = await chef.post(f"{url}/decision", json={"decision": "refuse", "comment": "Sauvegarde absente"}, headers=h)
    assert r.json()["state"] == "refuse" and r.json()["can_rerequest"] is True

    # Déjà tranchée
    r = await chef.post(f"{url}/decision", json={"decision": "valide"}, headers=h)
    assert r.status_code == 409

    # Nouvelle demande : passage 2, même recette
    r = await tech.post(f"/api/projects/{pid}/acceptances", json={"node_id": phase["id"]}, headers=ht)
    assert r.status_code == 201 and r.json()["id"] == acc["id"] and r.json()["round"] == 2

    # Retirer la demande revient au refus du passage 1
    assert (await tech.delete(url, headers=ht)).status_code == 204
    items = (await chef.get(f"/api/projects/{pid}/acceptances")).json()["items"]
    assert items[0]["state"] == "refuse" and items[0]["round"] == 1
    assert items[0]["decision_comment"] == "Sauvegarde absente"


async def test_valideurs_designes_et_intervention_entiere(ctx):
    pid = ctx["project"]
    chef, h, _, _ = await _setup(pid)
    ids = await _people(chef)
    tech, csrf_t = await login("tech")
    ht = {"X-CSRF-Token": csrf_t}

    # Quelqu'un sans rôle sur l'intervention ne peut pas être valideur
    r = await chef.post(f"/api/projects/{pid}/acceptances", json={"validators": [ids["externe"]]}, headers=h)
    assert r.status_code == 422

    # Recette de toute l'intervention, validée par le lecteur (le client, par exemple)
    r = await chef.post(f"/api/projects/{pid}/acceptances", json={"validators": [ids["lecteur"]]}, headers=h)
    assert r.status_code == 201, r.text
    acc = r.json()
    assert acc["node_id"] is None and acc["kind"] == "projet"
    assert [v["name"] for v in acc["validators"]] == ["lecteur"]

    # Une seule recette d'intervention à la fois
    r = await chef.post(f"/api/projects/{pid}/acceptances", json={}, headers=h)
    assert r.status_code == 409

    url = f"/api/projects/{pid}/acceptances/{acc['id']}"
    # Le chef n'est pas désigné : il ne tranche pas
    assert (await chef.post(f"{url}/decision", json={"decision": "valide"}, headers=h)).status_code == 403
    lecteur, csrf_l = await login("lecteur")
    hl = {"X-CSRF-Token": csrf_l}
    listing = (await lecteur.get(f"/api/projects/{pid}/acceptances")).json()
    assert listing["can_request"] is False and listing["items"][0]["can_decide"] is True
    r = await lecteur.post(f"{url}/decision", json={"decision": "valide", "comment": "Bon pour moi"}, headers=hl)
    assert r.status_code == 200 and r.json()["state"] == "valide"

    # Le technicien ne change pas les valideurs ; une recette tranchée non plus
    assert (await tech.put(f"{url}/validators", json={"validators": []}, headers=ht)).status_code == 403
    assert (await chef.put(f"{url}/validators", json={"validators": []}, headers=h)).status_code == 409

    # Rouvrir : passage 2, à recetter
    r = await lecteur.post(f"{url}/reopen", json={"comment": "Lenteurs remontées"}, headers=hl)
    assert r.json()["state"] == "a_recetter" and r.json()["round"] == 2

    # L'administrateur peut toujours trancher
    admin, csrf_a = await login("admin")
    r = await admin.post(f"{url}/decision", json={"decision": "valide"}, headers={"X-CSRF-Token": csrf_a})
    assert r.status_code == 200


async def test_demandeur_ne_se_valide_pas_lui_meme(ctx):
    pid = ctx["project"]
    chef, h, phase, _ = await _setup(pid)
    acc = (await chef.post(f"/api/projects/{pid}/acceptances", json={"node_id": phase["id"]}, headers=h)).json()
    assert acc["default_validators"] == [] and acc["can_decide"] is False
    r = await chef.post(f"/api/projects/{pid}/acceptances/{acc['id']}/decision", json={"decision": "valide"}, headers=h)
    assert r.status_code == 403
    # Même en se désignant lui-même, il ne peut pas : le principe des quatre yeux tient toujours
    ids = await _people(chef)
    r = await chef.put(
        f"/api/projects/{pid}/acceptances/{acc['id']}/validators", json={"validators": [ids["chef"]]}, headers=h
    )
    assert r.status_code == 422
    # Un technicien non plus, à la demande comme après
    tech, csrf_t = await login("tech")
    ht = {"X-CSRF-Token": csrf_t}
    r = await tech.post(f"/api/projects/{pid}/acceptances", json={"validators": [ids["tech"]]}, headers=ht)
    assert r.status_code == 422
    r = await tech.post(f"/api/projects/{pid}/acceptances", json={"validators": [ids["chef"]]}, headers=ht)
    assert r.status_code == 201, r.text
    assert r.json()["can_decide"] is False
    r = await tech.post(
        f"/api/projects/{pid}/acceptances/{r.json()['id']}/decision", json={"decision": "valide"}, headers=ht
    )
    assert r.status_code == 403


async def test_lecteur_ne_demande_pas_et_corbeille(ctx):
    pid = ctx["project"]
    chef, h, phase, task = await _setup(pid)
    lecteur, csrf_l = await login("lecteur")
    r = await lecteur.post(
        f"/api/projects/{pid}/acceptances", json={"node_id": phase["id"]}, headers={"X-CSRF-Token": csrf_l}
    )
    assert r.status_code == 403

    await _finish(chef, h, pid, task)
    acc = (await chef.post(f"/api/projects/{pid}/acceptances", json={"node_id": task["id"]}, headers=h)).json()
    tech, csrf_t = await login("tech")
    # la tâche part à la corbeille avec sa recette, et revient avec
    r = await chef.delete(f"/api/projects/{pid}/nodes/{task['id']}", headers=h)
    assert r.status_code == 200, r.text
    assert (await chef.get(f"/api/projects/{pid}/acceptances")).json()["items"] == []
    trash = (await chef.get(f"/api/projects/{pid}/trash")).json()
    entry = trash[0] if isinstance(trash, list) else trash["items"][0]
    r = await chef.post(f"/api/projects/{pid}/trash/{entry['id']}/restore", headers=h)
    assert r.status_code == 200, r.text
    items = (await chef.get(f"/api/projects/{pid}/acceptances")).json()["items"]
    assert items[0]["id"] == acc["id"] and items[0]["state"] == "a_recetter"
    del tech, csrf_t


async def test_pv_dans_les_exports_et_le_pdf(ctx):
    import io
    import warnings

    from openpyxl import load_workbook
    from pptx import Presentation
    from pypdf import PdfReader

    pid = ctx["project"]
    chef, h, phase, task = await _setup(pid)
    await _finish(chef, h, pid, task)
    tech, csrf_t = await login("tech")
    ht = {"X-CSRF-Token": csrf_t}
    acc = (await tech.post(f"/api/projects/{pid}/acceptances", json={"node_id": task["id"]}, headers=ht)).json()
    r = await chef.post(
        f"/api/projects/{pid}/acceptances/{acc['id']}/decision",
        json={"decision": "reserves", "reserves": [{"label": "Étiqueter les ports du cœur"}]},
        headers=h,
    )
    assert r.status_code == 200, r.text

    # Classeur : feuille Recette et colonne Recette dans Tâches
    r = await chef.get(f"/api/projects/{pid}/exports/xlsx")
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        wb = load_workbook(io.BytesIO(r.content))
    assert "Recette" in wb.sheetnames
    cells = [c.value for row in wb["Recette"].iter_rows() for c in row if c.value]
    assert "Migrer le DHCP" in cells and "Étiqueter les ports du cœur" in cells
    heads = [c.value for c in wb["Tâches"][1]]
    col = heads.index("Recette") + 1
    values = [wb["Tâches"].cell(row=i, column=col).value for i in range(2, wb["Tâches"].max_row + 1)]
    assert "Validé avec réserves (1 réserve(s) à lever)" in values

    # CSV : la colonne suit
    text = (await chef.get(f"/api/projects/{pid}/exports/csv")).content.decode("utf-8-sig")
    assert "Recette" in text.splitlines()[0] and "Validé avec réserves" in text

    # Dossier PDF et présentation
    r = await chef.post(f"/api/projects/{pid}/exports/pdf", json={}, headers=h)
    text = "\n".join(p.extract_text() for p in PdfReader(io.BytesIO(r.content)).pages)
    assert "Recette" in text and "Étiqueter les ports du cœur" in text
    r = await chef.post(f"/api/projects/{pid}/exports/pptx", json={"lang": "en"}, headers=h)
    deck = Presentation(io.BytesIO(r.content))
    texts = {sh.text_frame.text for s in deck.slides for sh in s.shapes if sh.has_text_frame}
    assert "Acceptance" in texts

    # Procès-verbal seul, à faire signer
    r = await chef.get(f"/api/projects/{pid}/acceptance.pdf?tz=Europe/Paris")
    assert r.status_code == 200, r.text
    assert 'filename="pv-recette-LYO-REIP-' in r.headers["content-disposition"]
    text = "\n".join(p.extract_text() for p in PdfReader(io.BytesIO(r.content)).pages)
    assert "Procès-verbal de recette" in text and "Étiqueter les ports du cœur" in text
    assert "Check-lists" not in text
    # Rapport complet : le procès-verbal y figure aussi
    r = await chef.get(f"/api/projects/{pid}/report.pdf")
    text = "\n".join(p.extract_text() for p in PdfReader(io.BytesIO(r.content)).pages)
    assert "Procès-verbal de recette" in text
