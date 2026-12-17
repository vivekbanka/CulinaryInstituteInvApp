"""Program report: per item quantities, packs, price and cost over a week range."""

# ruff: noqa: F811 (pytest fixtures imported from test_orders are used as arguments)

import io
from decimal import Decimal
from typing import Any

from fastapi.testclient import TestClient
from openpyxl import load_workbook

from app.core.config import settings
from app.tests.api.routes.test_academic import Person, ok
from app.tests.api.routes.test_course_plans import from_plans
from app.tests.api.routes.test_orders import (  # noqa: F401 (fixtures)
    consolidate,
    people_,
    w,
)

API = settings.API_V1_STR


def report(client: TestClient, who: Person, w: dict[str, Any], **weeks: int) -> Any:
    return client.get(
        f"{API}/reports/program",
        headers=who.headers,
        params={
            "program_id": w["prog"]["id"],
            "semester_id": w["sem"]["semester_id"],
            **weeks,
        },
    )


def row_of(rep: dict[str, Any], item: dict[str, Any]) -> dict[str, Any]:
    for cat in rep["categories"]:
        for r in cat["rows"]:
            if r["item_id"] == item["id"]:
                return r
    raise AssertionError(f"{item['name']} not in report")


def test_program_report(
    client: TestClient, people_: dict[str, Person], w: dict[str, Any]
) -> None:
    director = people_["director"]
    for week in (2, 3):
        for o in (w["o1"], w["o2"]):
            ok(
                client.put(
                    f"{API}/courses/{o['course_id']}/plan/{week}",
                    headers=director.headers,
                    json={"recipe_ids": [w["recipe"]["id"]]},
                )
            )
        ok(from_plans(client, director, w, week))
        ok(consolidate(client, director, w, week))

    rep = ok(report(client, director, w, week_from=2, week_to=3))
    assert [o["week_no"] for o in rep["orders"]] == [2, 3]
    flour = row_of(rep, w["flour"])
    # 100 g × (10 + 8) students × 2 weeks
    assert Decimal(flour["requested_qty"]) == Decimal("3600")
    assert flour["weeks"] == [2, 3]
    assert Decimal(flour["packs"]) > 0
    assert Decimal(flour["cost"]) == Decimal(flour["packs"]) * 30
    assert Decimal(flour["unit_price"]) == Decimal("30.00")
    eggs = row_of(rep, w["eggs"])  # no supplier: no price, no cost
    assert eggs["cost"] is None and eggs["supplier_name"] is None
    assert Decimal(rep["total"]) == sum(Decimal(c["cost"]) for c in rep["categories"])
    assert Decimal(rep["total"]) >= Decimal(flour["cost"])

    one = ok(report(client, people_["admin"], w, week_from=3, week_to=3))
    assert Decimal(row_of(one, w["flour"])["requested_qty"]) == Decimal("1800")

    assert report(client, people_["fac1"], w).status_code == 403
    assert report(client, people_["outsider"], w).status_code == 403
    assert report(client, director, w, week_from=4, week_to=2).status_code == 400

    r = client.get(
        f"{API}/reports/program/export",
        headers=director.headers,
        params={
            "program_id": w["prog"]["id"],
            "semester_id": w["sem"]["semester_id"],
            "week_from": 2,
            "week_to": 3,
        },
    )
    assert r.status_code == 200
    assert "spreadsheetml" in r.headers["content-type"]
    ws = load_workbook(io.BytesIO(r.content)).active
    assert ws is not None
    assert "quantities and cost" in str(ws["A1"].value)
    names = [c.value for c in ws["B"]]
    assert w["flour"]["name"] in names
