from typing import Annotated

from fastapi import APIRouter, Query, WebSocket
from sqlalchemy import func, select

from app import audit, consent
from app.core.db import utcnow
from app.core.errors import NotFound
from app.core.realtime import hub
from app.core.security import DB, CurrentUser, websocket_user
from app.models import AuditEvent, Grant
from app.schemas import EventOut, GrantOut

router = APIRouter()


@router.get("/grants", tags=["consents"])
def my_grants(db: DB, user: CurrentUser) -> list[dict]:
    """All consents, active first, each with how often it was used today."""
    now = utcnow()
    rows = db.scalars(
        select(Grant)
        .where(Grant.user_id == user.id)
        .order_by(Grant.status != "active", Grant.created_at.desc())
    ).all()
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    counts = {
        grant_id: count
        for grant_id, count in db.execute(
            select(AuditEvent.grant_id, func.count())
            .where(AuditEvent.user_id == user.id, AuditEvent.kind == "access", AuditEvent.ts >= midnight)
            .group_by(AuditEvent.grant_id)
        )
    }
    result = []
    for g in rows:
        item = GrantOut.model_validate(g).model_dump()
        if g.status == "active" and g.expires_at and g.expires_at <= now:
            item["status"] = "expired"  # the hourly sweep has not reached it yet
        result.append(item | {"used_today": counts.get(g.id, 0)})
    return result


@router.post("/grants/{grant_id}/revoke", tags=["consents"])
def revoke(grant_id: str, db: DB, user: CurrentUser) -> GrantOut:
    """End a consent. Tokens that were already handed out stop working with this response."""
    return consent.end(db, user.id, grant_id)


@router.get("/activity", tags=["activity"])
def activity(
    db: DB,
    user: CurrentUser,
    grant_id: str | None = None,
    before: Annotated[int | None, Query(description="Return events with a lower seq")] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[EventOut]:
    query = select(AuditEvent).where(AuditEvent.user_id == user.id)
    if grant_id:
        query = query.where(AuditEvent.grant_id == grant_id)
    if before:
        query = query.where(AuditEvent.seq < before)
    return db.scalars(query.order_by(AuditEvent.seq.desc()).limit(limit)).all()


@router.get("/activity/verify", tags=["activity"])
def verify(db: DB, user: CurrentUser) -> dict:
    """Recompute the hash chain over the person's whole history."""
    return audit.verify(db, user.id)


@router.get("/grants/{grant_id}", tags=["consents"])
def get_grant(grant_id: str, db: DB, user: CurrentUser) -> GrantOut:
    grant = db.get(Grant, grant_id)
    if grant is None or grant.user_id != user.id:
        raise NotFound("Consent not found.")
    return grant


@router.websocket("/ws")
async def live(ws: WebSocket) -> None:
    user = websocket_user(ws)
    if user is None:
        await ws.close(code=4401)
        return
    await hub.serve(ws, [f"user:{user.id}"])
