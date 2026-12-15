from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, SQLModel, text

from app.core.config import settings
from app.core.db import engine, init_db
from app.main import app
from app.tests.utils.user import authentication_token_from_email
from app.tests.utils.utils import get_superuser_token_headers


@pytest.fixture(scope="session", autouse=True)
def db() -> Generator[Session, None, None]:
    # Teardown deletes every user and item: never run against a real database.
    if not settings.POSTGRES_DB.endswith("_test"):
        pytest.exit(
            f"Refusing to run tests against database {settings.POSTGRES_DB!r}. "
            "Set POSTGRES_DB to a database whose name ends in '_test'.",
            returncode=2,
        )
    with Session(engine) as session:
        init_db(session)
        yield session
        session.rollback()
        # Safe: the guard above guarantees this is a *_test database.
        tables = ", ".join(
            f'"{t.name}"' for t in SQLModel.metadata.sorted_tables
        )
        session.execute(text(f"TRUNCATE {tables} CASCADE"))
        session.commit()


@pytest.fixture(scope="module")
def client() -> Generator[TestClient, None, None]:
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="module")
def superuser_token_headers(client: TestClient) -> dict[str, str]:
    return get_superuser_token_headers(client)


@pytest.fixture(scope="module")
def normal_user_token_headers(client: TestClient, db: Session) -> dict[str, str]:
    return authentication_token_from_email(
        client=client, email=settings.EMAIL_TEST_USER, db=db
    )
