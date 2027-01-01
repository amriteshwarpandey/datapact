from datetime import datetime
from typing import Annotated, Any, Literal
from urllib.parse import urlsplit

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator

from app.catalog import RESOURCES

Resource = Literal["profile", "location", "documents", "activity", "preferences"]
Action = Literal["read", "write"]


def _redirect(uri: str) -> str:
    parts = urlsplit(uri)
    local = parts.hostname in ("localhost", "127.0.0.1")
    if parts.scheme != "https" and not (parts.scheme == "http" and local):
        raise ValueError("must use https (http is allowed for localhost)")
    if parts.fragment or "*" in uri or not parts.hostname or parts.username:
        raise ValueError("must be one exact address without fragment or wildcard")
    return uri


def _web(uri: str) -> str:
    if uri and urlsplit(uri).scheme not in ("http", "https"):
        raise ValueError("must be a web address")
    return uri


RedirectUri = Annotated[str, Field(max_length=500), AfterValidator(_redirect)]
WebUri = Annotated[str, Field(max_length=300), AfterValidator(_web)]


class Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class AppIn(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    description: str = Field("", max_length=500)
    website: WebUri = ""
    redirect_uris: list[RedirectUri] = Field(min_length=1, max_length=10)
    webhook_url: WebUri = ""


class AppPublic(Out):
    id: str
    name: str
    description: str
    website: str
    verified: bool


class AppOut(AppPublic):
    client_id: str
    redirect_uris: list[str]
    webhook_url: str
    suspended: bool
    created_at: datetime


class AppSecret(AppOut):
    client_secret: str
    webhook_secret: str


class ModerateIn(BaseModel):
    verified: bool | None = None
    suspended: bool | None = None


class Limits(BaseModel):
    max_reads_per_day: int | None = Field(None, ge=1, le=100_000)
    hours: tuple[Annotated[int, Field(ge=0, le=23)], Annotated[int, Field(ge=0, le=24)]] | None = None

    @model_validator(mode="after")
    def _window(self):
        if self.hours and self.hours[0] == self.hours[1]:
            raise ValueError("the start and end hour must differ")
        return self


class Permission(BaseModel):
    actions: list[Action] = Field(min_length=1, max_length=2)
    fields: list[str] | None = None


class AuthorizeParams(BaseModel):
    client_id: str = Field(max_length=40)
    redirect_uri: str = Field(max_length=500)
    response_type: Literal["code"]
    scope: str = Field(min_length=1, max_length=500)
    state: str = Field("", max_length=500)
    code_challenge: str = Field(pattern=r"^[A-Za-z0-9_-]{43}$")
    code_challenge_method: Literal["S256"]
    purpose: str = Field(min_length=3, max_length=300)


class DecisionIn(AuthorizeParams):
    approve: bool
    permissions: dict[Resource, Permission] = {}
    limits: Limits = Limits()
    expires_in_days: int | None = Field(None, ge=1, le=3650)

    @model_validator(mode="after")
    def _fields_exist(self):
        for resource, permission in self.permissions.items():
            unknown = set(permission.fields or []) - set(RESOURCES[resource]["fields"])
            if unknown:
                raise ValueError(f"unknown fields for {resource}: {', '.join(sorted(unknown))}")
            if permission.fields == []:
                raise ValueError(f"choose at least one field of {resource}, or leave it out")
        return self


class GrantOut(Out):
    id: str
    status: str
    purpose: str
    permissions: dict
    limits: dict
    created_at: datetime
    expires_at: datetime | None
    ended_at: datetime | None
    last_used_at: datetime | None
    application: AppPublic


class EventOut(Out):
    seq: int
    ts: datetime
    kind: str
    actor: str
    grant_id: str | None
    resource: str | None
    detail: dict
    hash: str


class Condition(BaseModel):
    attribute: str = Field(max_length=40)
    operator: str = Field(max_length=20)
    value: Any


class PolicyIn(BaseModel):
    name: str = Field(min_length=3, max_length=120)
    explanation: str = Field(min_length=3, max_length=300, description="Shown to people and developers")
    resources: list[Resource] = []
    actions: list[Action] = []
    when: list[Condition] = Field(min_length=1, max_length=20)
    enabled: bool = True


class PolicyOut(Out):
    id: str
    name: str
    explanation: str
    resources: list[str]
    actions: list[str]
    when: list[dict]
    enabled: bool


class SimulateIn(BaseModel):
    grant_id: str
    resource: Resource
    action: Action = "read"
    ip: str = Field("203.0.113.10", max_length=45)
    at: datetime | None = None
