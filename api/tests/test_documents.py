"""Import de documents : lecture des formats, détection du type, carte proposée, puis création."""

import io
import json
import zipfile

import openpyxl
import pytest

from app import custom, transfer
from app.documents import analyse, readers

from .conftest import login

KINDS = custom.default_kinds()
LIST = [(k.key, k.label) for k in KINDS.items]
TREES = {k.key: [(p.title, [(t.title, t.key_point) for t in p.tasks]) for p in k.tree] for k in KINDS.items}


def run(data: bytes, name: str, **kw):
    out = analyse.analyse(readers.read(data, name), name, LIST, TREES, **kw)
    transfer.parse(out["draft"])  # le brouillon doit toujours être importable tel quel
    return out


def titles(out) -> list[str]:
    return [n["title"] for n in out["draft"]["nodes"]]


def node(out, title: str) -> dict:
    return next(n for n in out["draft"]["nodes"] if n["title"].startswith(title))


TEXTE = """# Migration du site de Lyon

## Préparation
- Visite technique du nouveau site (!) — Responsable : Paul Martin
- Commande des liens opérateur @Julie 15/01/2027
  - Fibre principale
  - Lien de secours 4G
- Check-list :
  - [ ] Plans de la baie validés
  - [x] Accès badge obtenus

## Bascule
1. Arrêt des serveurs
2. Transport des baies
3. Remise en service
### Contrôles
- Ping des passerelles
- Tests applicatifs critiques

## Go / No go final
"""


def test_texte_markdown():
    out = run(TEXTE.encode(), "demenagement.md", complete=False)
    a = out["analysis"]
    assert a["kind"] == "site" and a["ranking"][0]["key"] == "site"
    d = out["draft"]
    assert d["project"]["title"] == "Migration du site de Lyon"
    assert d["project"]["code"] == "DEMENAGEMENT"
    assert titles(out)[:2] == ["Préparation", "Visite technique du nouveau site"]
    visite = node(out, "Visite technique")
    assert visite["is_key_point"] and visite["assignees"]
    fibre = node(out, "Fibre principale")
    assert fibre["parent"] == node(out, "Commande des liens")["ref"]
    assert node(out, "Commande des liens")["due_at"].startswith("2027-01-15")
    # « Check-list : » et « Contrôles » deviennent des check-lists de la tâche ou de la phase au-dessus
    prep = node(out, "Préparation")
    assert [(c["label"], c["is_done"]) for c in prep["checklist"]] == [
        ("Plans de la baie validés", False),
        ("Accès badge obtenus", True),
    ]
    bascule = node(out, "Bascule")
    assert [c["label"] for c in bascule["checklist"]] == ["Ping des passerelles", "Tests applicatifs critiques"]
    assert bascule["checklist"][1]["is_blocking"]
    assert "Contrôles" not in titles(out)
    assert node(out, "Go / No go")["kind"] == "jalon"
    assert {p["display_name"] for p in d["people"]} == {"Paul Martin", "Julie"}


def test_complement_par_la_carte_de_depart():
    out = run(TEXTE.encode(), "demenagement.md", complete=True)
    stats = out["analysis"]["stats"]
    assert stats["completed"] and stats["from_template"] > 0
    t = titles(out)
    # la carte du type ajoute ce qui manque, sans doublon de ce que le document dit déjà
    assert t[0] == "Cadrage" and "Clôture" in t
    assert t.count("Visite technique du nouveau site") == 1
    assert node(out, "Cadrage")["from_template"] and not node(out, "Bascule")["from_template"]
    # type imposé : c'est sa carte qui complète
    forced = run(TEXTE.encode(), "demenagement.md", kind="wifi", complete=True)
    assert forced["analysis"]["kind"] == "wifi" and forced["analysis"]["detected_kind"] == "site"
    assert "Étude de couverture" in titles(forced)


def test_texte_numerote_et_colle_depuis_un_tableur():
    txt = "1. Préparation\n1.1 Sauvegarde des switchs\n1.2 Configuration des VLAN\n2. Bascule\n2.1 Bascule du coeur"
    out = run(txt.encode("cp1252"), "plan.txt", complete=False)
    assert titles(out) == ["Préparation", "Sauvegarde des switchs", "Configuration des VLAN", "Bascule",
                           "Bascule du coeur"]  # fmt: skip
    colle = "Tâche\tResponsable\tStatut\nCâblage baie\tPaul\tfait\nTests\tJulie\ten cours\n"
    out = run(colle.encode(), "colle.txt", complete=False)
    assert node(out, "Câblage baie")["status"] == "termine"
    assert node(out, "Tests")["status"] == "en_cours"


def _xlsx(sheets: dict[str, list[list]]) -> bytes:
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for name, rows in sheets.items():
        ws = wb.create_sheet(name)
        for r in rows:
            ws.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_excel_taches_et_plan_d_adressage():
    from datetime import datetime

    data = _xlsx(
        {
            "Planning": [
                ["Planning de la re-IP"],
                ["N°", "Phase", "Tâche", "Responsable", "Date", "Statut", "Critique", "Contrôles", "Dépend de"],
                [
                    "1",
                    "Préparation",
                    "Valider le plan d'adressage",
                    "Paul Martin",
                    datetime(2027, 2, 1),
                    "fait",
                    "oui",
                    "Plan relu; Plan signé",
                    "",
                ],
                ["2", "", "Préparer les étendues DHCP", "Julie <julie@exemple.fr>", "03/02/2027", "", "", "", "1"],
                ["3", "Bascule", "Basculer les serveurs", "Paul Martin, Julie", "", "en cours", "", "", "2"],
            ],  # fmt: skip
            "Adressage": [
                ["Équipement", "Type", "Ancienne IP", "Nouvelle IP", "Nouveau réseau", "VLAN", "Passerelle"],
                ["SW-CORE-01", "switch", "192.168.1.2", "10.10.0.2", "10.10.0.0/24", "10", "10.10.0.1"],
                ["srv-ad01", "", "192.168.1.10", "10.10.1.10", "10.10.1.0/24", "11", "10.10.1.1"],
                ["imp-compta", "", "192.168.1.50", "10.10.1.50", "10.10.1.0/24", "11", "10.10.1.1"],
                ["pc-sans-ip", "", "192.168.1.70", "", "", "", ""],
            ],
        }
    )
    out = run(data, "reip-siege.xlsx", complete=False)
    a = out["analysis"]
    assert a["kind"] == "reip", a["ranking"]
    d = out["draft"]
    assert [n["title"] for n in d["nodes"] if n["parent"] is None] == ["Préparation", "Bascule"]
    valider = node(out, "Valider le plan")
    assert valider["status"] == "termine" and valider["is_key_point"]
    assert valider["due_at"].startswith("2027-02-01")
    assert [c["label"] for c in valider["checklist"]] == ["Plan relu", "Plan signé"]
    dhcp = node(out, "Préparer les étendues")
    assert dhcp["parent"] == node(out, "Préparation")["ref"]  # phase vide = même phase que la ligne au-dessus
    assert dhcp["due_at"].startswith("2027-02-03")
    assert len(d["dependencies"]) == 2
    julie = next(p for p in d["people"] if p["email"] == "julie@exemple.fr")
    assert julie["display_name"] == "Julie"
    assert len(node(out, "Basculer les serveurs")["assignees"]) == 2
    assert d["project"]["window_start"].startswith("2027-02-01")
    assert d["project"]["title"] == "Planning de la re-IP"

    assert len(d["assets"]) == 4 and len(d["mappings"]) == 3
    kinds = {a["hostname"]: a["kind"] for a in d["assets"]}
    assert kinds["SW-CORE-01"] == "switch" and kinds["srv-ad01"] == "serveur" and kinds["imp-compta"] == "imprimante"
    plans = {p["new_cidr"]: p for p in d["plans"]}
    assert set(plans) == {"10.10.0.0/24", "10.10.1.0/24"}
    assert plans["10.10.1.0/24"]["new_vlan"] == 11 and plans["10.10.1.0/24"]["new_gateway"] == "10.10.1.1"
    assert plans["10.10.1.0/24"]["old_cidr"] == "192.168.1.0/24"
    bascule = node(out, "Bascule du plan d'adressage")
    assert bascule["parent"] == node(out, "Bascule")["ref"] and len(bascule["checklist"]) == 2
    assert any("sans nouvelle adresse" in n for n in a["notes"])


def test_csv_liste_de_reseaux_segmentation():
    csv = "Nom;Réseau;VLAN;Passerelle\nServeurs;10.20.10.0/24;110;10.20.10.1\nToIP;10.20.20.0/24;120;10.20.20.254\n"
    out = run(csv.encode("cp1252"), "zones.csv", complete=False)
    d = out["draft"]
    assert [(p["label"], p["new_vlan"]) for p in d["plans"]] == [("Serveurs", 110), ("ToIP", 120)]
    assert out["analysis"]["kind"] == "segmentation"


def test_word_titres_listes_cases_et_tableau():
    docx = pytest.importorskip("docx")
    doc = docx.Document()
    doc.core_properties.title = ""
    doc.add_heading("Migration de la messagerie suite au rachat", level=0)
    doc.add_heading("Préparation", level=1)
    doc.add_paragraph("Inventaire des boîtes aux lettres", style="List Bullet")
    doc.add_paragraph("Boîtes partagées", style="List Bullet 2")
    doc.add_paragraph("Créer le tenant cible", style="List Number")
    doc.add_heading("Points de contrôle", level=2)
    doc.add_paragraph("Licences Microsoft 365 commandées", style="List Bullet")
    doc.add_heading("Migration", level=1)
    doc.add_paragraph("Bascule des enregistrements MX et de la messagerie.")
    t = doc.add_table(rows=3, cols=3)
    for i, row in enumerate([["Action", "Qui", "Échéance"], ["Synchroniser l'annuaire", "Inès", "2027-03-02"],
                             ["Migrer les boîtes", "Inès", "2027-03-09"]]):  # fmt: skip
        for j, v in enumerate(row):
            t.cell(i, j).text = v
    buf = io.BytesIO()
    doc.save(buf)
    out = run(buf.getvalue(), "fusion.docx", complete=False)
    assert out["analysis"]["stats"]["format"] == "Word"
    assert out["analysis"]["kind"] == "societe", out["analysis"]["ranking"]
    d = out["draft"]
    assert d["project"]["title"] == "Migration de la messagerie suite au rachat"
    t = titles(out)
    assert t[:4] == ["Préparation", "Inventaire des boîtes aux lettres", "Boîtes partagées", "Créer le tenant cible"]
    assert node(out, "Boîtes partagées")["parent"] == node(out, "Inventaire")["ref"]
    assert [c["label"] for c in node(out, "Préparation")["checklist"]] == ["Licences Microsoft 365 commandées"]
    assert node(out, "Migration")["description"].startswith("Bascule des enregistrements MX")
    assert node(out, "Synchroniser l'annuaire")["due_at"].startswith("2027-03-02")


def _odt(body: str) -> bytes:
    ns = (
        'xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
        'xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0" '
        'xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0"'
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("mimetype", "application/vnd.oasis.opendocument.text")
        z.writestr("content.xml", f'<office:document-content {ns}><office:body><office:text>{body}'
                   "</office:text></office:body></office:document-content>")  # fmt: skip
    return buf.getvalue()


def test_opendocument_texte():
    body = (
        '<text:h text:outline-level="1">Déploiement wifi</text:h>'
        "<text:list><text:list-item><text:p>Étude de couverture radio</text:p>"
        "<text:list><text:list-item><text:p>Bâtiment A</text:p></text:list-item></text:list>"
        "</text:list-item><text:list-item><text:p>[ ] SSID invités validé</text:p></text:list-item></text:list>"
        '<text:h text:outline-level="1">Pose des bornes</text:h>'
    )
    out = run(_odt(body), "wifi.odt", complete=False)
    assert out["analysis"]["kind"] == "wifi"
    assert titles(out) == ["Déploiement wifi", "Étude de couverture radio", "Bâtiment A", "Pose des bornes"]
    assert node(out, "Déploiement wifi")["checklist"][0]["label"] == "SSID invités validé"


def test_pdf():
    fpdf = pytest.importorskip("fpdf")
    pdf = fpdf.FPDF()
    pdf.add_page()
    pdf.set_font("helvetica", size=12)
    for line in ["1. Preparation", "1.1 Regles de filtrage du firewall revues", "1.2 Tunnels VPN recenses",
                 "2. Bascule", "2.1 Mise en place des firewalls FortiGate"]:  # fmt: skip
        pdf.cell(0, 8, line, new_x="LMARGIN", new_y="NEXT")
    out = run(bytes(pdf.output()), "firewall.pdf", complete=False)
    assert out["analysis"]["kind"] == "securite"
    assert titles(out)[:3] == ["Preparation", "Regles de filtrage du firewall revues", "Tunnels VPN recenses"]


def test_fichiers_refuses():
    with pytest.raises(readers.ReadError, match="non pris en charge"):
        readers.read(b"x", "image.png")
    with pytest.raises(readers.ReadError, match="illisible"):
        readers.read(b"PK\x03\x04pas un zip", "faux.docx")
    # bombe ZIP : refusée avant toute lecture
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("word/document.xml", b"0" * (readers.MAX_UNZIPPED + 1))
    with pytest.raises(readers.ReadError, match="trop volumineuse"):
        readers.read(buf.getvalue(), "bombe.docx")
    # entités XML : defusedxml refuse
    evil = '<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaa">]><x>&a;</x>'
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("word/document.xml", evil)
    with pytest.raises(Exception):  # noqa: B017 - EntitiesForbidden ou ReadError selon la version
        readers.read(buf.getvalue(), "entites.docx")


def test_detection_sans_indice():
    out = run(b"Quelques notes sans rapport\n- acheter du cafe\n", "notes.txt", complete=False)
    assert out["analysis"]["kind"] == "mixte"


async def test_api_analyse_puis_creation(ctx):
    chef, csrf = await login("chef")
    h = {"X-CSRF-Token": csrf}
    r = await chef.post("/api/projects/analyse?filename=demenagement.md", content=TEXTE.encode(), headers=h)
    assert r.status_code == 200, r.text
    res = r.json()
    assert res["analysis"]["kind"] == "site"
    draft = res["draft"]
    # L'utilisateur retire une tâche dans l'aperçu, puis crée l'intervention par l'import habituel
    draft["nodes"] = [n for n in draft["nodes"] if n["title"] != "Transport des baies"]
    r = await chef.post("/api/projects/import", content=json.dumps(draft), headers=h)
    assert r.status_code == 201, r.text
    pid = r.json()["id"]
    nodes = (await chef.get(f"/api/projects/{pid}/nodes")).json()
    assert "Transport des baies" not in {n["title"] for n in nodes}
    assert any(n["title"] == "Visite technique du nouveau site" and n["is_key_point"] for n in nodes)

    r = await chef.post("/api/projects/analyse?filename=x.png", content=b"abc", headers=h)
    assert r.status_code == 422 and "non pris en charge" in r.json()["detail"]["problems"][0]
    r = await chef.post("/api/projects/analyse?filename=x.txt", content=b"", headers=h)
    assert r.status_code == 422
    anonyme_status = (await (await login("externe"))[0].post("/api/projects/analyse", content=b"a")).status_code
    assert anonyme_status == 403  # sans jeton CSRF
