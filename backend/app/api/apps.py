import hashlib
import hmac
import secrets

from fastapi import APIRouter
from sqlalchemy import func, select

from app.config import settings
from app.core.errors import NotFound
from app.core.security import DB, CurrentUser, new_secret
from app.models import Application, Grant
from app.schemas import AppIn, AppOut, AppSecret

router = APIRouter(prefix="/apps", tags=["applications"])


def webhook_secret(client_id: str) -> str:
    return hmac.new(settings.secret_key.encode(), f"webhook:{client_id}".encode(), hashlib.sha256).hexdigest()


@router.get("")
def my_apps(db: DB, user: CurrentUser) -> list[dict]:
    """The developer's applications. They see how many people consented, never who."""
    counts = {
        app_id: count
        for app_id, count in db.execute(
            select(Grant.application_id, func.count())
            .where(Grant.status == "active")
            .group_by(Grant.application_id)
        )
    }
    apps = db.scalars(
        select(Application).where(Application.owner_id == user.id).order_by(Application.created_at)
    )
    return [AppOut.model_validate(a).model_dump() | {"active_consents": counts.get(a.id, 0)} for a in apps]


@router.post("", status_code=201)
def register(body: AppIn, db: DB, user: CurrentUser) -> AppSecret:
    """The secrets are in this response only. New applications start unverified."""
    secret, digest = new_secret("dps")
    app = Application(
        owner_id=user.id, client_id=f"app_{secrets.token_hex(8)}", secret_hash=digest, **body.model_dump()
    )
    db.add(app)
    db.commit()
    return _with_secrets(app, secret)


@router.put("/{app_id}")
def update(app_id: str, body: AppIn, db: DB, user: CurrentUser) -> AppOut:
    """A new name or return address needs a new check, since people trusted the old one."""
    app = _mine(db, user, app_id)
    if body.name != app.name or set(body.redirect_uris) != set(app.redirect_uris):
        app.verified = False
    for field, value in body.model_dump().items():
        setattr(app, field, value)
    db.commit()
    return app


@router.post("/{app_id}/rotate-secret")
def rotate(app_id: str, db: DB, user: CurrentUser) -> AppSecret:
    app = _mine(db, user, app_id)
    secret, app.secret_hash = new_secret("dps")
    db.commit()
    return _with_secrets(app, secret)


def _mine(db, user, app_id: str) -> Application:
    app = db.get(Application, app_id)
    if app is None or app.owner_id != user.id:
        raise NotFound("Application not found.")
    return app


def _with_secrets(app: Application, secret: str) -> AppSecret:
    return AppSecret(
        **AppOut.model_validate(app).model_dump(),
        client_secret=secret,
        webhook_secret=webhook_secret(app.client_id),
    )
