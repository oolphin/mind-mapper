"""Ajout d'un vrai tableau croisé dynamique au classeur (XlsxWriter n'en écrit pas).

On reprend la méthode des bibliothèques qui en produisent depuis longtemps : un cache sans
enregistrements marqué « actualiser à l'ouverture ». Excel et LibreOffice relisent la feuille
« Tâches » en ouvrant le fichier et remplissent le tableau : lignes = phases, colonnes =
statuts, valeur = somme de la colonne « Feuille » (donc le nombre de tâches réelles, sans
compter deux fois une tâche maître et ses sous-tâches).

Le fichier xlsx est une archive zip : on y ajoute les parties du tableau croisé et on déclare
leurs liens, sans toucher au reste.
"""

import io
import re
import zipfile
from html import escape
from typing import Any

from xlsxwriter.utility import xl_rowcol_to_cell

MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PKG_REL = "http://schemas.openxmlformats.org/package/2006/relationships"
CT_CACHE = "application/vnd.openxmlformats-officedocument.spreadsheetml.pivotCacheDefinition+xml"
CT_RECORDS = "application/vnd.openxmlformats-officedocument.spreadsheetml.pivotCacheRecords+xml"
CT_TABLE = "application/vnd.openxmlformats-officedocument.spreadsheetml.pivotTable+xml"


def quoteattr(value: str) -> str:
    """Valeur d'attribut XML entre guillemets, caractères spéciaux échappés."""
    return '"' + escape(value, quote=True) + '"'


def _cache(sheet: str, ref: str, names: list[str]) -> str:
    fields = "".join(f'<cacheField name={quoteattr(n)} numFmtId="0"><sharedItems/></cacheField>' for n in names)
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        f'<pivotCacheDefinition xmlns="{MAIN}" xmlns:r="{REL}" r:id="rId1" refreshOnLoad="1" '
        'refreshedBy="Mind Mapper" refreshedDate="0" createdVersion="3" refreshedVersion="3" '
        'minRefreshableVersion="3" recordCount="0">'
        f'<cacheSource type="worksheet"><worksheetSource ref="{ref}" sheet={quoteattr(sheet)}/></cacheSource>'
        f'<cacheFields count="{len(names)}">{fields}</cacheFields>'
        "</pivotCacheDefinition>"
    )


def _records() -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        f'<pivotCacheRecords xmlns="{MAIN}" xmlns:r="{REL}" count="0"/>'
    )


def _table(names: list[str], row_f: int, col_f: int, data_f: int, data_name: str, caption: str) -> str:
    fields = []
    for i in range(len(names)):
        if i == row_f:
            fields.append(
                '<pivotField axis="axisRow" showAll="0"><items count="1"><item t="default"/></items></pivotField>'
            )
        elif i == col_f:
            fields.append(
                '<pivotField axis="axisCol" showAll="0"><items count="1"><item t="default"/></items></pivotField>'
            )
        elif i == data_f:
            fields.append('<pivotField dataField="1" showAll="0"/>')
        else:
            fields.append('<pivotField showAll="0"/>')
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        f'<pivotTableDefinition xmlns="{MAIN}" name="Pivot1" cacheId="1" applyNumberFormats="0" '
        'applyBorderFormats="0" applyFontFormats="0" applyPatternFormats="0" applyAlignmentFormats="0" '
        f'applyWidthHeightFormats="1" dataCaption={quoteattr(caption)} updatedVersion="3" '
        'minRefreshableVersion="3" createdVersion="3" useAutoFormatting="1" itemPrintTitles="1" indent="0" '
        'outline="1" outlineData="1" multipleFieldFilters="0">'
        '<location ref="A3:B4" firstHeaderRow="1" firstDataRow="1" firstDataCol="1"/>'
        f'<pivotFields count="{len(names)}">{"".join(fields)}</pivotFields>'
        f'<rowFields count="1"><field x="{row_f}"/></rowFields>'
        f'<colFields count="1"><field x="{col_f}"/></colFields>'
        f'<dataFields count="1"><dataField name={quoteattr(data_name)} fld="{data_f}" baseField="0" baseItem="0"/>'
        "</dataFields>"
        '<pivotTableStyleInfo name="PivotStyleMedium2" showRowHeaders="1" showColHeaders="1" showRowStripes="0" '
        'showColStripes="0" showLastColumn="1"/>'
        "</pivotTableDefinition>"
    )


def _xml_text(value: str) -> str:
    return value.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def _next_rid(rels: str) -> str:
    used = {int(n) for n in re.findall(r'Id="rId(\d+)"', rels)}
    return f"rId{max(used, default=0) + 1}"


def add_pivot(data: bytes, ds: Any, table: dict[str, Any], pivot_sheet: str) -> bytes:
    cols: list[str] = table["cols"]
    names = [table["label"][c] for c in cols]
    try:
        row_f, col_f, data_f = cols.index("phase"), cols.index("status"), cols.index("leaf")
    except ValueError:
        return data
    ref = f"A1:{xl_rowcol_to_cell(table['rows'], len(cols) - 1)}"

    src = zipfile.ZipFile(io.BytesIO(data))
    files = {i.filename: src.read(i.filename) for i in src.infolist()}
    workbook = files["xl/workbook.xml"].decode()
    wb_rels = files["xl/_rels/workbook.xml.rels"].decode()

    # Feuille qui reçoit le tableau croisé
    m = re.search(rf'<sheet name="{re.escape(_xml_text(pivot_sheet))}" sheetId="\d+" r:id="(rId\d+)"/>', workbook)
    if not m:
        return data
    target = re.search(rf'Id="{m.group(1)}"[^>]*Target="([^"]+)"', wb_rels) or re.search(
        rf'Target="([^"]+)"[^>]*Id="{m.group(1)}"', wb_rels
    )
    if not target:
        return data
    sheet_path = "xl/" + target.group(1).lstrip("/").removeprefix("xl/")
    sheet_rels_path = sheet_path.replace("worksheets/", "worksheets/_rels/") + ".rels"

    files["xl/pivotCache/pivotCacheDefinition1.xml"] = _cache(table["sheet"], ref, names).encode()
    files["xl/pivotCache/pivotCacheRecords1.xml"] = _records().encode()
    files["xl/pivotCache/_rels/pivotCacheDefinition1.xml.rels"] = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        f'<Relationships xmlns="{PKG_REL}"><Relationship Id="rId1" '
        f'Type="{REL}/pivotCacheRecords" Target="pivotCacheRecords1.xml"/></Relationships>'
    ).encode()
    data_name = ds.t("t_tasks")
    files["xl/pivotTables/pivotTable1.xml"] = _table(
        names, row_f, col_f, data_f, data_name, "Valeurs" if ds.lang == "fr" else "Values"
    ).encode()
    files["xl/pivotTables/_rels/pivotTable1.xml.rels"] = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        f'<Relationships xmlns="{PKG_REL}"><Relationship Id="rId1" '
        f'Type="{REL}/pivotCacheDefinition" Target="../pivotCache/pivotCacheDefinition1.xml"/></Relationships>'
    ).encode()

    # Lien feuille -> tableau croisé
    rel = f'<Relationship Id="RID" Type="{REL}/pivotTable" Target="../pivotTables/pivotTable1.xml"/>'
    if sheet_rels_path in files:
        sr = files[sheet_rels_path].decode()
        sr = sr.replace("</Relationships>", rel.replace("RID", _next_rid(sr)) + "</Relationships>")
    else:
        sr = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            f'<Relationships xmlns="{PKG_REL}">{rel.replace("RID", "rId1")}</Relationships>'
        )
    files[sheet_rels_path] = sr.encode()

    # Classeur -> cache
    rid = _next_rid(wb_rels)
    wb_rels = wb_rels.replace(
        "</Relationships>",
        f'<Relationship Id="{rid}" Type="{REL}/pivotCacheDefinition" '
        'Target="pivotCache/pivotCacheDefinition1.xml"/></Relationships>',
    )
    caches = f'<pivotCaches><pivotCache cacheId="1" r:id="{rid}"/></pivotCaches>'
    if "<calcPr" in workbook:
        workbook = re.sub(r"(<calcPr[^>]*/>)", lambda mm: mm.group(1) + caches, workbook, count=1)
    else:
        workbook = workbook.replace("</workbook>", caches + "</workbook>")
    files["xl/workbook.xml"] = workbook.encode()
    files["xl/_rels/workbook.xml.rels"] = wb_rels.encode()

    ct = files["[Content_Types].xml"].decode()
    ct = ct.replace(
        "</Types>",
        f'<Override PartName="/xl/pivotCache/pivotCacheDefinition1.xml" ContentType="{CT_CACHE}"/>'
        f'<Override PartName="/xl/pivotCache/pivotCacheRecords1.xml" ContentType="{CT_RECORDS}"/>'
        f'<Override PartName="/xl/pivotTables/pivotTable1.xml" ContentType="{CT_TABLE}"/></Types>',
    )
    files["[Content_Types].xml"] = ct.encode()

    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        # [Content_Types].xml en premier, comme le veulent certains lecteurs
        for name in sorted(files, key=lambda n: (n != "[Content_Types].xml", n)):
            z.writestr(name, files[name])
    return out.getvalue()
