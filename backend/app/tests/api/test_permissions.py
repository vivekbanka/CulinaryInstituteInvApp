from collections.abc import Generator

import pytest
from fastapi import HTTPException
from sqlmodel import Session, delete

from app.api.permissions import (
    get_user_permissions,
    parse_permission,
    require_permissions,
    user_has_permissions,
)
from app.models import RoleClaims, Roles, User, UserRole
from app.tests.utils.user import create_random_user
from app.tests.utils.utils import random_lower_string


@pytest.fixture()
def user_with_role(db: Session) -> Generator[tuple[User, Roles], None, None]:
    user = create_random_user(db)
    role = Roles(role_name=f"test-{random_lower_string()}", created_by_id=user.id)
    db.add(role)
    db.commit()
    db.add(UserRole(user_id=user.id, role_id=role.role_id, created_by_id=user.id))
    for claim_type, value, active in [
        ("orders", "submit", True),
        ("orders", "approve_chef", True),
        ("prices", "write", False),
    ]:
        db.add(
            RoleClaims(
                role_id=role.role_id,
                role_claim_type=claim_type,
                role_claim_value=value,
                role_claim_isactive=active,
                created_by_id=user.id,
            )
        )
    db.commit()
    yield user, role
    db.exec(delete(RoleClaims).where(RoleClaims.role_id == role.role_id))
    db.exec(delete(UserRole).where(UserRole.role_id == role.role_id))
    db.exec(delete(Roles).where(Roles.role_id == role.role_id))
    db.commit()


def test_parse_permission_rejects_bad_format() -> None:
    assert parse_permission("orders:submit") == ("orders", "submit")
    for bad in ["orders", ":submit", "orders:", ""]:
        with pytest.raises(ValueError):
            parse_permission(bad)


def test_require_permissions_validates_at_definition() -> None:
    with pytest.raises(ValueError):
        require_permissions("no-colon")
    with pytest.raises(ValueError):
        require_permissions()


def test_active_claims_only(db: Session, user_with_role: tuple[User, Roles]) -> None:
    user, _ = user_with_role
    assert get_user_permissions(db, user) == {"orders:submit", "orders:approve_chef"}


def test_any_and_all(db: Session, user_with_role: tuple[User, Roles]) -> None:
    user, _ = user_with_role
    assert user_has_permissions(db, user, ["orders:submit"])
    assert user_has_permissions(db, user, ["prices:write", "orders:submit"])
    assert not user_has_permissions(db, user, ["prices:write"])
    assert user_has_permissions(
        db, user, ["orders:submit", "orders:approve_chef"], require_all=True
    )
    assert not user_has_permissions(
        db, user, ["orders:submit", "prices:write"], require_all=True
    )


def test_inactive_role_or_assignment_grants_nothing(
    db: Session, user_with_role: tuple[User, Roles]
) -> None:
    user, role = user_with_role
    role.role_is_active = False
    db.add(role)
    db.commit()
    assert get_user_permissions(db, user) == set()
    role.role_is_active = True
    db.add(role)
    db.commit()
    user_role = db.exec(
        UserRole.__table__.select().where(UserRole.role_id == role.role_id)  # type: ignore[attr-defined]
    ).first()
    assert user_role is not None
    db_user_role = db.get(UserRole, user_role.user_role_id)
    assert db_user_role is not None
    db_user_role.is_active = False
    db.add(db_user_role)
    db.commit()
    assert get_user_permissions(db, user) == set()


def test_dependency_raises_403(db: Session, user_with_role: tuple[User, Roles]) -> None:
    user, _ = user_with_role
    allowed = require_permissions("orders:submit")
    assert allowed(session=db, current_user=user) is user
    denied = require_permissions("prices:write")
    with pytest.raises(HTTPException) as exc:
        denied(session=db, current_user=user)
    assert exc.value.status_code == 403


def test_superuser_passes_everything(db: Session) -> None:
    superuser = User(email="x@example.com", hashed_password="x", is_superuser=True)
    assert user_has_permissions(db, superuser, ["anything:at_all"], require_all=True)
