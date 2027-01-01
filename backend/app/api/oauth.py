"""OAuth 2.0 authorization code flow with mandatory PKCE, refresh rotation, introspection (RFC 7662)
and revocation (RFC 7009)."""

import base64
import hashlib
import hmac
from datetime import timedelta
from typing import Annotated
from urllib.parse import unquote_plus, urlencode, urlsplit, urlunsplit

import jwt
from fastapi import APIRouter, Depends, Form, Query, Request
from fastapi.responses import JSONResponse, RedirectResponse
from sqlalchemy import select

from app import consent
from app.audit import lock_chain, record
from app.catalog import RESOURCES, format_scope, parse_scope
from app.config import settings
from app.core.cache import rate_limit
from app.core.db import new_id, utcnow
from app.core.errors import NotFound, Unprocessable
from app.core.security import DB, CurrentUser, hash_secret, new_secret
from app.models import Application, AuthorizationCode, Grant, RefreshToken
from app.schemas import AuthorizeParams, DecisionIn

router = APIRouter(prefix="/oauth", tags=["oauth"])
public = APIRouter(tags=["oauth"])
DATA_AUDIENCE = "datapact-data"


class OAuthError(Exception):
    """Errors in the shape RFC 6749 requires, which differs from the rest of the API."""

    def __init__(self, error: str, description: str, status: int = 400):
        self.error, self.description, self.status = error, description, status


async def oauth_error_handler(_: Request, exc: OAuthError) -> JSONResponse:
    headers = {"Cache-Control": "no-store"}
    if exc.status == 401:
        headers["WWW-Authenticate"] = "Basic"
    return JSONResponse(
        {"error": exc.error, "error_description": exc.description}, status_code=exc.status, headers=headers
    )


@public.get("/.well-known/oauth-authorization-server")
def metadata() -> dict:
    base = settings.public_url
    return {
        "issuer": base,
        "authorization_endpoint": f"{base}/oauth/authorize",
        "token_endpoint": f"{base}/api/v1/oauth/token",
        "introspection_endpoint": f"{base}/api/v1/oauth/introspect",
        "revocation_endpoint": f"{base}/api/v1/oauth/revoke",
        "response_types_supported": ["code"],
        "grant_types_supported": ["authorization_code", "refresh_token"],
        "code_challenge_methods_supported": ["S256"],
        "token_endpoint_auth_methods_supported": ["client_secret_basic", "client_secret_post"],
        "scopes_supported": [f"{r}:{a}" for r in RESOURCES for a in ("read", "write")],
    }


@public.get("/oauth/authorize")
def authorize(request: Request) -> RedirectResponse:
    """Where applications send people. The consent page checks the request and shows it."""
    return RedirectResponse(f"{settings.web_url}/consent?{request.url.query}", status_code=302)


def _checked_request(db, params: AuthorizeParams) -> tuple[Application, dict[str, list[str]]]:
    """Until client and redirect address are verified, errors are shown here and never redirected:
    an unchecked redirect would hand people to any address in a crafted link."""
    app = db.scalar(select(Application).where(Application.client_id == params.client_id))
    if app is None or app.suspended:
        raise NotFound("This application does not exist or is suspended.")
    if params.redirect_uri not in app.redirect_uris:
        raise Unprocessable("The return address is not registered for this application.", code="bad_redirect")
    try:
        return app, parse_scope(params.scope)
    except ValueError as exc:
        raise Unprocessable(f"Unknown permission '{exc}'.", code="bad_scope") from exc


@router.get("/request")
def describe_request(params: Annotated[AuthorizeParams, Query()], db: DB, user: CurrentUser) -> dict:
    """What the consent page shows."""
    app, wanted = _checked_request(db, params)
    current = db.scalar(
        select(Grant).where(
            Grant.user_id == user.id, Grant.application_id == app.id, Grant.status == "active"
        )
    )
    return {
        "application": {
            "name": app.name,
            "description": app.description,
            "website": app.website,
            "verified": app.verified,
        },
        "purpose": params.purpose,
        "returns_to": urlsplit(params.redirect_uri).netloc,
        "requested": [
            {
                "resource": r,
                "label": RESOURCES[r]["label"],
                "fields": RESOURCES[r]["fields"],
                "actions": actions,
            }
            for r, actions in wanted.items()
        ],
        "replaces": {"permissions": current.permissions} if current else None,
    }


@router.post("/decision")
def decision(body: DecisionIn, db: DB, user: CurrentUser) -> dict:
    """Record the person's answer and return the address to continue to."""
    app, wanted = _checked_request(db, body)
    if not body.approve:
        return {"redirect_to": _with_query(body.redirect_uri, error="access_denied", state=body.state)}
    if not body.permissions:
        raise Unprocessable("Choose at least one kind of data, or refuse.")
    for resource, permission in body.permissions.items():
        if not set(permission.actions) <= set(wanted.get(resource, [])):
            raise Unprocessable("You cannot grant more than the application asked for.")
    grant = consent.give(
        db,
        user,
        app,
        {r: p.model_dump() for r, p in body.permissions.items()},
        body.purpose,
        body.limits.model_dump(exclude_none=True),
        body.expires_in_days,
    )
    code, digest = new_secret("code")
    db.add(
        AuthorizationCode(
            code_hash=digest,
            grant_id=grant.id,
            redirect_uri=body.redirect_uri,
            challenge=body.code_challenge,
            expires_at=utcnow() + timedelta(seconds=settings.code_seconds),
        )
    )
    db.commit()
    return {"redirect_to": _with_query(body.redirect_uri, code=code, state=body.state)}


def _with_query(uri: str, **values: str) -> str:
    parts = urlsplit(uri)
    extra = urlencode({k: v for k, v in values.items() if v})
    return urlunsplit(parts._replace(query=f"{parts.query}&{extra}" if parts.query else extra))


def client_app(
    request: Request,
    db: DB,
    client_id: Annotated[str | None, Form()] = None,
    client_secret: Annotated[str | None, Form()] = None,
) -> Application:
    scheme, _, value = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() == "basic":
        try:
            name, _, secret = base64.b64decode(value, validate=True).decode().partition(":")
        except (ValueError, UnicodeDecodeError) as exc:
            raise OAuthError("invalid_client", "Malformed credentials.", 401) from exc
        client_id, client_secret = unquote_plus(name), unquote_plus(secret)
    rate_limit(f"token:{(client_id or request.client.host)[:60]}", 120)
    app = db.scalar(select(Application).where(Application.client_id == (client_id or "")))
    if app is None or not hmac.compare_digest(app.secret_hash, hash_secret(client_secret or "")):
        raise OAuthError("invalid_client", "Client authentication failed.", 401)
    if app.suspended:
        raise OAuthError("invalid_client", "The application is suspended.", 401)
    return app


Client = Annotated[Application, Depends(client_app)]


@router.post("/token")
def token(
    db: DB,
    app: Client,
    grant_type: Annotated[str, Form()],
    code: Annotated[str | None, Form()] = None,
    redirect_uri: Annotated[str | None, Form()] = None,
    code_verifier: Annotated[str | None, Form()] = None,
    refresh_token: Annotated[str | None, Form()] = None,
) -> JSONResponse:
    if grant_type == "authorization_code":
        return _from_code(db, app, code or "", redirect_uri or "", code_verifier or "")
    if grant_type == "refresh_token":
        return _from_refresh(db, app, refresh_token or "")
    raise OAuthError("unsupported_grant_type", "Use authorization_code or refresh_token.")


def _from_code(db, app: Application, code: str, redirect_uri: str, verifier: str) -> JSONResponse:
    row = db.scalar(
        select(AuthorizationCode).where(AuthorizationCode.code_hash == hash_secret(code)).with_for_update()
    )
    grant = db.get(Grant, row.grant_id) if row else None
    if row is None or grant.application_id != app.id:
        raise OAuthError("invalid_grant", "The code is not valid.")
    if row.used_at:
        _reused(db, grant, "An authorization code was used twice")
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    if row.expires_at <= utcnow():
        raise OAuthError("invalid_grant", "The code has expired.")
    if row.redirect_uri != redirect_uri or not hmac.compare_digest(row.challenge, challenge):
        raise OAuthError("invalid_grant", "The redirect address or code verifier does not match.")
    row.used_at = utcnow()
    return _issue(db, grant)


def _from_refresh(db, app: Application, value: str) -> JSONResponse:
    row = db.scalar(
        select(RefreshToken).where(RefreshToken.token_hash == hash_secret(value)).with_for_update()
    )
    grant = db.get(Grant, row.grant_id) if row else None
    if row is None or grant.application_id != app.id or row.expires_at <= utcnow():
        raise OAuthError("invalid_grant", "The refresh token is not valid.")
    if row.used_at:
        _reused(db, grant, "A refresh token was used twice")
    row.used_at = utcnow()
    return _issue(db, grant)


def _reused(db, grant: Grant, reason: str) -> None:
    """Two parties hold the same single-use secret, so one of them stole it. Neither keeps access."""
    db.rollback()  # let go of the token row: the audit chain must be locked first
    was_active = db.get(Grant, grant.id).status == "active"
    if was_active:
        head = lock_chain(db, grant.user_id)
        record(db, head, "token_reuse", "DataPact", grant_id=grant.id, reason=reason)
        db.commit()
        consent.end(db, grant.user_id, grant.id, actor="DataPact", reason=reason)
    raise OAuthError("invalid_grant", "This was already used. The consent has been revoked.")


def _issue(db, grant: Grant) -> JSONResponse:
    now = utcnow()
    if grant.status != "active" or (grant.expires_at and grant.expires_at <= now):
        raise OAuthError("invalid_grant", "The consent is no longer active.")
    expires = now + timedelta(seconds=settings.access_token_seconds)
    scope = format_scope(grant.permissions)
    claims = {
        "iss": settings.public_url,
        "aud": DATA_AUDIENCE,
        "sub": grant.user_id,
        "client_id": grant.application.client_id,
        "gid": grant.id,
        "scope": scope,
        "jti": new_id(),
        "iat": now,
        "exp": min(expires, grant.expires_at) if grant.expires_at else expires,
    }
    refresh, digest = new_secret("rt")
    db.add(
        RefreshToken(
            token_hash=digest, grant_id=grant.id, expires_at=now + timedelta(days=settings.refresh_token_days)
        )
    )
    db.commit()
    return JSONResponse(
        {
            "access_token": jwt.encode(
                claims, settings.secret_key, algorithm="HS256", headers={"typ": "at+jwt"}
            ),
            "token_type": "Bearer",
            "expires_in": settings.access_token_seconds,
            "refresh_token": refresh,
            "scope": scope,
        },
        headers={"Cache-Control": "no-store"},
    )


def decode_access_token(value: str) -> dict | None:
    try:
        return jwt.decode(
            value,
            settings.secret_key,
            algorithms=["HS256"],
            audience=DATA_AUDIENCE,
            issuer=settings.public_url,
            options={"require": ["exp", "sub", "gid", "client_id"]},
        )
    except jwt.PyJWTError:
        return None


@router.post("/introspect")
def introspect(db: DB, app: Client, token: Annotated[str, Form()]) -> dict:
    """Tells an application whether its token still works right now."""
    claims = decode_access_token(token)
    if claims is None or claims["client_id"] != app.client_id or consent.is_marked_revoked(claims["gid"]):
        return {"active": False}
    grant = db.get(Grant, claims["gid"])
    if grant is None or grant.status != "active" or (grant.expires_at and grant.expires_at <= utcnow()):
        return {"active": False}
    return {"active": True, **{k: claims[k] for k in ("sub", "client_id", "scope", "exp", "iat", "jti")}}


@router.post("/revoke")
def revoke(db: DB, app: Client, token: Annotated[str, Form()]) -> dict:
    """An application gives up its access. Unknown tokens also succeed, as RFC 7009 asks."""
    claims = decode_access_token(token)
    grant_id = claims["gid"] if claims else None
    if grant_id is None:
        grant_id = db.scalar(
            select(RefreshToken.grant_id).where(RefreshToken.token_hash == hash_secret(token))
        )
    grant = db.get(Grant, grant_id) if grant_id else None
    if grant and grant.application_id == app.id:
        consent.end(db, grant.user_id, grant.id, actor=app.name, reason="Given up by the application")
    return {}
