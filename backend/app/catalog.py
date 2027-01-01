"""The kinds of data people can share, and the fields inside each."""

RESOURCES: dict[str, dict] = {
    "profile": {"label": "Profile", "fields": ["name", "email", "birth_date", "phone"]},
    "location": {"label": "Location", "fields": ["city", "region", "country", "coordinates"]},
    "documents": {"label": "Documents", "fields": ["identity", "education", "medical"]},
    "activity": {"label": "Activity history", "fields": ["logins", "purchases", "searches"]},
    "preferences": {"label": "Preferences", "fields": ["language", "theme", "interests", "newsletter"]},
}
ACTIONS = ("read", "write")


def parse_scope(scope: str) -> dict[str, list[str]]:
    """ "profile:read profile:write" becomes {"profile": ["read", "write"]}. Raises ValueError."""
    wanted: dict[str, list[str]] = {}
    for item in scope.split():
        resource, _, action = item.partition(":")
        if resource not in RESOURCES or action not in ACTIONS:
            raise ValueError(item)
        actions = wanted.setdefault(resource, [])
        if action not in actions:
            actions.append(action)
    return wanted


def format_scope(permissions: dict) -> str:
    return " ".join(f"{r}:{a}" for r in sorted(permissions) for a in sorted(permissions[r]["actions"]))
