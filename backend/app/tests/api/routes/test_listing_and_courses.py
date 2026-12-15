from fastapi.testclient import TestClient
from sqlmodel import Session, delete

from app.core.config import settings
from app.models import Courses, Locations
from app.tests.utils.utils import random_lower_string

API = settings.API_V1_STR


def test_sort_by_unknown_field_is_rejected(
    client: TestClient, superuser_token_headers: dict[str, str]
) -> None:
    r = client.get(
        f"{API}/locations/",
        headers=superuser_token_headers,
        params={"sortBy": "__class__"},
    )
    assert r.status_code == 400
    assert "Invalid sort field" in r.json()["detail"]


def test_sort_search_and_paging(
    client: TestClient, superuser_token_headers: dict[str, str], db: Session
) -> None:
    tag = random_lower_string()[:8]
    names = [f"{tag}-c", f"{tag}-a", f"{tag}-b"]
    for name in names:
        r = client.post(
            f"{API}/locations/",
            headers=superuser_token_headers,
            json={"location_name": name},
        )
        assert r.status_code == 200
    try:
        r = client.get(
            f"{API}/locations/",
            headers=superuser_token_headers,
            params={
                "search": tag,
                "sortBy": "location_name",
                "sortOrder": "desc",
                "limit": 2,
            },
        )
        assert r.status_code == 200
        body = r.json()
        assert body["count"] == 3
        assert [x["location_name"] for x in body["data"]] == [f"{tag}-c", f"{tag}-b"]
    finally:
        db.exec(delete(Locations).where(Locations.location_name.startswith(tag)))  # type: ignore[attr-defined]
        db.commit()


def test_course_create_needs_no_semester(
    client: TestClient, superuser_token_headers: dict[str, str], db: Session
) -> None:
    name = f"course-{random_lower_string()[:8]}"
    r = client.post(
        f"{API}/courses/", headers=superuser_token_headers, json={"course_name": name}
    )
    assert r.status_code == 200, r.text
    try:
        assert r.json()["course_name"] == name
        r = client.get(
            f"{API}/courses/", headers=superuser_token_headers, params={"search": name}
        )
        assert r.json()["count"] == 1
    finally:
        db.exec(delete(Courses).where(Courses.course_name == name))  # type: ignore[arg-type]
        db.commit()


def test_courses_by_semester_endpoint_removed(
    client: TestClient, superuser_token_headers: dict[str, str]
) -> None:
    r = client.get(
        f"{API}/courses/semester/00000000-0000-0000-0000-000000000000",
        headers=superuser_token_headers,
    )
    assert r.status_code in (404, 405, 422)


def test_update_location_needs_superuser(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    normal_user_token_headers: dict[str, str],
    db: Session,
) -> None:
    name = f"loc-{random_lower_string()[:8]}"
    r = client.post(
        f"{API}/locations/",
        headers=superuser_token_headers,
        json={"location_name": name},
    )
    location_id = r.json()["location_id"]
    try:
        r = client.put(
            f"{API}/locations/{location_id}",
            headers=normal_user_token_headers,
            json={"location_name": "nope"},
        )
        assert r.status_code == 403
        assert r.json()["detail"] == "Not enough permissions"
    finally:
        db.exec(delete(Locations).where(Locations.location_name == name))  # type: ignore[arg-type]
        db.commit()
