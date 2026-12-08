"""Exports de pilotage : classeur Excel, dossier PDF, présentation PowerPoint et CSV.

POST /projects/{id}/exports/{format} reçoit ce que la vue affiche (tâches retenues par les
filtres, dans l'ordre de l'écran, et colonnes visibles). Sans corps, tout est exporté.
Il suffit du droit de lecture (view), comme pour le rapport PDF.
"""

import csv
import io
import re
import uuid
from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from .. import audit, custom, report
from ..db import get_db
from ..deps import client_ip, require
from ..exports import choice
from ..exports import data as export_data
from ..exports.themes import ExportTheme
from ..i18n import request_lang
from ..models import Project, User
from ..security import Action
from .costs import block_for

router = APIRouter(prefix="/projects", tags=["exports"])

Format = Literal["xlsx", "pdf", "pptx", "csv"]
View = Literal["carte", "arbre", "liste", "tableau", "calendrier", "diagramme", "charge", "chrono"]

MEDIA = {
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "pdf": "application/pdf",
    "csv": "text/csv; charset=utf-8",
}
PREFIX = {
    "fr": {"xlsx": "pilotage", "pdf": "dossier-pilotage", "pptx": "point-pilotage", "csv": "taches"},
    "en": {"xlsx": "steering", "pdf": "steering-pack", "pptx": "steering-review", "csv": "tasks"},
}


class ExportIn(BaseModel):
    view: View | None = None
    # Tâches affichées, dans l'ordre de l'écran ; absent = toute l'intervention.
    ids: list[uuid.UUID] | None = Field(default=None, max_length=10000)
    columns: list[str] | None = Field(default=None, max_length=40)
    lang: Literal["fr", "en"] | None = None
    tz: str | None = Field(default=None, max_length=64)
    # Thème de présentation (clé d'un thème de la Personnalisation ; absent = celui par défaut)
    theme: str | None = Field(default=None, max_length=60)
    # Thème ajusté pour cet export seulement (si l'administrateur le permet), rien n'est enregistré
    theme_custom: ExportTheme | None = None
    # Modèle PowerPoint de société (son identifiant) : la présentation est construite dessus,
    # le PDF et le classeur en reprennent les couleurs et la police
    template: uuid.UUID | None = None


def _csv(ds: export_data.Dataset) -> bytes:
    out = io.StringIO()
    sep = ";" if ds.lang == "fr" else ","
    w = csv.writer(out, delimiter=sep, quoting=csv.QUOTE_MINIMAL, lineterminator="\r\n")
    cols = ds.columns
    w.writerow([ds.t(f"c_{c}") for c in cols])
    for r in ds.rows:
        row = []
        for c in cols:
            v = export_data.cell_text(ds, r, c)
            # Pas de formule déclenchée à l'ouverture dans un tableur (=, +, -, @ en tête de cellule).
            if v[:1] in ("=", "+", "-", "@", "\t", "\r"):
                v = "'" + v
            row.append(v)
        w.writerow(row)
    return ("﻿" + out.getvalue()).encode("utf-8")


def _render(fmt: str, ds: export_data.Dataset) -> bytes:
    if fmt == "xlsx":
        from ..exports import xlsx

        return xlsx.build(ds)
    if fmt == "pptx":
        from ..exports import pptx

        return pptx.build(ds)
    if fmt == "pdf":
        from ..exports import pdf

        return pdf.build(ds)
    return _csv(ds)


async def _export(
    project_id: uuid.UUID,
    fmt: str,
    body: ExportIn,
    request: Request,
    user: User,
    db: AsyncSession,
) -> Response:
    project = await db.get(Project, project_id)
    if project is None or project.deleted_at is not None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Projet introuvable")
    lang = body.lang or request_lang(request)
    if body.theme_custom is not None and not (await custom.load(db, "exports")).allow_custom:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Les thèmes ajustés à l'export sont désactivés")
    pick = await choice.resolve_choice(db, theme=body.theme, template=body.template, custom_theme=body.theme_custom)
    ds = await export_data.gather(
        db,
        project,
        lang=lang,
        tz=report.zone(body.tz),
        view=body.view,
        ids=body.ids,
        columns=body.columns,
        export_theme=pick.theme,
    )
    ds.look, ds.accent = pick.look, pick.look.accent
    ds.template = pick.template
    # Module Coûts : seulement pour qui a le droit de voir les montants de cette intervention
    ds.costs = await block_for(db, project, user, with_nodes=True)
    try:
        content = await run_in_threadpool(_render, fmt, ds)
    except OSError:
        # Bibliothèque Pango absente (PDF) : l'installateur la met en place.
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "Le moteur PDF n'est pas disponible sur ce serveur : relancez l'installateur pour le mettre en place",
        ) from None
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action=f"export_{fmt}",
        object_type="project",
        object_id=project.id,
        after={
            "view": body.view,
            "rows": len(ds.rows),
            "filtered": ds.filtered,
            "lang": lang,
            "size": len(content),
            "theme": pick.label,
        },
    )
    await db.commit()
    safe = re.sub(r"[^A-Za-z0-9_-]", "_", project.code)
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M")
    view = f"-{body.view}" if body.view and ds.filtered else ""
    name = f"{PREFIX[lang][fmt]}-{safe}{view}-{stamp}.{fmt}"
    return Response(
        content,
        media_type=MEDIA[fmt],
        headers={"Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "no-store"},
    )


@router.post("/{project_id}/exports/{fmt}")
async def export_view(
    project_id: uuid.UUID,
    fmt: Format,
    body: ExportIn,
    request: Request,
    user: User = Depends(require(Action.view)),
    db: AsyncSession = Depends(get_db),
):
    """Export de ce que montre la vue (tâches filtrées, colonnes visibles)."""
    return await _export(project_id, fmt, body, request, user, db)


@router.get("/{project_id}/exports/{fmt}")
async def export_all(
    project_id: uuid.UUID,
    fmt: Format,
    request: Request,
    lang: Literal["fr", "en"] | None = None,
    tz: str | None = None,
    theme: str | None = Query(None, max_length=60),
    template: uuid.UUID | None = None,
    user: User = Depends(require(Action.view)),
    db: AsyncSession = Depends(get_db),
):
    """Export de toute l'intervention, colonnes par défaut (lien direct, sans filtre)."""
    body = ExportIn(lang=lang, tz=tz, theme=theme, template=template)
    return await _export(project_id, fmt, body, request, user, db)
