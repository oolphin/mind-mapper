"""Commentaires des tâches, mentions @ et pièces jointes.

- Lire : droit de lecture sur l'intervention.
- Écrire et joindre un fichier : droit de suivre l'avancement (techniciens et chefs de projet).
- Modifier son commentaire : son auteur. Supprimer : son auteur ou un chef de projet.

Une mention prévient la personne citée (événement « mention ») ; les intervenants de la tâche
sont prévenus d'un nouveau commentaire (événement « comment »). Chacun peut couper l'un ou
l'autre dans ses réglages de notification.

Les fichiers sont envoyés un par un, bruts dans le corps de la requête, après la création
du commentaire. Leur contrôle est dans app/attachments.py.
"""

import uuid
from datetime import UTC, datetime
from urllib.parse import quote

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request, status
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import attachments, audit, notify
from ..acceptance import project_people
from ..db import get_db
from ..deps import admin_bypass, client_ip, project_role, require
from ..models import CommentAttachment, NodeComment, PlanNode, Project, ProjectRole, User
from ..security import Action, is_allowed

router = APIRouter(prefix="/projects", tags=["commentaires"])

MAX_BODY = 5000
MAX_COMMENTS_PER_NODE = 500


class PersonRef(BaseModel):
    id: uuid.UUID
    name: str


class AttachmentOut(BaseModel):
    id: uuid.UUID
    filename: str
    mime: str
    size: int
    inline: bool


class CommentOut(BaseModel):
    id: uuid.UUID
    node_id: uuid.UUID
    author: PersonRef | None
    body: str
    mentions: list[PersonRef]
    created_at: datetime
    edited_at: datetime | None
    attachments: list[AttachmentOut]
    can_edit: bool
    can_delete: bool


class Thread(BaseModel):
    items: list[CommentOut]
    can_comment: bool
    # Personnes que l'on peut citer : comptes qui ont un rôle sur l'intervention
    people: list[PersonRef]
    accept: list[str]
    max_bytes: int
    max_files: int


class CommentIn(BaseModel):
    body: str = Field(default="", max_length=MAX_BODY)
    mentions: list[uuid.UUID] = Field(default_factory=list, max_length=50)


async def _rights(db: AsyncSession, project_id: uuid.UUID, user: User) -> tuple[bool, bool]:
    role = await project_role(db, project_id, user)
    bypass = admin_bypass(user)
    can_write = is_allowed(role, Action.update_progress, is_admin=bypass)
    is_lead = bypass or role == ProjectRole.chef_projet
    return can_write, is_lead


async def _node(db: AsyncSession, project_id: uuid.UUID, node_id: uuid.UUID) -> PlanNode:
    node = await db.get(PlanNode, node_id)
    if node is None or node.project_id != project_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Tâche introuvable")
    return node


async def _comment(db: AsyncSession, project_id: uuid.UUID, comment_id: uuid.UUID) -> NodeComment:
    c = await db.get(NodeComment, comment_id)
    if c is None or c.project_id != project_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Commentaire introuvable")
    # Tâche à la corbeille : ses commentaires attendent sa restauration, sans y toucher.
    if await db.get(PlanNode, c.node_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Commentaire introuvable")
    return c


async def _names(db: AsyncSession, ids: set[uuid.UUID]) -> dict[uuid.UUID, str]:
    if not ids:
        return {}
    return dict((await db.execute(select(User.id, User.display_name).where(User.id.in_(ids)))).all())


def _att(a: CommentAttachment) -> AttachmentOut:
    return AttachmentOut(
        id=a.id, filename=a.filename, mime=a.mime, size=a.size, inline=a.mime in attachments.IMAGES.values()
    )


def _ids(raw: list) -> list[uuid.UUID]:
    out = []
    for x in raw or []:
        try:
            out.append(uuid.UUID(str(x)))
        except ValueError:
            continue
    return out


async def _outs(db: AsyncSession, rows: list[NodeComment], user: User, can_write: bool, is_lead: bool):
    ids: set[uuid.UUID] = set()
    for c in rows:
        if c.author_id:
            ids.add(c.author_id)
        ids |= set(_ids(c.mentions))
    names = await _names(db, ids)
    return [
        CommentOut(
            id=c.id,
            node_id=c.node_id,
            author=PersonRef(id=c.author_id, name=names.get(c.author_id, "?")) if c.author_id else None,
            body=c.body,
            mentions=[PersonRef(id=m, name=names[m]) for m in _ids(c.mentions) if m in names],
            created_at=c.created_at,
            edited_at=c.edited_at,
            attachments=[_att(a) for a in c.attachments],
            can_edit=can_write and c.author_id == user.id,
            can_delete=(can_write and c.author_id == user.id) or is_lead,
        )
        for c in rows
    ]


async def _check_mentions(db: AsyncSession, project_id: uuid.UUID, mentions: list[uuid.UUID]) -> list[uuid.UUID]:
    wanted = list(dict.fromkeys(mentions))
    if not wanted:
        return []
    people = await project_people(db, project_id)
    if any(m not in people for m in wanted):
        raise HTTPException(422, "On ne cite que des personnes qui ont un rôle sur l'intervention")
    return wanted


def _excerpt(text: str, n: int = 280) -> str:
    text = " ".join(text.split())
    return text if len(text) <= n else text[: n - 1] + "…"


async def _tell(
    db: AsyncSession,
    outbox: notify.Outbox,
    node: PlanNode,
    author: User,
    body: str,
    mentioned: set[uuid.UUID],
    assignees: set[uuid.UUID],
) -> None:
    project = await db.get(Project, node.project_id)
    cfg = await outbox.config(db)

    def message(event: str):
        def build(lang: str) -> notify.Message:
            if event == "mention":
                title = (
                    f"{author.display_name} vous cite sur « {node.title} »"
                    if lang == "fr"
                    else f"{author.display_name} mentioned you on “{node.title}”"
                )
            else:
                title = (
                    f"Nouveau commentaire sur « {node.title} »" if lang == "fr" else f"New comment on “{node.title}”"
                )
            who = f"{author.display_name} : " if lang == "fr" else f"{author.display_name}: "
            return notify.Message(
                event=event,
                title=title,
                body=who + _excerpt(body or ("(pièce jointe)" if lang == "fr" else "(attachment)")),
                project_id=str(project.id),
                project_code=project.code,
                project_title=project.title,
                node_id=str(node.id),
                node_title=node.title,
                link=notify.link(cfg, project.id),
            )

        return build

    if mentioned:
        await notify.emit(db, outbox, recipients=mentioned, actor_id=author.id, build=message("mention"))
    rest = assignees - mentioned
    if rest:
        await notify.emit(db, outbox, recipients=rest, actor_id=author.id, build=message("comment"))


@router.get("/{project_id}/nodes/{node_id}/comments", response_model=Thread)
async def thread(
    project_id: uuid.UUID,
    node_id: uuid.UUID,
    user: User = Depends(require(Action.view)),
    db: AsyncSession = Depends(get_db),
):
    await _node(db, project_id, node_id)
    rows = (
        (
            await db.execute(
                select(NodeComment)
                .where(NodeComment.project_id == project_id, NodeComment.node_id == node_id)
                .order_by(NodeComment.created_at)
            )
        )
        .scalars()
        .all()
    )
    can_write, is_lead = await _rights(db, project_id, user)
    people = await project_people(db, project_id)
    names = await _names(db, set(people))
    return Thread(
        items=await _outs(db, list(rows), user, can_write, is_lead),
        can_comment=can_write,
        people=sorted((PersonRef(id=i, name=n) for i, n in names.items()), key=lambda p: p.name.lower()),
        accept=[f".{e}" for e in attachments.ALLOWED],
        max_bytes=attachments.MAX_BYTES,
        max_files=attachments.MAX_PER_COMMENT,
    )


@router.get("/{project_id}/comments/counts", response_model=dict[str, int])
async def counts(project_id: uuid.UUID, _: User = Depends(require(Action.view)), db: AsyncSession = Depends(get_db)):
    """Nombre de commentaires par tâche, pour les pastilles."""
    q = (
        select(NodeComment.node_id, func.count())
        .where(NodeComment.project_id == project_id)
        .group_by(NodeComment.node_id)
    )
    return {str(nid): n for nid, n in (await db.execute(q)).all()}


@router.post("/{project_id}/nodes/{node_id}/comments", response_model=CommentOut, status_code=201)
async def add_comment(
    project_id: uuid.UUID,
    node_id: uuid.UUID,
    body: CommentIn,
    request: Request,
    background: BackgroundTasks,
    user: User = Depends(require(Action.update_progress)),
    db: AsyncSession = Depends(get_db),
):
    node = await _node(db, project_id, node_id)
    text = body.body.strip()
    count = (
        await db.execute(select(func.count()).select_from(NodeComment).where(NodeComment.node_id == node_id))
    ).scalar_one()
    if count >= MAX_COMMENTS_PER_NODE:
        raise HTTPException(422, "Trop de commentaires sur cette tâche")
    mentions = await _check_mentions(db, project_id, body.mentions)
    c = NodeComment(
        project_id=project_id,
        node_id=node_id,
        author_id=user.id,
        body=text,
        mentions=[str(m) for m in mentions],
        created_at=datetime.now(UTC),
    )
    db.add(c)
    await db.flush()
    outbox = notify.Outbox()
    await _tell(db, outbox, node, user, text, set(mentions), {a.user_id for a in node.assignees})
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action="create",
        object_type="comment",
        object_id=c.id,
        after={"node_id": str(node_id), "length": len(text), "mentions": c.mentions},
    )
    await db.commit()
    background.add_task(outbox.flush)
    await db.refresh(c)
    can_write, is_lead = await _rights(db, project_id, user)
    return (await _outs(db, [c], user, can_write, is_lead))[0]


@router.put("/{project_id}/comments/{comment_id}", response_model=CommentOut)
async def edit_comment(
    project_id: uuid.UUID,
    comment_id: uuid.UUID,
    body: CommentIn,
    request: Request,
    background: BackgroundTasks,
    user: User = Depends(require(Action.update_progress)),
    db: AsyncSession = Depends(get_db),
):
    c = await _comment(db, project_id, comment_id)
    if c.author_id != user.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Seul l'auteur modifie son commentaire")
    mentions = await _check_mentions(db, project_id, body.mentions)
    before = set(_ids(c.mentions))
    c.body = body.body.strip()
    c.mentions = [str(m) for m in mentions]
    c.edited_at = datetime.now(UTC)
    node = await db.get(PlanNode, c.node_id)
    outbox = notify.Outbox()
    # Seules les nouvelles personnes citées sont prévenues : pas de rappel à chaque correction.
    fresh = set(mentions) - before
    if fresh:
        await _tell(db, outbox, node, user, c.body, fresh, set())
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action="update",
        object_type="comment",
        object_id=c.id,
        after={"length": len(c.body), "mentions": c.mentions},
    )
    await db.commit()
    background.add_task(outbox.flush)
    await db.refresh(c)
    can_write, is_lead = await _rights(db, project_id, user)
    return (await _outs(db, [c], user, can_write, is_lead))[0]


@router.delete("/{project_id}/comments/{comment_id}", status_code=204)
async def delete_comment(
    project_id: uuid.UUID,
    comment_id: uuid.UUID,
    request: Request,
    user: User = Depends(require(Action.view)),
    db: AsyncSession = Depends(get_db),
):
    c = await _comment(db, project_id, comment_id)
    can_write, is_lead = await _rights(db, project_id, user)
    if not ((can_write and c.author_id == user.id) or is_lead):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "Seuls l'auteur et les chefs de projet suppriment un commentaire"
        )
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action="delete",
        object_type="comment",
        object_id=c.id,
        before={
            "node_id": str(c.node_id),
            "author_id": str(c.author_id) if c.author_id else None,
            "body": _excerpt(c.body, 500),
            "files": [a.filename for a in c.attachments],
        },
    )
    await db.delete(c)
    await db.commit()


async def _read_body(request: Request) -> bytes:
    length = request.headers.get("content-length")
    if length and length.isdigit() and int(length) > attachments.MAX_BYTES:
        raise HTTPException(413, "Fichier trop volumineux (10 Mo au maximum)")
    data = bytearray()
    async for chunk in request.stream():
        data += chunk
        if len(data) > attachments.MAX_BYTES:
            raise HTTPException(413, "Fichier trop volumineux (10 Mo au maximum)")
    return bytes(data)


@router.post("/{project_id}/comments/{comment_id}/attachments", response_model=AttachmentOut, status_code=201)
async def add_attachment(
    project_id: uuid.UUID,
    comment_id: uuid.UUID,
    request: Request,
    filename: str = Query(min_length=1, max_length=255),
    user: User = Depends(require(Action.update_progress)),
    db: AsyncSession = Depends(get_db),
):
    c = await _comment(db, project_id, comment_id)
    if c.author_id != user.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Seul l'auteur joint des fichiers à son commentaire")
    if len(c.attachments) >= attachments.MAX_PER_COMMENT:
        raise HTTPException(422, "5 fichiers au maximum par commentaire")
    data = await _read_body(request)
    try:
        checked = await run_in_threadpool(attachments.inspect, data, filename)
    except attachments.Refused as e:
        raise HTTPException(422, f"Fichier refusé : {e}") from None
    a = CommentAttachment(
        comment_id=c.id,
        filename=checked.filename,
        mime=checked.mime,
        size=checked.size,
        sha256=checked.sha256,
        content=data,
        created_by=user.id,
        created_at=datetime.now(UTC),
    )
    db.add(a)
    await db.flush()
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action="attach",
        object_type="comment",
        object_id=c.id,
        after={"file": a.filename, "mime": a.mime, "size": a.size, "sha256": a.sha256},
    )
    await db.commit()
    return _att(a)


async def _attachment(db: AsyncSession, project_id: uuid.UUID, attachment_id: uuid.UUID) -> CommentAttachment:
    a = await db.get(CommentAttachment, attachment_id)
    if a is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Fichier introuvable")
    await _comment(db, project_id, a.comment_id)
    return a


@router.get("/{project_id}/attachments/{attachment_id}")
async def download(
    project_id: uuid.UUID,
    attachment_id: uuid.UUID,
    inline: bool = False,
    _: User = Depends(require(Action.view)),
    db: AsyncSession = Depends(get_db),
):
    a = await _attachment(db, project_id, attachment_id)
    show = inline and a.mime in attachments.IMAGES.values()
    disposition = "inline" if show else "attachment"
    ascii_name = a.filename.encode("ascii", "replace").decode().replace("?", "_")
    return Response(
        a.content,
        media_type=a.mime,
        headers={
            "Content-Disposition": f"{disposition}; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(a.filename)}",
            # La politique CSP stricte de l'API (default-src 'none') s'applique aussi ici :
            # même ouvert directement dans un onglet, le fichier ne peut rien exécuter.
            "Cache-Control": "private, no-store",
        },
    )


@router.delete("/{project_id}/attachments/{attachment_id}", status_code=204)
async def delete_attachment(
    project_id: uuid.UUID,
    attachment_id: uuid.UUID,
    request: Request,
    user: User = Depends(require(Action.view)),
    db: AsyncSession = Depends(get_db),
):
    a = await _attachment(db, project_id, attachment_id)
    c = await db.get(NodeComment, a.comment_id)
    can_write, is_lead = await _rights(db, project_id, user)
    if not ((can_write and c.author_id == user.id) or is_lead):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Seuls l'auteur et les chefs de projet retirent un fichier")
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action="detach",
        object_type="comment",
        object_id=c.id,
        before={"file": a.filename, "sha256": a.sha256},
    )
    await db.delete(a)
    await db.commit()
