from datetime import UTC, datetime, timedelta

import pytest

from app.policy import Access, check_condition, decide, holds, in_hours

NOW = datetime(2026, 6, 3, 12, tzinfo=UTC)


def access(resource="profile", action="read", reads_today=0, ip="203.0.113.5", app=None, **grant):
    return Access(
        resource=resource,
        action=action,
        now=NOW,
        ip=ip,
        reads_today=reads_today,
        app={"name": "A", "verified": True, "suspended": False, "created_at": NOW - timedelta(days=5)}
        | (app or {}),
        grant={
            "status": "active",
            "purpose": "Training plan",
            "permissions": {"profile": {"actions": ["read"], "fields": ["name"]}},
            "limits": {},
            "expires_at": None,
            "created_at": NOW,
        }
        | grant,
    )


def policy(*when, resources=(), actions=()):
    return {
        "name": "P",
        "explanation": "Refused by P",
        "resources": list(resources),
        "actions": list(actions),
        "when": list(when),
    }


def cond(attribute, operator, value):
    return {"attribute": attribute, "operator": operator, "value": value}


def test_allowed_with_the_fields_of_the_consent():
    decision = decide(access(), [])
    assert decision.allowed and decision.fields == ["name"]


@pytest.mark.parametrize(
    ("request_", "reason"),
    [
        (access(status="revoked"), "was revoked"),
        (access(expires_at=NOW), "has expired"),
        (access(app={"suspended": True}), "suspended"),
        (access(resource="location"), "No consent to read location"),
        (access(action="write"), "No consent to write profile"),
        (access(limits={"max_reads_per_day": 3}, reads_today=3), "daily limit of 3"),
        (access(limits={"hours": [18, 22]}), "18:00-22:00"),
    ],
)
def test_refusals(request_, reason):
    decision = decide(request_, [])
    assert not decision.allowed and reason in decision.reason
    assert decision.trace[-1]["passed"] is False


def test_policies_only_take_away():
    block = policy(cond("app.age_days", "lt", 30))
    assert not decide(access(), [block]).allowed
    assert decide(
        access(), [policy(cond("app.age_days", "lt", 30), cond("app.verified", "eq", False))]
    ).allowed
    assert decide(access(), [block | {"resources": ["documents"]}]).allowed
    assert decide(access(), [block | {"actions": ["write"]}]).allowed
    for rule in ([], [policy(cond("app.verified", "eq", True))]):  # nothing can override a missing consent
        assert not decide(access(status="revoked"), rule).allowed


@pytest.mark.parametrize(
    ("operator", "value", "expected"),
    [
        ("in_network", "203.0.113.0/24", True),
        ("not_in_network", ["10.0.0.0/8"], True),
        ("in_network", ["10.0.0.0/8"], False),
    ],
)
def test_networks(operator, value, expected):
    assert holds(cond("ip", operator, value), {"ip": "203.0.113.5"}) is expected


def test_a_condition_that_fails_refuses():
    assert holds(cond("ip", "in_network", "10.0.0.0/8"), {"ip": "not an address"})
    assert holds(cond("hour", "lt", "text"), {"hour": 5})


def test_hours_may_cross_midnight():
    assert [in_hours(h, 22, 6) for h in (21, 22, 3, 6)] == [False, True, True, False]
    assert in_hours(23, 9, 24)


def test_condition_checks():
    assert check_condition(cond("app.verified", "eq", True)) is None
    for bad in (cond("user.password", "eq", 1), cond("ip", "matches", 1), cond("hour", "lt", True),
                cond("ip", "in_network", "x"), cond("ip", "in_network", 5), cond("purpose", "in", "text")):  # fmt: skip
        assert check_condition(bad)
