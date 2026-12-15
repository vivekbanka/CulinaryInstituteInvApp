from fastapi.testclient import TestClient
from sqlmodel import Session, delete

from app.core.config import settings
from app.models import Roles, UserRole
from app.tests.utils.user import create_random_user
from app.tests.utils.utils import random_lower_string

API = settings.API_V1_STR


def test_assign_read_and_remove_user_role(
    client: TestClient, superuser_token_headers: dict[str, str], db: Session
) -> None:
    user = create_random_user(db)
    r = client.post(
        f"{API}/roles/",
        headers=superuser_token_headers,
        json={"role_name": f"r-{random_lower_string()[:8]}"},
    )
    assert r.status_code == 200, r.text
    role_id = r.json()["role_id"]
    try:
        r = client.post(
            f"{API}/userroles/",
            headers=superuser_token_headers,
            json={"user_id": str(user.id), "role_id": role_id},
        )
        assert r.status_code == 200, r.text
        user_role_id = r.json()["user_role_id"]

        r = client.get(
            f"{API}/userroles/{user_role_id}", headers=superuser_token_headers
        )
        assert r.status_code == 200 and r.json()["user_role_id"] == user_role_id

        r = client.get(
            f"{API}/userroles/user/{user.id}", headers=superuser_token_headers
        )
        assert r.status_code == 200 and r.json()["count"] == 1

        r = client.delete(
            f"{API}/userroles/{user_role_id}", headers=superuser_token_headers
        )
        assert r.status_code == 200
        db.expire_all()
        assert db.get(UserRole, user_role_id).is_active is False  # type: ignore[union-attr]
    finally:
        db.exec(delete(UserRole).where(UserRole.role_id == role_id))  # type: ignore[arg-type]
        db.exec(delete(Roles).where(Roles.role_id == role_id))  # type: ignore[arg-type]
        db.commit()
