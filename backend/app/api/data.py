from typing import Annotated

from fastapi import APIRouter, Body, Depends, Request

from app import consent, vault
from app.api.oauth import decode_access_token
from app.audit import lock_chain, record
from app.catalog import RESOURCES
from app.core.cache import rate_limit
from app.core.errors import Forbidden, Unauthorized, Unprocessable
from app.core.realtime import hub
from app.core.security import DB, CurrentUser, bearer_token
from app.schemas import Resource

router = APIRouter()
MAX_VALUE = 5_000


@router.get("/catalog", tags=["vault"])
def catalog() -> dict:
    return RESOURCES


# --- applications, with an access token ----------------------------------------------------------


def _token_grant(request: Request) -> str:
    claims = decode_access_token(bearer_token(request) or "")
    if claims is None:
        raise Unauthorized("The access token is not valid.", code="invalid_token")
    if consent.is_marked_revoked(claims["gid"]):
        raise Forbidden("The consent was revoked.", code="consent_required")
    rate_limit(f"data:{claims['gid']}", 300)
    return claims["gid"]


GrantId = Annotated[str, Depends(_token_grant)]


def _decide(db, grant_id: str, resource: str, action: str, request: Request):
    grant, decision = consent.check_access(db, grant_id, resource, action, request.client.host)
    if not decision.allowed:
        db.commit()  # a refused attempt is recorded as well
        hub.publish(
            f"user:{grant.user_id}", {"type": "denied", "app": grant.application.name, "resource": resource}
        )
        raise Forbidden(decision.reason, code="consent_required")
    return grant, decision


@router.get("/data/{resource}", tags=["data access"])
def read_data(resource: Resource, request: Request, db: DB, grant_id: GrantId) -> dict:
    """Read one kind of data. Consent is checked at this moment, whatever the token says."""
    grant, decision = _decide(db, grant_id, resource, "read", request)
    data = consent.visible(vault.read(db, grant.user_id, resource), resource, decision.fields)
    db.commit()
    hub.publish(
        f"user:{grant.user_id}", {"type": "access", "app": grant.application.name, "resource": resource}
    )
    return {"resource": resource, "data": data, "purpose": grant.purpose}


@router.patch("/data/{resource}", tags=["data access"])
def write_data(
    resource: Resource, body: Annotated[dict, Body()], request: Request, db: DB, grant_id: GrantId
) -> dict:
    """Change some fields. A field outside the consent fails the whole request."""
    _check_values(resource, body)
    grant, decision = _decide(db, grant_id, resource, "write", request)
    if outside := set(body) - set(consent.visible(body, resource, decision.fields)):
        db.rollback()
        raise Forbidden(f"No consent to write: {', '.join(sorted(outside))}.", code="consent_required")
    data = vault.read(db, grant.user_id, resource) | body
    vault.write(db, grant.user_id, resource, data)
    db.commit()
    hub.publish(
        f"user:{grant.user_id}", {"type": "access", "app": grant.application.name, "resource": resource}
    )
    return {"resource": resource, "data": consent.visible(data, resource, decision.fields)}


# --- the person themselves ------------------------------------------------------------------------


@router.get("/vault", tags=["vault"])
def my_vault(db: DB, user: CurrentUser) -> dict:
    return {resource: vault.read(db, user.id, resource) for resource in RESOURCES}


@router.put("/vault/{resource}", tags=["vault"])
def save(resource: Resource, body: Annotated[dict, Body()], db: DB, user: CurrentUser) -> dict:
    _check_values(resource, body)
    head = lock_chain(db, user.id)
    vault.write(db, user.id, resource, body)
    record(db, head, "vault", "you", resource=resource, change="saved", fields=sorted(body))
    db.commit()
    return body


@router.delete("/vault", status_code=204, tags=["vault"])
def erase(db: DB, user: CurrentUser) -> None:
    """Delete all stored data and its key. Consents and the activity record stay."""
    head = lock_chain(db, user.id)
    vault.erase(db, user.id)
    record(db, head, "vault", "you", change="erased")
    db.commit()


def _check_values(resource: str, body: dict) -> None:
    unknown = set(body) - set(RESOURCES[resource]["fields"])
    if unknown:
        raise Unprocessable(f"Unknown fields: {', '.join(sorted(unknown))}.")
    for name, value in body.items():
        if not isinstance(value, str) or len(value) > MAX_VALUE:
            raise Unprocessable(f"'{name}' must be text of at most {MAX_VALUE} characters.")
