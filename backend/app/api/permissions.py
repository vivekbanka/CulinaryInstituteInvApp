"""Claim-based permission checks.

A permission is written "<type>:<value>", e.g. "orders:approve_chef". It matches an
active row in `roleclaims` (role_claim_type, role_claim_value) on an active role that
is assigned to the user through an active `userrole` row. Superusers pass every check.
Claims are read from the database on each request, so changes apply immediately
(the claims inside the JWT can be out of date).

Usage:
    @router.post("/", dependencies=[Depends(has_permission("orders:submit"))])
    def create_order(...): ...

    def approve(current_user: Annotated[User, Depends(has_permission("orders:approve_chef"))]): ...
"""

from collections.abc import Callable, Iterable

from fastapi import HTTPException, status
from sqlmodel import Session, select

from app.api.deps import CurrentUser, SessionDep
from app.models import RoleClaims, Roles, User, UserRole

FORBIDDEN_DETAIL = "Not enough permissions"


def forbidden() -> HTTPException:
    return HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=FORBIDDEN_DETAIL)


def parse_permission(permission: str) -> tuple[str, str]:
    claim_type, sep, claim_value = permission.partition(":")
    if not sep or not claim_type or not claim_value:
        raise ValueError(f"Permission must look like 'type:value', got {permission!r}")
    return claim_type, claim_value


def get_user_permissions(session: Session, user: User) -> set[str]:
    """All active "type:value" permissions the user has through their roles."""
    statement = (
        select(RoleClaims.role_claim_type, RoleClaims.role_claim_value)
        .join(Roles, Roles.role_id == RoleClaims.role_id)
        .join(UserRole, UserRole.role_id == RoleClaims.role_id)
        .where(
            UserRole.user_id == user.id,
            UserRole.is_active == True,  # noqa: E712
            Roles.role_is_active == True,  # noqa: E712
            RoleClaims.role_claim_isactive == True,  # noqa: E712
        )
    )
    return {
        f"{claim_type}:{claim_value}"
        for claim_type, claim_value in session.exec(statement)
    }


def user_has_permissions(
    session: Session, user: User, required: Iterable[str], require_all: bool = False
) -> bool:
    if user.is_superuser:
        return True
    required = list(required)
    granted = get_user_permissions(session, user)
    check = all if require_all else any
    return check(permission in granted for permission in required)


def require_permissions(
    *permissions: str, require_all: bool = False
) -> Callable[..., User]:
    """Dependency factory. With several permissions, any one is enough unless require_all=True."""
    if not permissions:
        raise ValueError("At least one permission is required")
    for permission in permissions:
        parse_permission(permission)  # fail at import time on a typo

    def dependency(session: SessionDep, current_user: CurrentUser) -> User:
        if not user_has_permissions(session, current_user, permissions, require_all):
            raise forbidden()
        return current_user

    return dependency


def has_permission(permission: str) -> Callable[..., User]:
    return require_permissions(permission)


def has_any_permission(permissions: Iterable[str]) -> Callable[..., User]:
    return require_permissions(*permissions)


def has_all_permissions(permissions: Iterable[str]) -> Callable[..., User]:
    return require_permissions(*permissions, require_all=True)
