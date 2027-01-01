"""Encrypted storage of personal data: one key per person, wrapped by the master key."""

import base64
import json
import os

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.config import settings
from app.models import VaultItem, VaultKey

_master = AESGCM(base64.b64decode(settings.vault_key))


def _seal(cipher: AESGCM, data: bytes, context: str) -> bytes:
    nonce = os.urandom(12)
    return nonce + cipher.encrypt(nonce, data, context.encode())


def _open(cipher: AESGCM, sealed: bytes, context: str) -> bytes:
    """The context is authenticated, so a row copied to another person or resource fails here."""
    return cipher.decrypt(sealed[:12], sealed[12:], context.encode())


def _cipher(db: Session, user_id: str, create: bool = False) -> AESGCM | None:
    row = db.get(VaultKey, user_id)
    if row is None:
        if not create:
            return None
        key = AESGCM.generate_key(256)
        db.add(VaultKey(user_id=user_id, wrapped=_seal(_master, key, f"key:{user_id}")))
        db.flush()
        return AESGCM(key)
    return AESGCM(_open(_master, row.wrapped, f"key:{user_id}"))


def read(db: Session, user_id: str, resource: str) -> dict:
    item = _item(db, user_id, resource)
    cipher = _cipher(db, user_id)
    if item is None or cipher is None:
        return {}
    return json.loads(_open(cipher, item.ciphertext, f"{user_id}:{resource}"))


def write(db: Session, user_id: str, resource: str, data: dict) -> None:
    sealed = _seal(_cipher(db, user_id, create=True), json.dumps(data).encode(), f"{user_id}:{resource}")
    item = _item(db, user_id, resource)
    if item:
        item.ciphertext = sealed
    else:
        db.add(VaultItem(user_id=user_id, resource=resource, ciphertext=sealed))
    db.flush()


def erase(db: Session, user_id: str) -> None:
    db.execute(delete(VaultItem).where(VaultItem.user_id == user_id))
    db.execute(delete(VaultKey).where(VaultKey.user_id == user_id))


def _item(db: Session, user_id: str, resource: str) -> VaultItem | None:
    return db.scalar(select(VaultItem).where(VaultItem.user_id == user_id, VaultItem.resource == resource))
