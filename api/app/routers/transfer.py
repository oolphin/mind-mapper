"""Export et import d'une intervention complète (fichier JSON versionné)."""

import json
import re
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from .. import audit, custom, transfer
from ..db import get_db
from ..deps import client_ip, current_user, require
from ..documents import analyse, readers
from ..i18n import request_lang
from ..models import Project, User
from ..security import Action

router = APIRouter(prefix="/projects", tags=["projects"])


async def _read_body(request: Request) -> bytearray:
    """Corps de la requête, refusé au-delà de 20 Mo sans tout charger en mémoire."""
    length = request.headers.get("content-length")
    if length and length.isdigit() and int(length) > transfer.MAX_BYTES:
        raise HTTPException(413, {"problems": ["fichier trop volumineux (20 Mo au maximum)"]})
    body = bytearray()
    async for chunk in request.stream():
        body += chunk
        if len(body) > transfer.MAX_BYTES:
            raise HTTPException(413, {"problems": ["fichier trop volumineux (20 Mo au maximum)"]})
    return body


@router.get("/{project_id}/export")
async def export_project(
    project_id: uuid.UUID,
    request: Request,
    user: User = Depends(require(Action.edit_structure)),
    db: AsyncSession = Depends(get_db),
):
    """Télécharge toute l'intervention : carte, check-lists, personnes, adressage, livrables, rapport."""
    project = await db.get(Project, project_id)
    if project is None or project.deleted_at is not None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Projet introuvable")
    data = await transfer.build(db, project)
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action="export",
        object_type="project",
        object_id=project.id,
        after={"tasks": len(data["nodes"]), "people": len(data["people"])},
    )
    await db.commit()
    safe = re.sub(r"[^A-Za-z0-9_-]", "_", project.code)
    return JSONResponse(
        data,
        headers={
            "Content-Disposition": f'attachment; filename="mind-mapper-{safe}.json"',
            "Cache-Control": "no-store",
        },
    )


@router.post("/import", status_code=201)
async def import_project(
    request: Request,
    check: bool = Query(False, description="Vérifie le fichier et montre le résultat sans rien créer"),
    code: str | None = Query(None, min_length=2, max_length=32, pattern=r"^[A-Za-z0-9_-]+$"),
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    """Crée une nouvelle intervention à partir d'un fichier d'export.

    L'intervention d'origine n'est jamais écrasée : on obtient toujours une nouvelle intervention,
    dont la personne qui importe devient chef de projet.
    """
    body = await _read_body(request)
    try:
        raw = json.loads(body.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise HTTPException(422, {"problems": ["le fichier n'est pas un JSON lisible"]}) from None
    try:
        data = transfer.parse(raw)
    except transfer.ImportProblem as exc:
        raise HTTPException(422, {"problems": exc.problems}) from None

    project, summary = await transfer.restore(db, data, user, code)
    if check:
        await db.rollback()
        return JSONResponse({"check": True, **summary}, status_code=200)
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action="import",
        object_type="project",
        object_id=project.id,
        after={k: v for k, v in summary.items() if k != "notes"} | {"from": data.project.code},
    )
    await db.commit()
    return {"id": str(project.id), **summary}


@router.post("/analyse")
async def analyse_document(
    request: Request,
    filename: str = Query("", max_length=255, description="Nom du fichier, pour en connaître le format"),
    kind: str | None = Query(None, max_length=32, description="Type d'intervention imposé (sinon détecté)"),
    complete: bool | None = Query(None, description="Compléter avec la carte de départ du type (auto si absent)"),
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    """Lit un document (Excel, CSV, Word, OpenDocument, texte, PDF) et propose une intervention.

    Rien n'est créé : la réponse contient un brouillon au format d'export, que l'interface montre
    pour relecture puis envoie tel quel (ou corrigé) à POST /projects/import.
    """
    body = await _read_body(request)
    if not body:
        raise HTTPException(422, {"problems": ["fichier vide"]})
    lang = request_lang(request)
    settings = await custom.load(db, "kinds")
    # Libellés et carte de départ dans la langue de l'utilisateur
    kinds = [(k.key, k.label_for(lang)) for k in settings.items]
    trees = {
        k.key: [(p.title, [(t.title, t.key_point) for t in p.tasks]) for p in k.tree_for(lang)] for k in settings.items
    }
    try:
        doc = await run_in_threadpool(readers.read, bytes(body), filename)
        result = await run_in_threadpool(analyse.analyse, doc, filename, kinds, trees, kind, complete)
    except readers.ReadError as exc:
        raise HTTPException(422, {"problems": [str(exc)]}) from None
    try:
        transfer.parse(result["draft"])
    except transfer.ImportProblem as exc:  # ne devrait pas arriver : l'analyse produit un fichier valide
        raise HTTPException(422, {"problems": exc.problems}) from None
    return analyse.localize(result, lang)


@router.post("/{project_id}/checklist/read")
async def read_checklist_file(
    project_id: uuid.UUID,
    request: Request,
    filename: str = Query("", max_length=255, description="Nom du fichier, pour en connaître le format"),
    user: User = Depends(require(Action.edit_structure)),
):
    """Lit un fichier (Excel, CSV, Word, OpenDocument, texte, PDF) pour en faire une check-list.

    Rien n'est enregistré : la réponse donne les tableaux et les lignes trouvés, l'interface
    les montre en aperçu, puis envoie la liste retenue à POST .../checklist/paste.
    """
    body = await _read_body(request)
    if not body:
        raise HTTPException(422, {"problems": ["fichier vide"]})
    try:
        doc = await run_in_threadpool(readers.read, bytes(body), filename)
    except readers.ReadError as exc:
        raise HTTPException(422, {"problems": [str(exc)]}) from None
    sheets, lines = [], []
    for b in doc.blocks:
        if b.type == "table" and b.rows:
            sheets.append({"name": b.name or "", "rows": [r[:30] for r in b.rows[:1000]]})
        elif b.type in ("item", "para", "heading") and b.text.strip():
            lines.append({"label": b.text.strip()[:300], "done": bool(b.checked), "heading": b.type == "heading"})
    return {"format": doc.format, "sheets": sheets, "lines": lines[:1000]}
