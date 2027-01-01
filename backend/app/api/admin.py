from fastapi import APIRouter
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app import audit, consent
from app.core.db import utcnow
from app.core.errors import Conflict, NotFound, Unprocessable
from app.core.security import DB
from app.models import Application, AuditHead, Grant, Policy
from app.policy import ATTRIBUTES, OPERATORS, Access, check_condition, decide
from app.rbac import AppModerator, AppReader, AuditVerifier, PolicyReader, PolicyWriter
from app.schemas import AppOut, ModerateIn, PolicyIn, PolicyOut, SimulateIn

router = APIRouter(prefix="/admin", tags=["administration"])


@router.get("/apps")
def all_apps(db: DB, _: AppReader) -> list[AppOut]:
    return db.scalars(select(Application).order_by(Application.created_at.desc())).all()


@router.patch("/apps/{app_id}")
def moderate(app_id: str, body: ModerateIn, db: DB, _: AppModerator) -> AppOut:
    """Verify or suspend. A suspended application loses access at once, and keeps its consents."""
    app = db.get(Application, app_id)
    if app is None:
        raise NotFound("Application not found.")
    for field, value in body.model_dump(exclude_none=True).items():
        setattr(app, field, value)
    db.commit()
    return app


@router.get("/policies")
def policies(db: DB, _: PolicyReader) -> dict:
    return {
        "attributes": sorted(ATTRIBUTES),
        "operators": sorted(OPERATORS),
        "policies": [PolicyOut.model_validate(p) for p in db.scalars(select(Policy).order_by(Policy.name))],
    }


@router.post("/policies", status_code=201)
def add_policy(body: PolicyIn, db: DB, _: PolicyWriter) -> PolicyOut:
    policy = Policy()
    db.add(policy)
    return _save(db, policy, body)


@router.put("/policies/{policy_id}")
def change_policy(policy_id: str, body: PolicyIn, db: DB, _: PolicyWriter) -> PolicyOut:
    policy = db.get(Policy, policy_id)
    if policy is None:
        raise NotFound("Policy not found.")
    return _save(db, policy, body)


def _save(db, policy: Policy, body: PolicyIn) -> Policy:
    for condition in body.when:
        if problem := check_condition(condition.model_dump()):
            db.rollback()
            raise Unprocessable(problem)
    for field, value in body.model_dump().items():
        setattr(policy, field, value)
    try:
        db.commit()
    except IntegrityError as exc:
        raise Conflict("A policy with this name already exists.") from exc
    return policy


@router.delete("/policies/{policy_id}", status_code=204)
def delete_policy(policy_id: str, db: DB, _: PolicyWriter) -> None:
    policy = db.get(Policy, policy_id)
    if policy is None:
        raise NotFound("Policy not found.")
    db.delete(policy)
    db.commit()


@router.post("/policies/simulate")
def simulate(body: SimulateIn, db: DB, _: PolicyReader) -> dict:
    """Run the engine for an existing consent without touching data. Shows each step."""
    grant = db.get(Grant, body.grant_id)
    if grant is None:
        raise NotFound("Consent not found.")
    now, app = body.at or utcnow(), grant.application
    result = decide(
        Access(
            resource=body.resource,
            action=body.action,
            now=now if now.tzinfo else now.replace(tzinfo=utcnow().tzinfo),
            ip=body.ip,
            app={
                "name": app.name,
                "verified": app.verified,
                "suspended": app.suspended,
                "created_at": app.created_at,
            },
            grant=consent.grant_facts(grant),
            reads_today=consent.uses_today(db, grant.id, utcnow()),
        ),
        [
            consent.policy_facts(p)
            for p in db.scalars(select(Policy).where(Policy.enabled).order_by(Policy.name))
        ],
    )
    return {"allowed": result.allowed, "reason": result.reason, "trace": result.trace}


@router.get("/audit/verify")
def verify_all(db: DB, _: AuditVerifier) -> dict:
    """Check every chain. Staff learn whether records are intact, not what is in them."""
    broken, total = [], 0
    for user_id in db.scalars(select(AuditHead.user_id)).all():
        total += 1
        result = audit.verify(db, user_id)
        if not result["intact"]:
            broken.append({"user_id": user_id, "broken_at": result["broken_at"]})
    return {"chains": total, "broken": broken}
