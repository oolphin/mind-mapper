"""Exports de pilotage : classeur Excel, dossier PDF, présentation PowerPoint et CSV."""

import io
import warnings
import zipfile

from openpyxl import load_workbook
from pptx import Presentation
from pypdf import PdfReader

from .conftest import login
from .test_transfert import _projet_complet


def _classeur(content: bytes):
    with warnings.catch_warnings():
        # openpyxl ne connaît pas toutes les extensions de mise en forme : sans effet ici.
        warnings.simplefilter("ignore")
        return load_workbook(io.BytesIO(content))


async def _prepare(ctx):
    pid = ctx["project"]
    chef, csrf = await login("chef")
    h = {"X-CSRF-Token": csrf}
    await _projet_complet(chef, h, pid, ctx["plan"])
    nodes = (await chef.get(f"/api/projects/{pid}/nodes")).json()
    task = next(n for n in nodes if n["checklist"])
    r = await chef.patch(
        f"/api/projects/{pid}/nodes/{task['id']}",
        json={"status": "bloque", "moscow": "must", "due_at": "2020-01-01T08:00:00Z", "version": task["version"]},
        headers=h,
    )
    assert r.status_code == 200, r.text
    return pid, chef, h, nodes


async def test_classeur_complet(ctx):
    pid, chef, h, nodes = await _prepare(ctx)
    r = await chef.get(f"/api/projects/{pid}/exports/xlsx?tz=Europe/Paris")
    assert r.status_code == 200, r.text
    assert r.headers["content-type"].startswith("application/vnd.openxmlformats-officedocument.spreadsheetml")
    assert 'filename="pilotage-LYO-REIP-' in r.headers["content-disposition"]
    wb = _classeur(r.content)
    assert wb.sheetnames[:3] == ["Synthèse", "Tâches", "Par phase"]
    for name in ("Par intervenant", "Par équipe", "Statut × priorité", "Croisé dynamique", "Planning", "Risques"):
        assert name in wb.sheetnames
    ws = wb["Tâches"]
    heads = [c.value for c in ws[1]]
    assert heads[:3] == ["N°", "WBS", "Tâche"] and "Feuille" in heads
    assert ws.max_row == len(nodes) + 1
    assert "Taches" in ws.tables
    # Les synthèses sont des formules (recalculées par le tableur) qui lisent le tableau.
    assert "COUNTIFS(Taches[" in str(wb["Par phase"]["B5"].value)
    titles = [ws.cell(row=i, column=3).value for i in range(2, ws.max_row + 1)]
    assert "Tâche" in titles
    blocked = titles.index("Tâche") + 2
    assert ws.cell(row=blocked, column=heads.index("Statut") + 1).value == "Bloqué"
    assert ws.cell(row=blocked, column=heads.index("Priorité") + 1).value == "1 · Indispensable"
    assert ws.cell(row=blocked, column=heads.index("Retard (j)") + 1).value > 0
    # Vrai tableau croisé dynamique, actualisé à l'ouverture
    names = zipfile.ZipFile(io.BytesIO(r.content)).namelist()
    assert "xl/pivotTables/pivotTable1.xml" in names and "xl/pivotCache/pivotCacheDefinition1.xml" in names
    cache = zipfile.ZipFile(io.BytesIO(r.content)).read("xl/pivotCache/pivotCacheDefinition1.xml").decode()
    assert 'refreshOnLoad="1"' in cache and 'sheet="Tâches"' in cache
    # Alertes : la tâche bloquée et en retard y figure
    alerts = [c.value for c in wb["Retards et alertes"]["B"]]
    assert "Tâche" in alerts


async def test_vue_filtree_et_colonnes(ctx):
    pid, chef, h, nodes = await _prepare(ctx)
    keep = [n["id"] for n in nodes if n["title"] != "Phase"][::-1]
    body = {"view": "arbre", "ids": keep, "columns": ["title", "status", "assignees", "pct"], "lang": "en"}
    r = await chef.post(f"/api/projects/{pid}/exports/xlsx", json=body, headers=h)
    assert r.status_code == 200, r.text
    assert "-arbre-" in r.headers["content-disposition"] and "steering-LYO-REIP" in r.headers["content-disposition"]
    wb = _classeur(r.content)
    assert wb.sheetnames[:2] == ["Summary", "Tasks"]
    ws = wb["Tasks"]
    heads = [c.value for c in ws[1]]
    # Les colonnes de la vue d'abord, dans son ordre ; les colonnes utiles aux synthèses sont cachées.
    assert heads[:4] == ["Task", "Status", "Assignees", "Progress"]
    hidden = [ws.column_dimensions[c.column_letter].hidden for c in ws[1][4:]]
    assert hidden and all(hidden)
    assert ws.max_row == len(keep) + 1
    # Ordre de l'écran respecté
    order = {n["id"]: n["title"] for n in nodes}
    assert [ws.cell(row=i + 2, column=1).value for i in range(len(keep))] == [order[i] for i in keep]

    # Un identifiant étranger est ignoré, une colonne inconnue aussi
    body = {"ids": [keep[0], "00000000-0000-0000-0000-000000000000"], "columns": ["title", "nimporte"]}
    r = await chef.post(f"/api/projects/{pid}/exports/csv", json=body, headers=h)
    assert r.status_code == 200
    lines = r.content.decode("utf-8-sig").strip().splitlines()
    assert lines[0] == "Tâche" and len(lines) == 2


async def test_pdf_et_powerpoint(ctx):
    pid, chef, h, _ = await _prepare(ctx)
    r = await chef.post(f"/api/projects/{pid}/exports/pdf", json={"tz": "Europe/Paris"}, headers=h)
    assert r.status_code == 200, r.text
    assert r.content.startswith(b"%PDF")
    text = "\n".join(p.extract_text() for p in PdfReader(io.BytesIO(r.content)).pages)
    assert "Dossier de pilotage" in text and "Re-IP du site de Lyon" in text
    assert "Points d'attention" in text and "Décisions attendues" in text

    r = await chef.post(f"/api/projects/{pid}/exports/pptx", json={"lang": "en"}, headers=h)
    assert r.status_code == 200, r.text
    deck = Presentation(io.BytesIO(r.content))
    assert len(deck.slides) >= 8
    texts = {sh.text_frame.text for s in deck.slides for sh in s.shapes if sh.has_text_frame}
    assert "Re-IP du site de Lyon" in texts and "Decisions needed" in texts
    # Graphiques natifs (modifiables dans PowerPoint), pas des images
    assert any(sh.has_chart for s in deck.slides for sh in s.shapes)


async def test_csv_et_droits(ctx):
    pid, chef, h, nodes = await _prepare(ctx)
    task = next(n for n in nodes if n["title"] == "Sous-tâche")
    r = await chef.patch(
        f"/api/projects/{pid}/nodes/{task['id']}",
        json={"title": "=HYPERLINK(1)", "version": task["version"]},
        headers=h,
    )
    assert r.status_code == 200, r.text
    # Le lecteur peut exporter (droit de lecture), un non-membre ne voit rien
    lecteur, csrf_l = await login("lecteur")
    r = await lecteur.post(f"/api/projects/{pid}/exports/csv", json={}, headers={"X-CSRF-Token": csrf_l})
    assert r.status_code == 200, r.text
    assert r.content.startswith("﻿".encode())
    text = r.content.decode("utf-8-sig")
    assert text.splitlines()[0].startswith("N°;WBS;Tâche")
    assert ";'=HYPERLINK(1);" in text
    externe, csrf_e = await login("externe")
    r = await externe.post(f"/api/projects/{pid}/exports/xlsx", json={}, headers={"X-CSRF-Token": csrf_e})
    assert r.status_code == 404
    assert (await externe.get(f"/api/projects/{pid}/exports/pdf")).status_code == 404
    # Sans jeton CSRF, refus
    assert (await lecteur.post(f"/api/projects/{pid}/exports/csv", json={})).status_code == 403
    # Format inconnu
    assert (await chef.get(f"/api/projects/{pid}/exports/docx")).status_code == 422
    # Trace dans le journal du rapport
    r = await chef.get(f"/api/projects/{pid}/report")
    actions = [e["action"] for e in r.json()["journal"]["entries"]]
    assert "Tâches exportées en CSV" in actions


async def test_intervention_vide(ctx):
    pid = ctx["project"]
    chef, csrf = await login("chef")
    for fmt in ("xlsx", "pdf", "pptx", "csv"):
        r = await chef.get(f"/api/projects/{pid}/exports/{fmt}")
        assert r.status_code == 200, (fmt, r.text)
