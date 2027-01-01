import hashlib
import hmac
import ipaddress
import json
import logging
import socket

import httpx
from sqlalchemy import select

from app.config import settings
from app.core.db import SessionLocal, session_scope, utcnow
from app.core.tasks import celery_app
from app.models import Grant

log = logging.getLogger(__name__)
celery_app.conf.beat_schedule = {"expire-grants": {"task": "expire_grants", "schedule": 3600}}


@celery_app.task(name="send_revocation", autoretry_for=(httpx.HTTPError,), retry_backoff=True, max_retries=8)
def send_revocation(grant_id: str) -> None:
    """Tell the application that it has to delete its copies. Access has already ended."""
    from app.api.apps import webhook_secret

    with session_scope() as db:
        grant = db.get(Grant, grant_id)
        if grant is None or not grant.application.webhook_url:
            return
        url, secret = grant.application.webhook_url, webhook_secret(grant.application.client_id)
        event = {"event": "consent.ended", "subject": grant.user_id, "status": grant.status,
                 "ended_at": grant.ended_at.isoformat()}  # fmt: skip
    body = json.dumps(event, separators=(",", ":")).encode()
    signature = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    headers = {"Content-Type": "application/json", "X-DataPact-Signature": signature}
    target = pinned(url)
    if target is None:
        log.warning("webhook address refused", extra={"grant_id": grant_id})
        return
    address, host = target
    headers["Host"] = httpx.URL(url).netloc.decode()
    with httpx.Client(timeout=10, follow_redirects=False, trust_env=False) as http:
        http.post(
            httpx.URL(url).copy_with(host=address),
            content=body,
            headers=headers,
            extensions={"sni_hostname": host},
        ).raise_for_status()


def pinned(url: str) -> tuple[str, str] | None:
    """Resolve once and connect to that address, so the URL cannot point into our own network."""
    parsed = httpx.URL(url)
    try:
        infos = socket.getaddrinfo(parsed.host, parsed.port, type=socket.SOCK_STREAM)
    except (socket.gaierror, UnicodeError):
        return None
    infos.sort(key=lambda info: info[0] != socket.AF_INET)
    address = ipaddress.ip_address(infos[0][4][0])
    if not address.is_global and not settings.allow_private_webhooks:
        return None
    return str(address), parsed.host


@celery_app.task(name="expire_grants")
def expire_grants() -> int:
    """Expired grants already fail every check. This records the end and tells the application."""
    from app.consent import end

    with SessionLocal() as db:
        due = db.execute(
            select(Grant.user_id, Grant.id).where(Grant.status == "active", Grant.expires_at <= utcnow())
        ).all()
    for user_id, grant_id in due:
        with SessionLocal() as db:
            end(db, user_id, grant_id, status="expired", actor="DataPact", reason="Reached its end date")
    return len(due)
