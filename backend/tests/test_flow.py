import base64
import hashlib
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from urllib.parse import parse_qs, urlsplit

import pytest
from cryptography.exceptions import InvalidTag
from sqlalchemy import select, text, update

from app import audit, consent, vault
from app.core.db import SessionLocal, utcnow
from app.models import Application, AuditEvent, AuthorizationCode, Grant, Policy, VaultItem
from app.tasks import expire_grants, pinned

V1, BACK = "/api/v1", "https://app.example/back"
VERIFIER = "v" * 50
CHALLENGE = base64.urlsafe_b64encode(hashlib.sha256(VERIFIER.encode()).digest()).rstrip(b"=").decode()
PROFILE = {"name": "Rahul", "email": "r@example.com", "phone": "1"}


@pytest.fixture
def world(client, make_user):
    person, auth = make_user("rahul@example.com")
    _, dev = make_user("dev@example.com")
    _, admin = make_user("admin@example.com", "admin")
    app = client.post(f"{V1}/apps", json={"name": "Stride", "redirect_uris": [BACK]}, headers=dev).json()
    client.put(f"{V1}/vault/profile", json=PROFILE, headers=auth)
    return {"id": person.id, "auth": auth, "dev": dev, "admin": admin, "app": app}


def params(world, **changes):
    return {
        "client_id": world["app"]["client_id"], "redirect_uri": BACK, "response_type": "code", "scope": "profile:read",
        "state": "xyz", "code_challenge": CHALLENGE, "code_challenge_method": "S256", "purpose": "Training plan",
    } | changes  # fmt: skip


def decide(client, world, **changes):
    body = (
        params(world)
        | {"approve": True, "permissions": {"profile": {"actions": ["read"], "fields": ["name"]}}}
        | changes
    )
    return client.post(f"{V1}/oauth/decision", json=body, headers=world["auth"])


def code_of(response):
    return parse_qs(urlsplit(response.json()["redirect_to"]).query)["code"][0]


def exchange(client, world, **data):
    creds = (world["app"]["client_id"], data.pop("secret", world["app"]["client_secret"]))
    return client.post(f"{V1}/oauth/token", data=data, auth=creds)


def redeem(client, world, code, **changes):
    data = {"grant_type": "authorization_code", "code": code, "redirect_uri": BACK, "code_verifier": VERIFIER}
    return exchange(client, world, **(data | changes))


def connect(client, world, **changes):
    return redeem(client, world, code_of(decide(client, world, **changes))).json()


def read(client, tokens, resource="profile"):
    return client.get(f"{V1}/data/{resource}", headers={"Authorization": f"Bearer {tokens['access_token']}"})


def grants(client, world):
    return client.get(f"{V1}/grants", headers=world["auth"]).json()


def test_consent_gives_exactly_the_chosen_fields(client, world):
    shown = client.get(f"{V1}/oauth/request", params=params(world), headers=world["auth"]).json()
    assert shown["application"]["name"] == "Stride" and shown["returns_to"] == "app.example"
    answer = decide(client, world)
    assert "state=xyz" in answer.json()["redirect_to"]
    tokens = redeem(client, world, code_of(answer)).json()
    assert tokens["scope"] == "profile:read"
    assert read(client, tokens).json()["data"] == {"name": "Rahul"}
    assert read(client, tokens, "location").status_code == 403


def test_revocation_beats_a_token_that_is_still_valid(client, world):
    tokens = connect(client, world)
    assert read(client, tokens).status_code == 200
    client.post(f"{V1}/grants/{grants(client, world)[0]['id']}/revoke", headers=world["auth"])
    refused = read(client, tokens)
    assert refused.status_code == 403 and refused.json()["error"]["code"] == "consent_required"
    again = exchange(client, world, grant_type="refresh_token", refresh_token=tokens["refresh_token"])
    assert again.json()["error"] == "invalid_grant"
    creds = (world["app"]["client_id"], world["app"]["client_secret"])
    assert client.post(
        f"{V1}/oauth/introspect", data={"token": tokens["access_token"]}, auth=creds
    ).json() == {"active": False}


def test_revocation_holds_without_the_cache(client, world):
    from app.core.cache import memory, redis_client

    tokens = connect(client, world)
    client.post(f"{V1}/grants/{grants(client, world)[0]['id']}/revoke", headers=world["auth"])
    memory.clear()
    if redis := redis_client():
        redis.flushdb()
    assert read(client, tokens).status_code == 403


def test_no_access_succeeds_after_a_revocation_returned(client, world):
    """Readers hammer the consent while it is revoked. The audit chain shows the order."""
    connect(client, world)
    grant_id = grants(client, world)[0]["id"]

    def access(_):
        with SessionLocal() as db:
            allowed = consent.check_access(db, grant_id, "profile", "read", "203.0.113.1")[1].allowed
            db.commit()
            return allowed

    def revoke(_):
        with SessionLocal() as db:
            consent.end(db, world["id"], grant_id)

    with ThreadPoolExecutor(6) as pool:
        jobs = [pool.submit(access, i) for i in range(15)]
        jobs.append(pool.submit(revoke, 0))
        jobs += [pool.submit(access, i) for i in range(15)]
        for job in jobs:
            job.result()
    with SessionLocal() as db:
        kinds = db.scalars(
            select(AuditEvent.kind).where(AuditEvent.user_id == world["id"]).order_by(AuditEvent.seq)
        ).all()
        assert audit.verify(db, world["id"])["intact"]
    assert kinds.count("revoked") == 1
    assert "access" not in kinds[kinds.index("revoked") :]


@pytest.mark.parametrize(
    "changes",
    [{"code_verifier": "wrong" * 10}, {"redirect_uri": "https://evil.example"}, {"code": "code_nope"}],
)
def test_stolen_code_is_useless(client, world, changes):
    code = code_of(decide(client, world))
    assert redeem(client, world, **({"code": code} | changes)).json()["error"] == "invalid_grant"
    assert redeem(client, world, code, secret="wrong").status_code == 401


def test_code_expires_and_belongs_to_one_application(client, world, db):
    code = code_of(decide(client, world))
    other = client.post(
        f"{V1}/apps", json={"name": "Other", "redirect_uris": [BACK]}, headers=world["dev"]
    ).json()
    assert redeem(client, world | {"app": other}, code).json()["error"] == "invalid_grant"
    db.execute(update(AuthorizationCode).values(expires_at=utcnow() - timedelta(seconds=1)))
    db.commit()
    assert "expired" in redeem(client, world, code).json()["error_description"]


def test_using_a_code_or_refresh_token_twice_ends_the_consent(client, world):
    code = code_of(decide(client, world))
    first = redeem(client, world, code).json()
    assert redeem(client, world, code).status_code == 400
    assert read(client, first).status_code == 403

    tokens = connect(client, world)
    rotate = {"grant_type": "refresh_token", "refresh_token": tokens["refresh_token"]}
    renewed = exchange(client, world, **rotate).json()
    assert read(client, renewed).status_code == 200
    assert exchange(client, world, **rotate).status_code == 400
    assert read(client, renewed).status_code == 403
    kinds = [e["kind"] for e in client.get(f"{V1}/activity", headers=world["auth"]).json()]
    assert kinds.count("token_reuse") == 2


def test_requests_are_checked_before_any_redirect(client, world):
    def ask(**changes):
        return client.get(f"{V1}/oauth/request", params=params(world, **changes), headers=world["auth"])

    assert ask(redirect_uri=BACK + "/../x").json()["error"]["code"] == "bad_redirect"
    assert ask(client_id="nope").status_code == 404
    assert ask(scope="profile:delete").json()["error"]["code"] == "bad_scope"
    assert ask(code_challenge_method="plain").status_code == 422
    assert ask(response_type="token").status_code == 422
    assert "error=access_denied" in decide(client, world, approve=False).json()["redirect_to"]
    more = {"location": {"actions": ["read"]}}
    assert decide(client, world, permissions=more).status_code == 422
    assert decide(client, world, permissions={"profile": {"actions": ["write"]}}).status_code == 422
    assert (
        decide(
            client, world, permissions={"profile": {"actions": ["read"], "fields": ["password"]}}
        ).status_code
        == 422
    )


@pytest.mark.parametrize(
    "uri", ["http://app.example/x", "https://a.example/#f", "https://*.example", "javascript:alert(1)"]
)
def test_bad_redirect_addresses_cannot_be_registered(client, world, uri):
    assert (
        client.post(
            f"{V1}/apps", json={"name": "Bad", "redirect_uris": [uri]}, headers=world["dev"]
        ).status_code
        == 422
    )


def test_daily_limit_and_expiry(client, world, db):
    tokens = connect(client, world, limits={"max_reads_per_day": 2}, expires_in_days=1)
    assert [read(client, tokens).status_code for _ in range(3)] == [200, 200, 403]
    db.execute(update(Grant).values(expires_at=utcnow() - timedelta(seconds=1)))
    db.commit()
    assert "expired" in read(client, tokens).json()["error"]["message"]
    assert grants(client, world)[0]["status"] == "expired"
    assert expire_grants.run() == 1
    assert client.get(f"{V1}/activity", headers=world["auth"]).json()[0]["kind"] == "expired"


def test_new_consent_replaces_the_old_one(client, world):
    old, new = connect(client, world), connect(client, world)
    assert read(client, old).status_code == 403
    assert read(client, new).status_code == 200
    assert [g["status"] for g in grants(client, world)] == ["active", "revoked"]


def test_writing(client, world):
    both = {"profile": {"actions": ["read", "write"], "fields": ["name", "phone"]}}
    tokens = connect(client, world, scope="profile:read profile:write", permissions=both)
    auth = {"Authorization": f"Bearer {tokens['access_token']}"}
    assert client.patch(f"{V1}/data/profile", json={"phone": "2"}, headers=auth).json()["data"] == {
        "name": "Rahul",
        "phone": "2",
    }
    assert client.patch(f"{V1}/data/profile", json={"email": "x"}, headers=auth).status_code == 403
    assert client.get(f"{V1}/vault", headers=world["auth"]).json()["profile"] == PROFILE | {"phone": "2"}


def test_policies_apply_to_existing_consents(client, world):
    tokens = connect(client, world)
    rule = {
        "name": "Verified only",
        "explanation": "Verified apps only.",
        "when": [{"attribute": "app.verified", "operator": "eq", "value": False}],
    }
    assert client.post(f"{V1}/admin/policies", json=rule, headers=world["auth"]).status_code == 403
    assert client.post(f"{V1}/admin/policies", json=rule, headers=world["admin"]).status_code == 201
    assert read(client, tokens).json()["error"]["message"] == "Verified apps only."
    simulated = client.post(
        f"{V1}/admin/policies/simulate",
        json={"grant_id": grants(client, world)[0]["id"], "resource": "profile"},
        headers=world["admin"],
    ).json()
    assert simulated["trace"][-1] == {
        "check": "Policy: Verified only",
        "passed": False,
        "detail": "Verified apps only.",
    }
    client.patch(f"{V1}/admin/apps/{world['app']['id']}", json={"verified": True}, headers=world["admin"])
    assert read(client, tokens).status_code == 200
    client.put(
        f"{V1}/apps/{world['app']['id']}",
        json={"name": "Renamed", "redirect_uris": [BACK]},
        headers=world["dev"],
    )
    assert read(client, tokens).status_code == 403  # a renamed application has to be verified again
    client.patch(f"{V1}/admin/apps/{world['app']['id']}", json={"suspended": True}, headers=world["admin"])
    assert "suspended" in read(client, tokens).json()["error"]["message"]
    bad = rule | {"name": "Bad rule", "when": [{"attribute": "x", "operator": "eq", "value": 1}]}
    assert client.post(f"{V1}/admin/policies", json=bad, headers=world["admin"]).status_code == 422


def test_people_cannot_reach_each_other(client, world, make_user):
    connect(client, world)
    grant_id = grants(client, world)[0]["id"]
    _, stranger = make_user("stranger@example.com")
    assert client.post(f"{V1}/grants/{grant_id}/revoke", headers=stranger).status_code == 404
    assert client.get(f"{V1}/grants/{grant_id}", headers=stranger).status_code == 404
    assert client.get(f"{V1}/activity", headers=stranger).json() == []
    assert client.get(f"{V1}/vault", headers=world["admin"]).json()["profile"] == {}
    tokens = connect(client, world)
    bearer = {"Authorization": f"Bearer {tokens['access_token']}"}
    assert client.get(f"{V1}/vault", headers=bearer).status_code == 401  # an app token is not a login
    assert read(client, {"access_token": world["auth"]["Authorization"].split()[1]}).status_code == 401


@pytest.mark.parametrize("damage", ["edit", "delete", "cut"])
def test_tampering_with_the_record_is_found(client, world, db, damage):
    read(client, connect(client, world))
    url = f"{V1}/activity/verify"
    assert client.get(url, headers=world["auth"]).json()["intact"]
    last = db.scalar(select(AuditEvent.seq).order_by(AuditEvent.seq.desc()).limit(1))
    statement = {
        "edit": "UPDATE audit_events SET actor = 'someone' WHERE seq = 2",
        "delete": "DELETE FROM audit_events WHERE seq = 2",
        "cut": f"DELETE FROM audit_events WHERE seq = {last}",
    }[damage]
    db.execute(text(statement))
    db.commit()
    result = client.get(url, headers=world["auth"]).json()
    assert result["intact"] is False and result["broken_at"] == (last if damage == "cut" else 2)
    assert client.get(f"{V1}/admin/audit/verify", headers=world["admin"]).json()["broken"]


def test_vault_is_encrypted_and_bound_to_its_owner(client, world, db, make_user):
    item = db.scalars(select(VaultItem)).one()
    assert b"Rahul" not in item.ciphertext
    other, _ = make_user("other@example.com")
    vault.write(db, other.id, "profile", {"name": "Other"})
    db.scalars(select(VaultItem).where(VaultItem.user_id == other.id)).one().ciphertext = item.ciphertext
    db.flush()
    with pytest.raises(InvalidTag):
        vault.read(db, other.id, "profile")
    db.rollback()
    client.delete(f"{V1}/vault", headers=world["auth"])
    assert client.get(f"{V1}/vault", headers=world["auth"]).json()["profile"] == {}


def test_revocation_reaches_the_application(client, world, db, monkeypatch):
    from app import tasks

    sent = []
    monkeypatch.setattr(tasks, "pinned", lambda url: ("203.0.113.9", "app.example"))
    real_post = tasks.httpx.Client.post

    class Ok:
        def raise_for_status(self):
            pass

    def post(self, url, **kw):
        if type(self) is not tasks.httpx.Client:  # the test client is a subclass
            return real_post(self, url, **kw)
        sent.append((str(url), kw))
        return Ok()

    monkeypatch.setattr(tasks.httpx.Client, "post", post)

    db.execute(update(Application).values(webhook_url="https://app.example/hook"))
    db.commit()
    connect(client, world)
    client.post(f"{V1}/grants/{grants(client, world)[0]['id']}/revoke", headers=world["auth"])
    url, kw = sent[0]
    assert url == "https://203.0.113.9/hook" and kw["headers"]["Host"] == "app.example"
    import hmac

    expected = hmac.new(world["app"]["webhook_secret"].encode(), kw["content"], hashlib.sha256).hexdigest()
    assert kw["headers"]["X-DataPact-Signature"] == expected


def test_webhooks_cannot_reach_internal_addresses():
    for url in ("http://127.0.0.1/x", "http://localhost:6379", "http://169.254.169.254/", "http://[::1]/"):
        assert pinned(url) is None


def test_metadata_and_authorize(client, world):
    meta = client.get("/.well-known/oauth-authorization-server").json()
    assert meta["code_challenge_methods_supported"] == ["S256"]
    answer = client.get("/oauth/authorize", params=params(world), follow_redirects=False)
    assert answer.status_code == 302 and answer.headers["location"].startswith(
        "http://localhost:3000/consent?client_id="
    )


def test_seed(client, db):
    from app.seed import seed

    seed()
    client.post(f"{V1}/auth/login", json={"email": "rahul@example.com", "password": "demo-password"})
    assert {g["application"]["name"] for g in client.get(f"{V1}/grants").json()} == {
        "Stride Health",
        "QuickDrop",
        "HireLoop",
    }
    denied = [e for e in client.get(f"{V1}/activity").json() if e["kind"] == "denied"]
    assert any(e["resource"] == "documents" for e in denied)
    assert client.get(f"{V1}/activity/verify").json()["intact"]
    assert db.scalar(select(Policy.id).limit(1))
