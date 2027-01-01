"""Staff permissions by role. Consent is separate: no role gives access to anybody's data."""

from typing import Annotated

from fastapi import Depends

from app.core.errors import Forbidden
from app.core.security import CurrentUser
from app.models import User

PERMISSIONS: dict[str, set[str]] = {
    "user": set(),
    "auditor": {"audit:verify", "policies:read", "apps:read_all"},
    "admin": {"audit:verify", "policies:read", "policies:write", "apps:read_all", "apps:moderate"},
}


def allowed(permission: str):
    def check(user: CurrentUser) -> User:
        if permission not in PERMISSIONS.get(user.role, set()):
            raise Forbidden("Your role does not allow this.")
        return user

    return Depends(check)


AuditVerifier = Annotated[User, allowed("audit:verify")]
PolicyReader = Annotated[User, allowed("policies:read")]
PolicyWriter = Annotated[User, allowed("policies:write")]
AppReader = Annotated[User, allowed("apps:read_all")]
AppModerator = Annotated[User, allowed("apps:moderate")]
