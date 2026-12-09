"""Commentaires des tâches : fil, mentions @, notifications, pièces jointes contrôlées, droits."""

import io
import zipfile

import pytest

from app import attachments

from .conftest import login

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


def _ooxml(main: str, extra: dict[str, bytes] | None = None, macro: bool = False) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        ctype = "application/vnd.ms-word.document.macroEnabled.main+xml" if macro else "application/xml"
        z.writestr("[Content_Types].xml", f'<Types><Override ContentType="{ctype}"/></Types>')
        z.writestr(main, "<x/>")
        for k, v in (extra or {}).items():
            z.writestr(k, v)
    return buf.getvalue()


def _odf(mime: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("mimetype", mime)
        z.writestr("content.xml", "<x/>")
    return buf.getvalue()


def test_controle_des_fichiers():
    assert attachments.inspect(PNG, "capture.png").mime == "image/png"
    assert attachments.inspect(PNG, "capture.png").inline is True
    assert attachments.inspect(b"%PDF-1.7\n...", "plan.pdf").mime == "application/pdf"
    assert attachments.inspect(b"hostname SW-CORE-01\ninterface Gi1/0/1\n", "sw-core.cfg").mime == "text/plain"
    assert attachments.inspect("Résumé ; été".encode("cp1252"), "notes.txt").mime == "text/plain"
    doc = attachments.inspect(_ooxml("word/document.xml"), "procédure.docx")
    assert doc.mime.endswith("wordprocessingml.document") and doc.filename == "procédure.docx"
    assert attachments.inspect(_odf("application/vnd.oasis.opendocument.text"), "cr.odt").mime.endswith("text")

    refused = [
        (b"MZ\x90\x00", "outil.exe"),
        (b"#!/bin/sh\nrm -rf /\n", "script.sh"),
        (b"<svg onload=alert(1)>", "logo.svg"),
        (b"<html><script>", "page.html"),
        (b"MZ\x90\x00", "photo.png"),  # extension mensongère
        (b"bin\x00aire", "journal.log"),  # pas du texte
        (_ooxml("word/document.xml", {"word/vbaProject.bin": b"x"}), "macro.docx"),
        (_ooxml("word/document.xml", macro=True), "macro2.docx"),
        (_ooxml("xl/workbook.xml"), "faux.docx"),  # contenu Excel nommé .docx
        (_odf("application/vnd.oasis.opendocument.spreadsheet"), "faux.odt"),
        (b"PK\x03\x04pas une archive", "casse.xlsx"),
        (b"", "vide.txt"),
        (b"%PDF-" + b"0" * attachments.MAX_BYTES, "gros.pdf"),
    ]
    for data, name in refused:
        with pytest.raises(attachments.Refused):
            attachments.inspect(data, name)
    assert attachments.clean_name('../../etc/pa"sswd\x00.txt') == "passwd.txt"


async def _task(pid, chef, h):
    node = (
        await chef.post(
            f"/api/projects/{pid}/nodes",
            json={"parent_id": None, "kind": "tache", "title": "Couper le cœur"},
            headers=h,
        )
    ).json()
    return node


async def _people(client) -> dict[str, str]:
    return {p["display_name"]: p["id"] for p in (await client.get("/api/users")).json()}


async def test_fil_mentions_et_notifications(ctx):
    pid = ctx["project"]
    chef, csrf = await login("chef")
    h = {"X-CSRF-Token": csrf}
    ids = await _people(chef)
    node = await _task(pid, chef, h)
    # Le technicien est affecté : il est prévenu des nouveaux commentaires
    assert (
        await chef.put(f"/api/projects/{pid}/nodes/{node['id']}/assignees/{ids['tech']}", headers=h)
    ).status_code == 200
    tech, csrf_t = await login("tech")
    await tech.post("/api/me/notifications/read", json={}, headers={"X-CSRF-Token": csrf_t})

    thread = (await chef.get(f"/api/projects/{pid}/nodes/{node['id']}/comments")).json()
    assert thread["items"] == [] and thread["can_comment"] is True
    assert {p["name"] for p in thread["people"]} == {"chef", "tech", "lecteur"}
    assert ".png" in thread["accept"] and ".exe" not in thread["accept"]

    # Mention du lecteur : il est cité ; le technicien affecté reçoit « nouveau commentaire »
    r = await chef.post(
        f"/api/projects/{pid}/nodes/{node['id']}/comments",
        json={"body": "@lecteur peux-tu valider le créneau ?", "mentions": [ids["lecteur"]]},
        headers=h,
    )
    assert r.status_code == 201, r.text
    c = r.json()
    assert c["author"]["name"] == "chef" and c["mentions"] == [{"id": ids["lecteur"], "name": "lecteur"}]
    lecteur, csrf_l = await login("lecteur")
    inbox = (await lecteur.get("/api/me/notifications")).json()
    assert inbox["items"][0]["event"] == "mention" and "chef vous cite" in inbox["items"][0]["title"]
    inbox_t = (await tech.get("/api/me/notifications")).json()
    assert inbox_t["items"][0]["event"] == "comment"
    # L'auteur n'est pas prévenu de son propre commentaire
    assert not any(
        n["event"] in ("mention", "comment") for n in (await chef.get("/api/me/notifications")).json()["items"]
    )

    # On ne cite pas quelqu'un d'extérieur
    r = await chef.post(
        f"/api/projects/{pid}/nodes/{node['id']}/comments",
        json={"body": "@externe", "mentions": [ids["externe"]]},
        headers=h,
    )
    assert r.status_code == 422

    # Le lecteur lit mais n'écrit pas
    assert (await lecteur.get(f"/api/projects/{pid}/nodes/{node['id']}/comments")).json()["can_comment"] is False
    r = await lecteur.post(
        f"/api/projects/{pid}/nodes/{node['id']}/comments", json={"body": "x"}, headers={"X-CSRF-Token": csrf_l}
    )
    assert r.status_code == 403 and "rôle" in r.json()["detail"]

    # Modification : seule une nouvelle mention prévient ; seul l'auteur modifie
    r = await tech.put(
        f"/api/projects/{pid}/comments/{c['id']}", json={"body": "pirate"}, headers={"X-CSRF-Token": csrf_t}
    )
    assert r.status_code == 403
    r = await chef.put(
        f"/api/projects/{pid}/comments/{c['id']}",
        json={"body": "@lecteur @tech peux-tu valider ?", "mentions": [ids["lecteur"], ids["tech"]]},
        headers=h,
    )
    assert r.status_code == 200 and r.json()["edited_at"]
    assert (await tech.get("/api/me/notifications")).json()["items"][0]["event"] == "mention"
    assert sum(1 for n in (await lecteur.get("/api/me/notifications")).json()["items"] if n["event"] == "mention") == 1

    # Compteur par tâche
    counts = (await chef.get(f"/api/projects/{pid}/comments/counts")).json()
    assert counts == {node["id"]: 1}

    # Extérieur : rien
    ext, _ = await login("externe")
    assert (await ext.get(f"/api/projects/{pid}/nodes/{node['id']}/comments")).status_code == 404


async def test_pieces_jointes_et_suppression(ctx):
    pid = ctx["project"]
    chef, csrf = await login("chef")
    h = {"X-CSRF-Token": csrf}
    node = await _task(pid, chef, h)
    tech, csrf_t = await login("tech")
    ht = {"X-CSRF-Token": csrf_t}
    c = (
        await tech.post(
            f"/api/projects/{pid}/nodes/{node['id']}/comments", json={"body": "Config avant bascule"}, headers=ht
        )
    ).json()
    url = f"/api/projects/{pid}/comments/{c['id']}/attachments"

    r = await tech.post(url, params={"filename": "sw-core.cfg"}, content=b"hostname SW-CORE\n", headers=ht)
    assert r.status_code == 201, r.text
    cfg = r.json()
    r = await tech.post(url, params={"filename": "capture.png"}, content=PNG, headers=ht)
    png = r.json()
    assert png["inline"] is True
    r = await tech.post(url, params={"filename": "outil.exe"}, content=b"MZ\x90", headers=ht)
    assert r.status_code == 422 and "refusé" in r.json()["detail"]
    # Seul l'auteur joint des fichiers à son commentaire
    r = await chef.post(url, params={"filename": "a.txt"}, content=b"x", headers=h)
    assert r.status_code == 403

    # Fichier plus gros que la limite générale des requêtes (2 Mo) mais sous 10 Mo : accepté
    big = b"%PDF-1.7\n" + b"0" * (3 * 1024 * 1024)
    r = await tech.post(url, params={"filename": "plan.pdf"}, content=big, headers=ht)
    assert r.status_code == 201, r.text

    # Téléchargement : toujours en pièce jointe, type reconnu, nosniff
    lecteur, csrf_l = await login("lecteur")
    r = await lecteur.get(f"/api/projects/{pid}/attachments/{cfg['id']}")
    assert r.status_code == 200 and r.content == b"hostname SW-CORE\n"
    assert r.headers["content-disposition"].startswith("attachment")
    assert r.headers["content-type"].startswith("text/plain")
    assert r.headers["x-content-type-options"] == "nosniff"
    assert "default-src 'none'" in r.headers["content-security-policy"]
    # Une image peut s'afficher dans le fil
    r = await lecteur.get(f"/api/projects/{pid}/attachments/{png['id']}", params={"inline": "true"})
    assert r.headers["content-disposition"].startswith("inline")
    # Un texte ne s'affiche jamais directement
    r = await lecteur.get(f"/api/projects/{pid}/attachments/{cfg['id']}", params={"inline": "true"})
    assert r.headers["content-disposition"].startswith("attachment")
    # Extérieur à l'intervention : introuvable
    ext, _ = await login("externe")
    assert (await ext.get(f"/api/projects/{pid}/attachments/{cfg['id']}")).status_code == 404

    thread = (await chef.get(f"/api/projects/{pid}/nodes/{node['id']}/comments")).json()
    item = thread["items"][0]
    assert [a["filename"] for a in item["attachments"]] == ["sw-core.cfg", "capture.png", "plan.pdf"]
    assert item["can_edit"] is False and item["can_delete"] is True  # le chef de projet modère

    # Le lecteur ne supprime rien ; le chef de projet retire un fichier puis le commentaire
    r = await lecteur.delete(f"/api/projects/{pid}/attachments/{png['id']}", headers={"X-CSRF-Token": csrf_l})
    assert r.status_code == 403 and "auteur" in r.json()["detail"]
    assert (await chef.delete(f"/api/projects/{pid}/attachments/{png['id']}", headers=h)).status_code == 204
    assert (await chef.delete(f"/api/projects/{pid}/comments/{c['id']}", headers=h)).status_code == 204
    assert (await chef.get(f"/api/projects/{pid}/nodes/{node['id']}/comments")).json()["items"] == []
    assert (await lecteur.get(f"/api/projects/{pid}/attachments/{cfg['id']}")).status_code == 404


async def test_corbeille_garde_les_commentaires(ctx):
    pid = ctx["project"]
    chef, csrf = await login("chef")
    h = {"X-CSRF-Token": csrf}
    node = await _task(pid, chef, h)
    await chef.post(f"/api/projects/{pid}/nodes/{node['id']}/comments", json={"body": "À garder"}, headers=h)
    r = await chef.delete(f"/api/projects/{pid}/nodes/{node['id']}", headers=h)
    assert r.status_code in (200, 204), r.text
    # Tâche à la corbeille : son fil n'est plus accessible
    assert (await chef.get(f"/api/projects/{pid}/nodes/{node['id']}/comments")).status_code == 404
    trash = (await chef.get(f"/api/projects/{pid}/trash")).json()
    items = trash["items"] if isinstance(trash, dict) else trash
    r = await chef.post(f"/api/projects/{pid}/trash/{items[0]['id']}/restore", headers=h)
    assert r.status_code == 200, r.text
    thread = (await chef.get(f"/api/projects/{pid}/nodes/{node['id']}/comments")).json()
    assert [c["body"] for c in thread["items"]] == ["À garder"]
