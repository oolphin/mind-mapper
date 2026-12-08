"""Rapport post-intervention : textes saisis par l'équipe, aperçu et PDF en un clic."""

import re
import uuid
from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import audit, report
from ..db import get_db
from ..deps import admin_bypass, client_ip, project_role, require
from ..i18n import request_lang
from ..models import Project, Report, User
from ..security import Action, is_allowed
from .costs import block_for

router = APIRouter(prefix="/projects", tags=["rapport"])

Long = Field(default=None, max_length=20000)


class ReportIn(BaseModel):
    summary: str | None = Long
    deviations: str | None = Long
    recommendations: str | None = Long
    signed_by_client: str | None = Field(default=None, max_length=160)
    signed_at: datetime | None = None
    locked: bool = False
    # Version lue avant modification : refus si quelqu'un a enregistré entre-temps
    version: int = Field(default=0, ge=0)


async def _project(db: AsyncSession, project_id: uuid.UUID) -> Project:
    project = await db.get(Project, project_id)
    if project is None or project.deleted_at is not None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Projet introuvable")
    return project


@router.get("/{project_id}/report")
async def get_report(
    project_id: uuid.UUID,
    request: Request,
    user: User = Depends(require(Action.view)),
    db: AsyncSession = Depends(get_db),
):
    """Aperçu du rapport : les mêmes données que le PDF, plus le droit de modifier les textes."""
    project = await _project(db, project_id)
    data = await report.collect(db, project, request_lang(request))
    data["costs"] = await block_for(db, project, user)
    role = await project_role(db, project_id, user)
    data["can_edit"] = is_allowed(role, Action.edit_report, is_admin=admin_bypass(user))
    return data


@router.put("/{project_id}/report")
async def save_report(
    project_id: uuid.UUID,
    body: ReportIn,
    request: Request,
    user: User = Depends(require(Action.edit_report)),
    db: AsyncSession = Depends(get_db),
):
    """Enregistre synthèse, écarts, recommandations et signature.

    Un rapport verrouillé ne change plus ; il faut d'abord le déverrouiller (locked=false seul).
    """
    project = await _project(db, project_id)
    row = (await db.execute(select(Report).where(Report.project_id == project_id))).scalar_one_or_none()
    current = row.version if row else 0
    if body.version != current:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Le rapport a été modifié entre-temps : rechargez-le avant d'enregistrer"
        )
    fields = body.model_dump(exclude={"version", "locked"})
    before = None
    if row is not None and row.locked:
        if body.locked:
            raise HTTPException(status.HTTP_409_CONFLICT, "Rapport verrouillé : déverrouillez-le pour le modifier")
        # Déverrouillage seul : les textes restent tels qu'ils étaient.
        before = {"locked": True}
        row.locked = False
    else:
        if row is None:
            row = Report(project_id=project_id)
            db.add(row)
        for k, v in fields.items():
            if isinstance(v, str):
                v = v.strip() or None
            setattr(row, k, v)
        row.locked = body.locked
    row.version = current + 1
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action="report_update",
        object_type="project",
        object_id=project.id,
        before=before,
        after={"locked": body.locked, "fields": [k for k, v in fields.items() if v]},
    )
    await db.commit()
    return await get_report(project_id, request, user, db)


@router.get("/{project_id}/report.pdf")
async def report_pdf(
    project_id: uuid.UUID,
    request: Request,
    lang: Literal["fr", "en"] | None = Query(None, description="Langue du rapport (sinon celle de l'utilisateur)"),
    tz: str | None = Query(None, max_length=64, description="Fuseau horaire des heures (Europe/Paris...)"),
    theme: str | None = Query(None, max_length=60, description="Thème d'export ou modele:<id> (sinon le défaut)"),
    user: User = Depends(require(Action.view)),
    db: AsyncSession = Depends(get_db),
):
    """Le rapport complet en PDF, aux couleurs de la Personnalisation."""
    return await _pdf(project_id, request, lang, tz, user, db, only_pv=False, theme=theme)


@router.get("/{project_id}/acceptance.pdf")
async def acceptance_pdf(
    project_id: uuid.UUID,
    request: Request,
    lang: Literal["fr", "en"] | None = Query(None, description="Langue du document (sinon celle de l'utilisateur)"),
    tz: str | None = Query(None, max_length=64, description="Fuseau horaire des heures (Europe/Paris...)"),
    theme: str | None = Query(None, max_length=60, description="Thème d'export ou modele:<id> (sinon le défaut)"),
    user: User = Depends(require(Action.view)),
    db: AsyncSession = Depends(get_db),
):
    """Le procès-verbal de recette seul, à faire signer."""
    return await _pdf(project_id, request, lang, tz, user, db, only_pv=True, theme=theme)


async def _pdf(project_id, request, lang, tz, user, db, *, only_pv: bool, theme: str | None = None) -> Response:
    project = await _project(db, project_id)
    lang = lang or request_lang(request)
    data = await report.collect(db, project, lang)
    if not only_pv:
        data["costs"] = await block_for(db, project, user)
    look = await report.settings_for_pdf(db, lang, theme)
    page = report.render_html(data, **look, tz=report.zone(tz), only_pv=only_pv)
    try:
        pdf = await run_in_threadpool(report.render_pdf, page)
    except OSError:
        # Bibliothèque Pango absente : l'installateur la met en place, sinon on le dit clairement.
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "Le moteur PDF n'est pas disponible sur ce serveur : relancez l'installateur pour le mettre en place",
        ) from None
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action="acceptance_pdf" if only_pv else "report_pdf",
        object_type="project",
        object_id=project.id,
        after={"lang": lang, "size": len(pdf), "theme": theme or "défaut"},
    )
    await db.commit()
    safe = re.sub(r"[^A-Za-z0-9_-]", "_", project.code)
    stamp = datetime.now(UTC).strftime("%Y%m%d")
    if only_pv:
        prefix = "acceptance-record" if lang == "en" else "pv-recette"
    else:
        prefix = "intervention-report" if lang == "en" else "rapport-intervention"
    return Response(
        pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{prefix}-{safe}-{stamp}.pdf"'},
    )
