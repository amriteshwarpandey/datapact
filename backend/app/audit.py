"""A tamper-evident record of everything that happens to a person's data."""

import hashlib
import json
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.orm import Session

from app.core.db import utcnow
from app.models import AuditEvent, AuditHead

GENESIS = "0" * 64


def lock_chain(db: Session, user_id: str) -> AuditHead:
    """Serialise everything about one person. Take this lock before any other row lock."""
    insert = postgresql.insert if db.get_bind().dialect.name == "postgresql" else sqlite.insert
    db.execute(insert(AuditHead).values(user_id=user_id, seq=0, hash=GENESIS).on_conflict_do_nothing())
    return db.scalar(
        select(AuditHead)
        .where(AuditHead.user_id == user_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )


def record(
    db: Session,
    head: AuditHead,
    kind: str,
    actor: str,
    *,
    grant_id: str | None = None,
    resource: str | None = None,
    **detail,
) -> AuditEvent:
    event = AuditEvent(
        user_id=head.user_id,
        seq=head.seq + 1,
        ts=utcnow(),
        kind=kind,
        actor=actor,
        grant_id=grant_id,
        resource=resource,
        detail=detail,
    )
    event.hash = link(head.hash, event)
    head.seq, head.hash = event.seq, event.hash
    db.add(event)
    db.flush()
    return event


def link(previous: str, e: AuditEvent) -> str:
    content = [previous, e.user_id, e.seq, _ts(e.ts), e.kind, e.actor, e.grant_id, e.resource, e.detail]
    return hashlib.sha256(json.dumps(content, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _ts(ts: datetime) -> str:
    return ts.isoformat(timespec="microseconds")


def verify(db: Session, user_id: str) -> dict:
    """Recompute the chain from the start. Reports the first event that does not fit."""
    previous, expected = GENESIS, 1
    rows = db.scalars(
        select(AuditEvent)
        .where(AuditEvent.user_id == user_id)
        .order_by(AuditEvent.seq)
        .execution_options(yield_per=500)
    )
    for event in rows:
        if event.seq != expected or link(previous, event) != event.hash:
            return {"intact": False, "events": expected - 1, "broken_at": expected}
        previous, expected = event.hash, expected + 1
    head = db.get(AuditHead, user_id)
    if head and (head.seq != expected - 1 or head.hash != previous):  # the end was cut off
        return {"intact": False, "events": expected - 1, "broken_at": expected}
    return {"intact": True, "events": expected - 1, "broken_at": None}
