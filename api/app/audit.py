from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from .models import AuditLog


async def record(
    db: AsyncSession,
    *,
    user_id,
    ip: str | None,
    action: str,
    object_type: str,
    object_id: Any = None,
    before: dict | None = None,
    after: dict | None = None,
) -> None:
    db.add(
        AuditLog(
            user_id=user_id,
            ip=ip,
            action=action,
            object_type=object_type,
            object_id=str(object_id) if object_id is not None else None,
            before=before,
            after=after,
        )
    )
