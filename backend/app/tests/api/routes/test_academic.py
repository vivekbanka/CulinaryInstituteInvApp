"""Phase 2: programs, courses (level/program), semesters, offerings, assignment, scope."""

import random
from datetime import datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app import crud
from app.core.config import settings
from app.models import Roles, UserCreate, UserRole
from app.tests.utils.user import user_authentication_headers
from app.tests.utils.utils import random_email, random_lower_string

API = settings.API_V1_STR


class Person:
    def __init__(self, client: TestClient, db: Session, *roles: str) -> None:
        email, password = random_email(), random_lower_string()
        user = crud.create_user(
            session=db, user_create=UserCreate(email=email, password=password)
        )
        for role_name in roles:
            role = db.exec(select(Roles).where(Roles.role_name == role_name)).one()
            db.add(
                UserRole(user_id=user.id, role_id=role.role_id, created_by_id=user.id)
            )
        db.commit()
        self.id = str(user.id)
        self.headers = user_authentication_headers(
            client=client, email=email, password=password
        )


@pytest.fixture(scope="module")
def admin(client: TestClient, db: Session) -> Person:
    return Person(client, db, "Admin")


@pytest.fixture(scope="module")
def director(client: TestClient, db: Session) -> Person:
    return Person(client, db, "Director")


@pytest.fixture(scope="module")
def faculty(client: TestClient, db: Session) -> Person:
    return Person(client, db, "Faculty")


@pytest.fixture(scope="module")
def other_faculty(client: TestClient, db: Session) -> Person:
    return Person(client, db, "Faculty")


def ok(r: Any) -> dict[str, Any]:
    assert r.status_code == 200, r.text
    return r.json()


def far_semester(
    client: TestClient, headers: dict[str, str], name: str, year: int
) -> dict[str, Any]:
    """A 10-week semester far in the future. Semesters can't overlap and the test
    database keeps them between runs, so try other random slots on a clash."""
    for _ in range(50):
        start = datetime(year, 1, 1) + timedelta(days=200 * random.randrange(5000))
        r = client.post(
            f"{API}/semesters/",
            headers=headers,
            json={
                "semester_name": name,
                "start_date": start.date().isoformat(),
                "end_date": (start + timedelta(days=69)).date().isoformat(),
            },
        )
        if r.status_code == 200 or "overlaps" not in r.text:
            return ok(r)
    raise AssertionError("No free semester slot found")


@pytest.fixture(scope="module")
def world(client: TestClient, admin: Person, director: Person) -> dict[str, Any]:
    """Two programs (director runs only the first), a semester, a location, two courses."""
    tag = random_lower_string()[:6].upper()
    p1 = ok(
        client.post(
            f"{API}/programs/",
            headers=admin.headers,
            json={"code": f"A{tag}", "name": "Prog A"},
        )
    )
    p2 = ok(
        client.post(
            f"{API}/programs/",
            headers=admin.headers,
            json={"code": f"B{tag}", "name": "Prog B"},
        )
    )
    ok(
        client.post(
            f"{API}/programs/{p1['id']}/directors",
            headers=admin.headers,
            json={"user_id": director.id},
        )
    )
    sem = far_semester(client, admin.headers, f"Sem {tag}", 2100)
    loc = ok(
        client.post(
            f"{API}/locations/",
            headers=admin.headers,
            json={"location_name": f"North {tag}"},
        )
    )
    c1 = ok(
        client.post(
            f"{API}/courses/",
            headers=admin.headers,
            json={"course_name": f"C1 {tag}", "program_id": p1["id"], "level": 2},
        )
    )
    c2 = ok(
        client.post(
            f"{API}/courses/",
            headers=admin.headers,
            json={"course_name": f"C2 {tag}", "program_id": p2["id"], "level": 3},
        )
    )
    return {"p1": p1, "p2": p2, "sem": sem, "loc": loc, "c1": c1, "c2": c2}


def offering_body(world: dict[str, Any], course: str, **extra: Any) -> dict[str, Any]:
    return {
        "semester_id": world["sem"]["semester_id"],
        "course_id": world[course]["course_id"],
        "location_id": world["loc"]["location_id"],
        "student_count": 12,
        "start_week": 1,
        "end_week": 5,
        **extra,
    }


def test_programs_seeded_and_readable_by_all(
    client: TestClient, faculty: Person
) -> None:
    codes = {
        p["code"]
        for p in ok(client.get(f"{API}/programs/", headers=faculty.headers))["data"]
    }
    assert {"CUL", "PAS"} <= codes


def test_program_writes_need_admin(
    client: TestClient, director: Person, admin: Person
) -> None:
    body = {"code": "zz" + random_lower_string()[:5], "name": "X"}
    assert (
        client.post(f"{API}/programs/", headers=director.headers, json=body).status_code
        == 403
    )
    r = ok(client.post(f"{API}/programs/", headers=admin.headers, json=body))
    assert r["code"] == body["code"].upper()
    assert (
        client.post(f"{API}/programs/", headers=admin.headers, json=body).status_code
        == 409
    )


def test_director_assignment(
    client: TestClient,
    admin: Person,
    director: Person,
    faculty: Person,
    world: dict[str, Any],
) -> None:
    p = world["p1"]
    got = ok(client.get(f"{API}/programs/{p['id']}", headers=admin.headers))
    assert [d["user_id"] for d in got["directors"]] == [director.id]
    # only Director-role users can be assigned
    r = client.post(
        f"{API}/programs/{p['id']}/directors",
        headers=admin.headers,
        json={"user_id": faculty.id},
    )
    assert r.status_code == 400
    options = ok(client.get(f"{API}/programs/director-options", headers=admin.headers))
    assert director.id in {o["user_id"] for o in options}


def test_program_with_courses_cannot_be_deactivated(
    client: TestClient, admin: Person, world: dict[str, Any]
) -> None:
    r = client.post(
        f"{API}/programs/{world['p1']['id']}/deactivate", headers=admin.headers
    )
    assert r.status_code == 409


def test_course_level_checked(client: TestClient, admin: Person) -> None:
    r = client.post(
        f"{API}/courses/",
        headers=admin.headers,
        json={"course_name": "bad", "level": 6},
    )
    assert r.status_code == 422


def test_director_courses_only_in_own_programs(
    client: TestClient, director: Person, faculty: Person, world: dict[str, Any]
) -> None:
    name = f"dir-{random_lower_string()[:6]}"
    ok(
        client.post(
            f"{API}/courses/",
            headers=director.headers,
            json={"course_name": name, "program_id": world["p1"]["id"]},
        )
    )
    r = client.post(
        f"{API}/courses/",
        headers=director.headers,
        json={"course_name": name, "program_id": world["p2"]["id"]},
    )
    assert r.status_code == 403
    r = client.put(
        f"{API}/courses/{world['c2']['course_id']}",
        headers=director.headers,
        json={"level": 1},
    )
    assert r.status_code == 403
    assert (
        client.post(
            f"{API}/courses/", headers=faculty.headers, json={"course_name": name}
        ).status_code
        == 403
    )


def test_semester_writes_need_claim(client: TestClient, faculty: Person) -> None:
    r = client.post(
        f"{API}/semesters/",
        headers=faculty.headers,
        json={
            "semester_name": "nope",
            "start_date": "2200-01-01",
            "end_date": "2200-02-01",
        },
    )
    assert r.status_code == 403


def test_offering_validation(
    client: TestClient, admin: Person, world: dict[str, Any]
) -> None:
    # 70-day semester = 10 weeks
    r = client.post(
        f"{API}/offerings/",
        headers=admin.headers,
        json=offering_body(world, "c1", end_week=11),
    )
    assert r.status_code == 400
    r = client.post(
        f"{API}/offerings/",
        headers=admin.headers,
        json=offering_body(world, "c1", start_week=4, end_week=2),
    )
    assert r.status_code == 400


def test_offerings_scope_and_faculty_assignment(
    client: TestClient,
    admin: Person,
    director: Person,
    faculty: Person,
    other_faculty: Person,
    world: dict[str, Any],
) -> None:
    o1 = ok(
        client.post(
            f"{API}/offerings/",
            headers=director.headers,
            json=offering_body(world, "c1"),
        )
    )
    assert o1["course_level"] == 2 and o1["program_id"] == world["p1"]["id"]
    # duplicate (same semester, course, location) is blocked
    assert (
        client.post(
            f"{API}/offerings/", headers=admin.headers, json=offering_body(world, "c1")
        ).status_code
        == 409
    )
    # director can't create in a program they don't run
    assert (
        client.post(
            f"{API}/offerings/",
            headers=director.headers,
            json=offering_body(world, "c2"),
        ).status_code
        == 403
    )
    o2 = ok(
        client.post(
            f"{API}/offerings/", headers=admin.headers, json=offering_body(world, "c2")
        )
    )

    params = {"semester_id": world["sem"]["semester_id"]}

    def ids(who: Person) -> set[str]:
        r = client.get(f"{API}/offerings/", headers=who.headers, params=params)
        return {o["id"] for o in ok(r)["data"]}

    assert ids(admin) == {o1["id"], o2["id"]}
    assert ids(director) == {o1["id"]}
    assert ids(faculty) == set()

    # assign faculty (director, own program); only Faculty-role users
    r = ok(
        client.post(
            f"{API}/offerings/{o1['id']}/faculty",
            headers=director.headers,
            json={"user_id": faculty.id},
        )
    )
    assert [f["user_id"] for f in r["faculty"]] == [faculty.id]
    assert (
        client.post(
            f"{API}/offerings/{o1['id']}/faculty",
            headers=director.headers,
            json={"user_id": director.id},
        ).status_code
        == 400
    )
    assert (
        client.post(
            f"{API}/offerings/{o2['id']}/faculty",
            headers=director.headers,
            json={"user_id": faculty.id},
        ).status_code
        == 404
    )
    assert ids(faculty) == {o1["id"]}
    assert ids(other_faculty) == set()
    assert (
        client.get(f"{API}/offerings/{o2['id']}", headers=faculty.headers).status_code
        == 404
    )
    # faculty can't edit or assign
    assert (
        client.put(
            f"{API}/offerings/{o1['id']}",
            headers=faculty.headers,
            json={"student_count": 1},
        ).status_code
        == 403
    )
    mine = ok(
        client.get(f"{API}/offerings/", headers=faculty.headers, params={"mine": True})
    )
    assert mine["count"] == 1

    # update student count, then remove faculty (soft) and re-assign
    assert (
        ok(
            client.put(
                f"{API}/offerings/{o1['id']}",
                headers=director.headers,
                json={"student_count": 20},
            )
        )["student_count"]
        == 20
    )
    r = ok(
        client.delete(
            f"{API}/offerings/{o1['id']}/faculty/{faculty.id}", headers=director.headers
        )
    )
    assert r["faculty"] == []
    assert ids(faculty) == set()
    ok(
        client.post(
            f"{API}/offerings/{o1['id']}/faculty",
            headers=director.headers,
            json={"user_id": faculty.id},
        )
    )
    assert ids(faculty) == {o1["id"]}

    # course and semester with active offerings can't be deactivated
    assert (
        client.post(
            f"{API}/courses/{world['c1']['course_id']}/deactivate",
            headers=admin.headers,
        ).status_code
        == 409
    )
    assert (
        client.post(
            f"{API}/semesters/{world['sem']['semester_id']}/deactivate",
            headers=admin.headers,
        ).status_code
        == 409
    )
    ok(client.post(f"{API}/offerings/{o2['id']}/deactivate", headers=admin.headers))
    assert ids(admin) == {o1["id"]}


def test_item_level_rules(
    client: TestClient, admin: Person, faculty: Person, db: Session
) -> None:
    from app.models import InventoryItem, Unit
    from app.services.academic import item_allowed_for_level

    g = db.exec(select(Unit).where(Unit.code == "g")).one()
    item = ok(
        client.post(
            f"{API}/inventory-items/",
            headers=admin.headers,
            json={
                "code": f"lv-{random_lower_string()[:8]}",
                "name": "Level item",
                "base_unit_id": str(g.id),
            },
        )
    )
    assert item["levels"] == []
    url = f"{API}/inventory-items/{item['id']}/levels"
    assert (
        client.put(url, headers=faculty.headers, json={"levels": [1]}).status_code
        == 403
    )
    assert (
        client.put(url, headers=admin.headers, json={"levels": [6]}).status_code == 422
    )
    assert ok(client.put(url, headers=admin.headers, json={"levels": [4, 1, 2, 2]}))[
        "levels"
    ] == [1, 2, 4]
    assert ok(client.put(url, headers=admin.headers, json={"levels": [2, 5]}))[
        "levels"
    ] == [2, 5]
    listed = ok(
        client.get(
            f"{API}/inventory-items/",
            headers=faculty.headers,
            params={"search": item["code"]},
        )
    )
    assert listed["data"][0]["levels"] == [2, 5]

    item_id = db.exec(
        select(InventoryItem.id).where(InventoryItem.code == item["code"])
    ).one()
    db.expire_all()
    assert item_allowed_for_level(db, item_id, 5)
    assert not item_allowed_for_level(db, item_id, 1)
    assert item_allowed_for_level(db, item_id, None)
    ok(client.put(url, headers=admin.headers, json={"levels": []}))
    db.expire_all()
    assert item_allowed_for_level(db, item_id, 1)
