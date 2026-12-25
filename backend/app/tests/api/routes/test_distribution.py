# ruff: noqa: F811  (pytest fixtures imported from test_orders)
"""Distribution report: a delivery split by location, then level or event.

World of test_orders.w plus a second course (level 2, 5 students) at North, so two
levels share North's flour: 1000 g (L1) + 500 g (L2) + 200 g (event), of which 300 g
is on hand. Tests run in file order.
"""

import io
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from sqlmodel import Session

from app.core.config import settings
from app.tests.api.routes.test_academic import Person, ok
from app.tests.api.routes.test_events import sem_day
from app.tests.api.routes.test_orders import (  # noqa: F401 (fixtures)
    BAG_G,
    consolidate,
    lines_by,
    open_req,
    people_,
    w,
)

API = settings.API_V1_STR
D = Decimal


def dist(client: TestClient, who: Person, w: dict[str, Any], **extra: Any) -> Any:
    params = {"semester_id": w["sem"]["semester_id"], "week_no": 1} | extra
    return client.get(f"{API}/reports/distribution", headers=who.headers, params=params)


def cell(
    rep: dict[str, Any], loc: dict[str, Any], label: str, item: dict[str, Any]
) -> dict[str, Any]:
    for x in rep["locations"]:
        if x["location_id"] == loc["location_id"]:
            for g in x["groups"]:
                if g["label"] == label:
                    return next(r for r in g["rows"] if r["item_id"] == item["id"])
    raise AssertionError(f"{label} not in report")


def receive(
    client: TestClient, admin: Person, oid: str, packs: dict[str, str], complete: bool
) -> None:
    body = {
        "lines": [{"line_id": k, "packs": v} for k, v in packs.items()],
        "complete": complete,
    }
    ok(client.post(f"{API}/orders/{oid}/receive", headers=admin.headers, json=body))


@pytest.fixture(scope="module")
def ordered(
    client: TestClient, people_: dict[str, Person], w: dict[str, Any]
) -> dict[str, Any]:
    admin, director = people_["admin"], people_["director"]
    o3 = ok(
        client.post(
            f"{API}/offerings/",
            headers=admin.headers,
            json={
                "semester_id": w["sem"]["semester_id"],
                "course_id": w["o2"]["course_id"],
                "location_id": w["north"]["location_id"],
                "student_count": 5,
                "start_week": 1,
                "end_week": 5,
            },
        )
    )
    event = ok(
        client.post(
            f"{API}/events/",
            headers=director.headers,
            json={
                "name": "Gala <A&B>",
                "event_type": "catering",
                "program_id": w["prog"]["id"],
                "location_id": w["north"]["location_id"],
                "event_date": sem_day(w, 1).isoformat(),
                "portions": 2,
            },
        )
    )
    requests = [ok(open_req(client, director, o)) for o in (w["o1"], w["o2"], o3)]
    requests.append(
        ok(client.post(f"{API}/events/{event['id']}/request", headers=director.headers))
    )
    for r in requests:
        url = f"{API}/order-requests/{r['id']}"
        ok(
            client.post(
                f"{url}/recipes",
                headers=director.headers,
                json={"recipe_id": w["recipe"]["id"]},
            )
        )
        ok(client.post(f"{url}/submit", headers=director.headers))
    order = ok(consolidate(client, director, w))
    url = f"{API}/orders/{order['id']}"
    ok(client.post(f"{url}/finalize", headers=director.headers))
    ok(client.post(f"{url}/approve", headers=admin.headers))
    pos = ok(
        client.post(
            f"{API}/purchase-orders/generate",
            headers=admin.headers,
            json={"semester_id": w["sem"]["semester_id"], "week_no": 1},
        )
    )["purchase_orders"]
    for po in pos:
        ok(client.post(f"{API}/purchase-orders/{po['id']}/send", headers=admin.headers))
    by = lines_by(order)
    return {
        "order": order["id"],
        "po": pos[0]["id"],
        "north": by[("Flour", "North")]["id"],
        "south": by[("Flour", "South")]["id"],
    }


def test_nothing_received(
    client: TestClient,
    people_: dict[str, Person],
    w: dict[str, Any],
    ordered: dict[str, Any],  # noqa: ARG001
) -> None:
    rep = ok(dist(client, people_["admin"], w))
    assert rep["orders"] == [] and rep["locations"] == []


def test_short_partial_delivery(
    client: TestClient,
    people_: dict[str, Person],
    w: dict[str, Any],
    ordered: dict[str, Any],
) -> None:
    receive(
        client, people_["admin"], ordered["order"], {ordered["north"]: "0.03"}, False
    )
    rep = ok(dist(client, people_["director"], w))
    assert rep["partial"] is True
    l1 = cell(rep, w["north"], "Level 1", w["flour"])
    l2 = cell(rep, w["north"], "Level 2", w["flour"])
    ev = cell(rep, w["north"], "Event: Gala <A&B>", w["flour"])
    assert [D(x["needed"]) for x in (l1, l2, ev)] == [1000, 500, 200]
    assert sum(D(x["from_stock"]) for x in (l1, l2, ev)) == 300
    arrived = BAG_G * D("0.03")
    assert sum(D(x["from_delivery"]) for x in (l1, l2, ev)) == arrived
    for x in (l1, l2, ev):
        assert x["status"] == "short"
        got = D(x["from_stock"]) + D(x["from_delivery"])
        assert D(x["short"]) == D(x["needed"]) - got
        assert abs(got / D(x["needed"]) - (300 + arrived) / 1700) < D("0.01")
    # South's flour hasn't come, and eggs have no supplier pack to receive
    south = cell(rep, w["south"], "Level 2", w["flour"])
    assert south["status"] == "not_received" and D(south["short"]) == 800
    assert cell(rep, w["north"], "Level 1", w["eggs"])["status"] == "not_received"
    assert all(loc["leftovers"] == [] for loc in rep["locations"])


def test_full_delivery(
    client: TestClient,
    people_: dict[str, Person],
    w: dict[str, Any],
    ordered: dict[str, Any],
) -> None:
    receive(
        client,
        people_["admin"],
        ordered["order"],
        {ordered["north"]: "0.97", ordered["south"]: "1"},
        True,
    )
    rep = ok(dist(client, people_["admin"], w))
    assert rep["partial"] is False
    for label in ("Level 1", "Level 2", "Event: Gala <A&B>"):
        assert cell(rep, w["north"], label, w["flour"])["status"] == "complete"
    left = {x["location_id"]: x["leftovers"] for x in rep["locations"]}
    assert D(left[w["north"]["location_id"]][0]["qty"]) == BAG_G - 1400
    assert D(left[w["south"]["location_id"]][0]["qty"]) == BAG_G - 800


def test_filters(
    client: TestClient,
    people_: dict[str, Person],
    w: dict[str, Any],
    ordered: dict[str, Any],
) -> None:
    admin = people_["admin"]
    north = {"location_id": w["north"]["location_id"]}
    rep = ok(dist(client, admin, w, level="2", **north))
    [loc] = rep["locations"]
    assert [g["label"] for g in loc["groups"]] == ["Level 2"]
    assert loc["groups"][0]["courses"][0]["count"] == 5 and loc["leftovers"] == []
    rep = ok(dist(client, admin, w, level="event"))
    assert [g["is_event"] for x in rep["locations"] for g in x["groups"]] == [True]
    assert dist(client, admin, w, level="9").status_code == 422

    # One purchase order: only its items, semester and week come from it
    r = client.get(
        f"{API}/reports/distribution",
        headers=admin.headers,
        params={"purchase_order_id": ordered["po"]},
    )
    rep = ok(r)
    assert rep["week_no"] == 1 and rep["purchase_order_number"]
    items = {
        r["item_id"] for x in rep["locations"] for g in x["groups"] for r in g["rows"]
    }
    assert items == {w["flour"]["id"]}


def test_access(
    client: TestClient,
    db: Session,
    people_: dict[str, Person],
    w: dict[str, Any],
    ordered: dict[str, Any],
) -> None:
    assert dist(client, people_["fac1"], w).status_code == 403
    other = Person(client, db, "Director")  # directs no program
    assert dist(client, other, w).status_code == 403
    assert dist(client, other, w, program_id=w["prog"]["id"]).status_code == 403
    director = people_["director"]
    assert ok(dist(client, director, w, program_id=w["prog"]["id"]))["locations"]
    po = {"purchase_order_id": ordered["po"]}
    assert dist(client, director, w, **po).status_code == 403
    r = client.get(f"{API}/reports/distribution", headers=director.headers)
    assert r.status_code == 400


def test_export(
    client: TestClient,
    people_: dict[str, Person],
    w: dict[str, Any],
    ordered: dict[str, Any],  # noqa: ARG001
) -> None:
    def export(who: Person, fmt: str) -> Any:
        return client.get(
            f"{API}/reports/distribution/export",
            headers=who.headers,
            params={
                "semester_id": w["sem"]["semester_id"],
                "week_no": 1,
                "format": fmt,
            },
        )

    r = export(people_["director"], "xlsx")
    assert r.status_code == 200 and "spreadsheetml" in r.headers["content-type"]
    wb = load_workbook(io.BytesIO(r.content))
    assert wb.sheetnames[0] == "Summary" and len(wb.sheetnames) == 3
    ws = wb[w["north"]["location_name"]]
    first = [c.value for c in ws["A"]]
    assert "Return to storage" in first and "Level 1" in first
    r = export(people_["director"], "pdf")
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf"
    assert r.content.startswith(b"%PDF") and ".pdf" in r.headers["content-disposition"]
    assert export(people_["fac1"], "pdf").status_code == 403
