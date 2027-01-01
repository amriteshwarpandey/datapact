"""Decide whether one access is allowed, and say why.

Order: the grant is alive, covers the resource and action, stays inside the person's own limits,
and no platform policy refuses it. Policies can only take away. A rule that could allow access
would be a way around consent, so the engine has no such rule.
"""

import ipaddress
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

ATTRIBUTES = {
    "app.verified", "app.age_days", "app.name", "resource", "action", "purpose", "ip", "hour", "weekday",
    "grant.age_days", "reads_today",
}  # fmt: skip
OPERATORS = {"eq", "ne", "in", "not_in", "lt", "gt", "contains", "in_network", "not_in_network"}


@dataclass
class Access:
    resource: str
    action: str
    now: datetime
    ip: str
    app: dict  # name, verified, suspended, created_at
    grant: dict  # status, purpose, permissions, limits, expires_at, created_at
    reads_today: int = 0


@dataclass
class Decision:
    allowed: bool
    reason: str
    fields: list[str] | None = None  # None = every field
    trace: list[dict] = field(default_factory=list)


def decide(access: Access, policies: list[dict]) -> Decision:
    trace: list[dict] = []
    for check in (_alive, _covered, _limits):
        name, problem = check(access)
        trace.append({"check": name, "passed": problem is None, "detail": problem or "ok"})
        if problem:
            return Decision(False, problem, trace=trace)
    attributes = attributes_of(access)
    for policy in policies:
        if policy["resources"] and access.resource not in policy["resources"]:
            continue
        if policy["actions"] and access.action not in policy["actions"]:
            continue
        refused = all(holds(c, attributes) for c in policy["when"])
        trace.append({"check": f"Policy: {policy['name']}", "passed": not refused,
                      "detail": policy["explanation"] if refused else "does not apply"})  # fmt: skip
        if refused:
            return Decision(False, policy["explanation"], trace=trace)
    return Decision(True, "Allowed by consent", access.grant["permissions"][access.resource]["fields"], trace)


def _alive(a: Access) -> tuple[str, str | None]:
    name = "Consent is active"
    if a.app["suspended"]:
        return name, "The application is suspended."
    if a.grant["status"] != "active":
        return name, f"The consent was {a.grant['status']}."
    if a.grant["expires_at"] and a.grant["expires_at"] <= a.now:
        return name, "The consent has expired."
    return name, None


def _covered(a: Access) -> tuple[str, str | None]:
    actions = a.grant["permissions"].get(a.resource, {}).get("actions", [])
    return "Consent covers this", None if a.action in actions else f"No consent to {a.action} {a.resource}."


def _limits(a: Access) -> tuple[str, str | None]:
    name, limits = "Within the person's limits", a.grant["limits"]
    hours = limits.get("hours")
    if hours and not in_hours(a.now.hour, *hours):
        return name, f"Access is limited to {hours[0]:02d}:00-{hours[1]:02d}:00 UTC."
    daily = limits.get("max_reads_per_day")
    if daily is not None and a.reads_today >= daily:
        return name, f"The daily limit of {daily} is used up."
    return name, None


def in_hours(hour: int, start: int, end: int) -> bool:
    """End is exclusive, and a window may cross midnight."""
    return start <= hour < end if start < end else hour >= start or hour < end


def attributes_of(a: Access) -> dict[str, Any]:
    return {
        "app.verified": a.app["verified"],
        "app.age_days": (a.now - a.app["created_at"]).days,
        "app.name": a.app["name"],
        "grant.age_days": (a.now - a.grant["created_at"]).days,
        "resource": a.resource,
        "action": a.action,
        "purpose": a.grant["purpose"].lower(),
        "ip": a.ip,
        "hour": a.now.hour,
        "weekday": a.now.strftime("%A").lower(),
        "reads_today": a.reads_today,
    }


def holds(condition: dict, attributes: dict[str, Any]) -> bool:
    """A condition that cannot be evaluated counts as true, so a broken policy refuses."""
    actual, wanted = attributes.get(condition["attribute"]), condition["value"]
    try:
        match condition["operator"]:
            case "eq":
                return actual == wanted
            case "ne":
                return actual != wanted
            case "in":
                return actual in wanted
            case "not_in":
                return actual not in wanted
            case "lt":
                return actual < wanted
            case "gt":
                return actual > wanted
            case "contains":
                return str(wanted).lower() in str(actual).lower()
            case "in_network":
                return _in_network(actual, wanted)
            case "not_in_network":
                return not _in_network(actual, wanted)
    except (TypeError, ValueError):
        return True
    return True


def _in_network(ip: str, networks: str | list[str]) -> bool:
    address = ipaddress.ip_address(ip)
    networks = [networks] if isinstance(networks, str) else networks
    return any(address in ipaddress.ip_network(n) for n in networks)


def check_condition(condition: dict) -> str | None:
    """Explain what is wrong with a condition, or return None."""
    attribute, operator, value = condition["attribute"], condition["operator"], condition["value"]
    if attribute not in ATTRIBUTES:
        return f"Unknown attribute '{attribute}'."
    if operator not in OPERATORS:
        return f"Unknown operator '{operator}'."
    if operator in ("in", "not_in") and not isinstance(value, list):
        return f"'{operator}' needs a list."
    if operator in ("lt", "gt") and (isinstance(value, bool) or not isinstance(value, (int, float))):
        return f"'{operator}' needs a number."
    if operator.endswith("in_network"):
        try:
            for network in [value] if isinstance(value, str) else value:
                ipaddress.ip_network(network)
        except (TypeError, ValueError):
            return f"'{operator}' needs networks such as 10.0.0.0/8."
    return None
