"""Granting, using and ending consent.

Lock order is always the person's audit chain first, then the grant. Access and revocation take the
same lock, so once a revocation has returned, no later access can succeed.
"""

from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.audit import lock_chain, record
from app.catalog import RESOURCES
from app.config import settings
from app.core.cache import cache_get, cache_set
from app.core.db import utcnow
from app.core.errors import Forbidden, NotFound
from app.core.realtime import hub
from app.core.tasks import enqueue
from app.models import Application, AuditEvent, Grant, Policy, User
from app.policy import Access, Decision, decide


def give(
    db: Session, user: User, app: Application, permissions: dict, purpose: str, limits: dict, days: int | None
) -> Grant:
    """Create a grant and end the earlier one with the same application. Does not commit."""
    head = lock_chain(db, user.id)
    for old in db.scalars(
        select(Grant).where(
            Grant.user_id == user.id, Grant.application_id == app.id, Grant.status == "active"
        )
    ):
        _end(db, head, old, "revoked", actor="you", reason="Replaced by a new consent")
    now = utcnow()
    grant = Grant(
        user_id=user.id,
        application_id=app.id,
        purpose=purpose,
        permissions=permissions,
        limits=limits,
        expires_at=now + timedelta(days=days) if days else None,
        created_at=now,
    )
    db.add(grant)
    db.flush()
    record(
        db, head, "granted", "you", grant_id=grant.id, app=app.name, permissions=permissions, purpose=purpose
    )
    return grant


def _end(db: Session, head, grant: Grant, status: str, actor: str, reason: str) -> None:
    grant.status, grant.ended_at = status, utcnow()
    record(db, head, status, actor, grant_id=grant.id, app=grant.application.name, reason=reason)


def end(db: Session, user_id: str, grant_id: str, *, status="revoked", actor="you", reason="") -> Grant:
    """End a grant for good and tell everyone who needs to know. Commits."""
    from app.tasks import send_revocation

    head = lock_chain(db, user_id)
    grant = db.scalar(
        select(Grant)
        .where(Grant.id == grant_id, Grant.user_id == user_id)
        .with_for_update(of=Grant)
        .execution_options(populate_existing=True)
    )
    if grant is None:
        raise NotFound("Consent not found.")
    if grant.status == "active":
        _end(db, head, grant, status, actor, reason or "Revoked by you")
        db.commit()
        mark_revoked(grant.id)
        hub.publish(f"user:{user_id}", {"type": "grant", "id": grant.id, "status": status})
        enqueue(send_revocation, grant.id)
    else:
        db.commit()
    return grant


def mark_revoked(grant_id: str) -> None:
    """A tombstone that outlives every access token of the grant.

    Only endings are cached, never "still active". A cached "active" could be written by a slow
    reader just after a revocation, and would keep the door open. The database always has the last
    word, and the tombstone only lets other services refuse a token without asking it.
    """
    cache_set(f"revoked:{grant_id}", True, ttl=settings.access_token_seconds + 60)


def is_marked_revoked(grant_id: str) -> bool:
    return bool(cache_get(f"revoked:{grant_id}"))


def check_access(db: Session, grant_id: str, resource: str, action: str, ip: str) -> tuple[Grant, Decision]:
    """Decide and record one access. The caller commits after it has used the decision."""
    found = db.execute(select(Grant.user_id).where(Grant.id == grant_id)).scalar()
    if found is None:
        raise Forbidden("The consent no longer exists.", code="consent_required")
    head = lock_chain(db, found)
    grant = db.scalar(select(Grant).where(Grant.id == grant_id).execution_options(populate_existing=True))
    app = grant.application
    policies = db.scalars(select(Policy).where(Policy.enabled).order_by(Policy.name)).all()
    now = utcnow()
    access = Access(
        resource=resource,
        action=action,
        now=now,
        ip=ip,
        app={
            "name": app.name,
            "verified": app.verified,
            "suspended": app.suspended,
            "created_at": app.created_at,
        },
        grant=grant_facts(grant),
        reads_today=uses_today(db, grant.id, now),
    )
    decision = decide(access, [policy_facts(p) for p in policies])
    record(
        db, head, "access" if decision.allowed else "denied", app.name,
        grant_id=grant.id, resource=resource, action=action, reason=decision.reason, fields=decision.fields, ip=ip,
    )  # fmt: skip
    if decision.allowed:
        grant.last_used_at = now
    return grant, decision


def uses_today(db: Session, grant_id: str, now) -> int:
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    return db.scalar(
        select(func.count())
        .select_from(AuditEvent)
        .where(AuditEvent.grant_id == grant_id, AuditEvent.kind == "access", AuditEvent.ts >= midnight)
    )


def grant_facts(g: Grant) -> dict:
    return {
        "status": g.status,
        "purpose": g.purpose,
        "permissions": g.permissions,
        "limits": g.limits,
        "expires_at": g.expires_at,
        "created_at": g.created_at,
    }


def policy_facts(p: Policy) -> dict:
    return {
        "name": p.name,
        "explanation": p.explanation,
        "resources": p.resources,
        "actions": p.actions,
        "when": p.when,
    }


def visible(data: dict, resource: str, fields: list[str] | None) -> dict:
    allowed = RESOURCES[resource]["fields"] if fields is None else fields
    return {k: v for k, v in data.items() if k in allowed}
