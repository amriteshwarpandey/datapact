from datetime import datetime

from sqlalchemy import Boolean, ForeignKey, Index, Integer, LargeBinary, String, Text, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base, JSONType, UTCDateTime, new_id, utcnow


class Row:
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class User(Row, Base):
    __tablename__ = "users"
    email: Mapped[str] = mapped_column(String(320), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(20), default="user")  # user, auditor, admin
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class VaultKey(Base):
    """A person's own data key, wrapped by the master key, so a database dump alone reveals nothing
    and one leaked data key exposes one person. Rotating the master key only rewraps these rows."""

    __tablename__ = "vault_keys"
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    wrapped: Mapped[bytes] = mapped_column(LargeBinary)


class VaultItem(Row, Base):
    __tablename__ = "vault_items"
    __table_args__ = (UniqueConstraint("user_id", "resource"),)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    resource: Mapped[str] = mapped_column(String(30))
    ciphertext: Mapped[bytes] = mapped_column(LargeBinary)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)


class Application(Row, Base):
    __tablename__ = "applications"
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(80))
    description: Mapped[str] = mapped_column(Text, default="")
    website: Mapped[str] = mapped_column(String(300), default="")
    client_id: Mapped[str] = mapped_column(String(40), unique=True)
    secret_hash: Mapped[str] = mapped_column(String(64))
    redirect_uris: Mapped[list] = mapped_column(JSONType)
    webhook_url: Mapped[str] = mapped_column(String(300), default="")
    verified: Mapped[bool] = mapped_column(Boolean, default=False)
    suspended: Mapped[bool] = mapped_column(Boolean, default=False)


class Grant(Row, Base):
    """What one person allows one application to do. At most one is active per pair."""

    __tablename__ = "grants"
    __table_args__ = (
        Index(
            "uq_grants_active", "user_id", "application_id", unique=True,
            postgresql_where=text("status = 'active'"), sqlite_where=text("status = 'active'"),
        ),
    )  # fmt: skip
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    application_id: Mapped[str] = mapped_column(ForeignKey("applications.id", ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(String(10), default="active")  # active, revoked, expired
    purpose: Mapped[str] = mapped_column(String(300))
    # {"profile": {"actions": ["read"], "fields": ["name"]}}; fields null = every field
    permissions: Mapped[dict] = mapped_column(JSONType)
    # {"max_reads_per_day": 20, "hours": [9, 18]}; hours are UTC
    limits: Mapped[dict] = mapped_column(JSONType, default=dict)
    expires_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    ended_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    last_used_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    application: Mapped[Application] = relationship()


class AuthorizationCode(Row, Base):
    __tablename__ = "authorization_codes"
    code_hash: Mapped[str] = mapped_column(String(64), unique=True)
    grant_id: Mapped[str] = mapped_column(ForeignKey("grants.id", ondelete="CASCADE"))
    redirect_uri: Mapped[str] = mapped_column(String(500))
    challenge: Mapped[str] = mapped_column(String(128))
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime)
    used_at: Mapped[datetime | None] = mapped_column(UTCDateTime)


class RefreshToken(Row, Base):
    """Single use. Using one twice means it leaked, and ends the whole grant."""

    __tablename__ = "refresh_tokens"
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    grant_id: Mapped[str] = mapped_column(ForeignKey("grants.id", ondelete="CASCADE"), index=True)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime)
    used_at: Mapped[datetime | None] = mapped_column(UTCDateTime)


class Policy(Row, Base):
    """A platform-wide rule. Policies can only refuse: nothing but a person's consent can allow."""

    __tablename__ = "policies"
    name: Mapped[str] = mapped_column(String(120), unique=True)
    explanation: Mapped[str] = mapped_column(String(300))
    resources: Mapped[list] = mapped_column(JSONType, default=list)  # empty = all
    actions: Mapped[list] = mapped_column(JSONType, default=list)  # empty = all
    when: Mapped[list] = mapped_column(JSONType)  # every condition must hold
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)


class AuditHead(Base):
    """End of a person's audit chain. Locking this row puts their events in one strict order."""

    __tablename__ = "audit_heads"
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    seq: Mapped[int] = mapped_column(Integer, default=0)
    hash: Mapped[str] = mapped_column(String(64), default="0" * 64)


class AuditEvent(Base):
    """One link of the chain. Each hash covers the event and the hash before it, so an edited,
    removed or inserted event breaks every link after it."""

    __tablename__ = "audit_events"
    __table_args__ = (Index("ix_audit_events_grant_ts", "grant_id", "ts"),)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    seq: Mapped[int] = mapped_column(Integer, primary_key=True)
    ts: Mapped[datetime] = mapped_column(UTCDateTime)
    kind: Mapped[str] = mapped_column(
        String(20)
    )  # granted, revoked, expired, access, denied, vault, token_reuse
    actor: Mapped[str] = mapped_column(String(100))
    grant_id: Mapped[str | None] = mapped_column(String(36))
    resource: Mapped[str | None] = mapped_column(String(30))
    detail: Mapped[dict] = mapped_column(JSONType, default=dict)
    hash: Mapped[str] = mapped_column(String(64))
