"""Course plans: week → recipes per course; new requests are pre-filled from them."""

# ruff: noqa: F811 (pytest fixtures imported from test_orders are used as arguments)

from decimal import Decimal
from typing import Any

from fastapi.testclient import TestClient

from app.core.config import settings
from app.tests.api.routes.test_academic import Person, ok
from app.tests.api.routes.test_orders import (  # noqa: F401 (fixtures)
    open_req,
    people_,
    qty_of,
    w,
)

API = settings.API_V1_STR


def plan_url(w: dict[str, Any], week: int | None = None) -> str:
    base = f"{API}/courses/{w['o1']['course_id']}/plan"
    return base if week is None else f"{base}/{week}"


def test_plan_edit_rights(
    client: TestClient, people_: dict[str, Person], w: dict[str, Any]
) -> None:
    body = {"recipe_ids": [w["recipe"]["id"]]}
    r = client.put(plan_url(w, 1), headers=people_["fac1"].headers, json=body)
    assert r.status_code == 403
    plan = ok(client.get(plan_url(w), headers=people_["fac1"].headers))
    assert plan["can_edit"] is False
    assert plan["recipes"] == []
    assert plan["weeks"] == 5  # offerings run weeks 1–5


def test_director_sets_week(
    client: TestClient, people_: dict[str, Person], w: dict[str, Any]
) -> None:
    h = people_["director"].headers
    body = {"recipe_ids": [w["recipe"]["id"], w["recipe"]["id"]]}  # duplicate ignored
    plan = ok(client.put(plan_url(w, 1), headers=h, json=body))
    assert plan["can_edit"] is True
    assert [(p["week_no"], p["recipe_id"]) for p in plan["recipes"]] == [
        (1, w["recipe"]["id"])
    ]
    # setting the same week again keeps one row
    plan = ok(client.put(plan_url(w, 1), headers=h, json=body))
    assert len(plan["recipes"]) == 1


def test_bad_input(
    client: TestClient, people_: dict[str, Person], w: dict[str, Any]
) -> None:
    h = people_["director"].headers
    assert client.put(plan_url(w, 0), headers=h, json={}).status_code == 400
    r = client.put(
        plan_url(w, 2),
        headers=h,
        json={"recipe_ids": ["00000000-0000-0000-0000-000000000000"]},
    )
    assert r.status_code == 400


def test_new_request_is_prefilled(
    client: TestClient, people_: dict[str, Person], w: dict[str, Any]
) -> None:
    fac1 = people_["fac1"]
    req = ok(open_req(client, fac1, w["o1"], week=1))
    assert req["course_week"] == 1
    assert req["plan_recipe_ids"] == [w["recipe"]["id"]]
    assert [(x["recipe_id"], x["student_count"]) for x in req["recipes"]] == [
        (w["recipe"]["id"], 10)
    ]
    assert qty_of(req, w["flour"]) == Decimal("1000")  # 100 g × 10 students
    w["state"]["plan_req"] = req

    week2 = ok(open_req(client, fac1, w["o1"], week=2))
    assert week2["recipes"] == [] and week2["plan_recipe_ids"] == []


def test_apply_plan_readds_removed(
    client: TestClient, people_: dict[str, Person], w: dict[str, Any]
) -> None:
    h = people_["fac1"].headers
    req = w["state"]["plan_req"]
    rr = req["recipes"][0]["id"]
    req = ok(client.delete(f"{API}/order-requests/{req['id']}/recipes/{rr}", headers=h))
    assert req["recipes"] == []
    req = ok(client.post(f"{API}/order-requests/{req['id']}/apply-plan", headers=h))
    assert [x["recipe_id"] for x in req["recipes"]] == [w["recipe"]["id"]]
    # applying again adds nothing
    req = ok(client.post(f"{API}/order-requests/{req['id']}/apply-plan", headers=h))
    assert len(req["recipes"]) == 1
    # someone else's offering: no access
    r = client.post(
        f"{API}/order-requests/{req['id']}/apply-plan",
        headers=people_["outsider"].headers,
    )
    assert r.status_code == 403


def test_clear_week(
    client: TestClient, people_: dict[str, Person], w: dict[str, Any]
) -> None:
    plan = ok(
        client.put(
            plan_url(w, 1), headers=people_["director"].headers, json={"recipe_ids": []}
        )
    )
    assert plan["recipes"] == []


def from_plans(client: TestClient, who: Person, w: dict[str, Any], week: int) -> Any:
    return client.post(
        f"{API}/orders/from-plans",
        headers=who.headers,
        json={
            "program_id": w["prog"]["id"],
            "semester_id": w["sem"]["semester_id"],
            "week_no": week,
        },
    )


def test_from_plans_builds_the_week(
    client: TestClient, people_: dict[str, Person], w: dict[str, Any]
) -> None:
    director = people_["director"]
    for o in (w["o1"], w["o2"]):
        ok(
            client.put(
                f"{API}/courses/{o['course_id']}/plan/3",
                headers=director.headers,
                json={"recipe_ids": [w["recipe"]["id"]]},
            )
        )
    assert from_plans(client, people_["fac1"], w, 3).status_code == 403

    res = ok(from_plans(client, director, w, 3))
    assert len(res["created"]) == 2 and not res["errors"]
    # both levels are in the consolidated order: 100 g flour × (10 + 8) students
    order = ok(
        client.post(
            f"{API}/orders/consolidate",
            headers=director.headers,
            json={
                "program_id": w["prog"]["id"],
                "semester_id": w["sem"]["semester_id"],
                "week_no": 3,
            },
        )
    )
    flour = [ln for ln in order["lines"] if ln["item_id"] == w["flour"]["id"]]
    assert sum(Decimal(ln["requested_qty"]) for ln in flour) == Decimal("1800")

    # running it again leaves the requests alone
    res = ok(from_plans(client, director, w, 3))
    assert res["created"] == [] and len(res["already"]) == 2


def test_from_plans_leaves_drafts_and_reports_no_plan(
    client: TestClient, people_: dict[str, Person], w: dict[str, Any]
) -> None:
    director = people_["director"]
    ok(open_req(client, people_["fac1"], w["o1"], week=4))  # faculty draft
    res = ok(from_plans(client, director, w, 4))
    assert len(res["drafts_left"]) == 1
    assert len(res["no_plan"]) == 1  # o2's course has nothing planned for week 4
    assert res["created"] == []
