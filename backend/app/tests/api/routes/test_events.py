# ruff: noqa: F811  (pytest fixtures imported from test_orders)
"""Ad-hoc events ordered with their program's weekly order (plans/event-orders.md).

Reuses the Phase 4 world (test_orders.w): L1 North (fac1, 10 students), L2 South
(fac2, 8 students), bread = 100 g flour + 2 eggs per student, flour in 50 lb bags at
$30, eggs with no supplier, saffron allowed only at level 3, 300 g flour at North.
The semester has 10 weeks. Tests run in file order.
"""

import io
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from fastapi.testclient import TestClient
from openpyxl import load_workbook
from sqlmodel import Session, select

from app.core.config import settings
from app.models import StockTransaction
from app.tests.api.routes.test_academic import Person, ok
from app.tests.api.routes.test_master_data import unit_id
from app.tests.api.routes.test_orders import (  # noqa: F401 (fixtures)
    BAG_G,
    consolidate,
    lines_by,
    open_req,
    people_,
    w,
)

API = settings.API_V1_STR


def sem_day(w: dict[str, Any], week: int, day: int = 2) -> date:
    start = date.fromisoformat(w["sem"]["start_date"][:10])
    return start + timedelta(days=7 * (week - 1) + day)


def new_event(
    client: TestClient,
    who: Person,
    w: dict[str, Any],
    week: int,
    loc: str = "north",
    **extra: Any,
) -> Any:
    body = {
        "name": f"Event wk{week} {loc}",
        "event_type": "open_house",
        "program_id": w["prog"]["id"],
        "location_id": w[loc]["location_id"],
        "event_date": sem_day(w, week).isoformat(),
        "portions": 20,
        "budget": "25",
    } | extra
    return client.post(f"{API}/events/", headers=who.headers, json=body)


def order_of(client: TestClient, who: Person, w: dict[str, Any], week: int) -> Any:
    board = ok(
        client.get(
            f"{API}/orders/board",
            headers=who.headers,
            params={
                "program_id": w["prog"]["id"],
                "semester_id": w["sem"]["semester_id"],
                "week_no": week,
            },
        )
    )
    return board


def test_create_event(
    client: TestClient, people_: dict[str, Person], w: dict[str, Any], db: Session
) -> None:
    director, fac1 = people_["director"], people_["fac1"]
    other_director = Person(client, db, "Director")
    assert new_event(client, fac1, w, 2).status_code == 403
    assert new_event(client, other_director, w, 2).status_code == 403
    # outside every semester week
    r = new_event(client, director, w, 2, event_date="1990-01-01")
    assert r.status_code == 400 and "semester" in r.json()["detail"]
    # need-by after the event
    r = new_event(
        client,
        director,
        w,
        2,
        need_by_date=(sem_day(w, 2) + timedelta(days=1)).isoformat(),
    )
    assert r.status_code == 400

    ev = ok(new_event(client, director, w, 2))
    assert ev["week_no"] == 2 and ev["status"] == "planned"
    assert ev["need_by_date"] == ev["event_date"]
    assert ev["can_manage"] and ev["can_request"]
    assert Decimal(ev["cost"]) == 0  # Director sees prices
    # need-by a week earlier moves the order week
    early = ok(
        new_event(
            client,
            director,
            w,
            3,
            loc="south",
            need_by_date=sem_day(w, 2).isoformat(),
        )
    )
    assert early["week_no"] == 2
    ok(client.post(f"{API}/events/{early['id']}/cancel", headers=director.headers))
    w["state"]["event"] = ev


def test_staff_and_request(
    client: TestClient, people_: dict[str, Person], w: dict[str, Any], db: Session
) -> None:
    director, fac1, fac2 = people_["director"], people_["fac1"], people_["fac2"]
    ev = w["state"]["event"]
    url = f"{API}/events/{ev['id']}"
    assert client.get(url, headers=fac1.headers).status_code == 403
    assert client.post(f"{url}/request", headers=fac1.headers).status_code == 403
    listed = ok(client.get(f"{API}/events/", headers=fac1.headers))
    assert ev["id"] not in {e["id"] for e in listed["data"]}

    # only Faculty can be staff
    r = client.put(
        f"{url}/staff", headers=director.headers, json={"user_ids": [director.id]}
    )
    assert r.status_code == 400
    ok(
        client.put(
            f"{url}/staff", headers=director.headers, json={"user_ids": [fac1.id]}
        )
    )
    assert (
        client.put(
            f"{url}/staff", headers=fac1.headers, json={"user_ids": []}
        ).status_code
        == 403
    )
    mine = ok(
        client.get(f"{API}/events/", headers=fac1.headers, params={"upcoming": True})
    )
    row = next(e for e in mine["data"] if e["id"] == ev["id"])
    assert row["cost"] is None and row["can_request"] and not row["can_manage"]
    assert client.get(f"{url}/cost", headers=fac1.headers).status_code == 403
    assert client.post(f"{url}/request", headers=fac2.headers).status_code == 403

    req = ok(client.post(f"{url}/request", headers=fac1.headers))
    assert req["event_id"] == ev["id"] and req["offering_id"] is None
    assert req["week_no"] == 2 and req["offering_students"] == 20
    assert req["course_name"] == ev["name"] and req["course_level"] is None
    rurl = f"{API}/order-requests/{req['id']}"
    # recipes default to the event's portions
    d = ok(
        client.post(
            f"{rurl}/recipes",
            headers=fac1.headers,
            json={"recipe_id": w["recipe"]["id"]},
        )
    )
    assert d["recipes"][0]["student_count"] == 20
    # no level rules on events: saffron (level 3 only) is fine
    ok(
        client.post(
            f"{rurl}/lines",
            headers=fac1.headers,
            json={
                "item_id": w["saffron"]["id"],
                "qty": "5",
                "unit_id": unit_id(db, "g"),
            },
        )
    )
    # opening again returns the same request; no course plan for events
    assert ok(client.post(f"{url}/request", headers=fac1.headers))["id"] == req["id"]
    assert client.post(f"{rurl}/apply-plan", headers=fac1.headers).status_code == 400

    cost = ok(client.get(f"{url}/cost", headers=director.headers))
    assert cost["kind"] == "estimated" and cost["unpriced_lines"] == 2  # eggs, saffron
    flour_est = Decimal(2000) / BAG_G * 30
    assert abs(Decimal(cost["total"]) - flour_est) < Decimal("0.01")
    w["state"]["event_request"] = req["id"]


def test_event_joins_weekly_order(
    client: TestClient, people_: dict[str, Person], w: dict[str, Any]
) -> None:
    director, fac1 = people_["director"], people_["fac1"]
    ev = w["state"]["event"]
    course = ok(open_req(client, fac1, w["o1"], week=2))
    curl = f"{API}/order-requests/{course['id']}"
    if not course["recipes"]:
        ok(
            client.post(
                f"{curl}/recipes",
                headers=fac1.headers,
                json={"recipe_id": w["recipe"]["id"]},
            )
        )
    ok(client.post(f"{curl}/submit", headers=fac1.headers))
    sub = ok(
        client.post(
            f"{API}/order-requests/{w['state']['event_request']}/submit",
            headers=fac1.headers,
        )
    )
    assert sub["status"] == "submitted"
    assert (
        ok(client.get(f"{API}/events/{ev['id']}", headers=director.headers))["status"]
        == "requested"
    )

    board = order_of(client, director, w, 2)
    assert [e["event_id"] for e in board["events"]] == [ev["id"]]
    assert board["events"][0]["request"]["status"] == "submitted"

    order = ok(consolidate(client, director, w, week=2))
    assert order["request_count"] == 2
    lines = lines_by(order)
    flour = lines[("Flour", "North")]
    # 10 students + 20 portions, one line, packs rounded together
    assert Decimal(flour["requested_qty"]) == 3000
    assert Decimal(flour["packs"]) == 1
    assert flour["events"] == [ev["name"]]
    assert lines[("Saffron", "North")]["events"] == [ev["name"]]
    w["state"]["order2"] = order["id"]

    cost = ok(client.get(f"{API}/events/{ev['id']}/cost", headers=director.headers))
    assert cost["kind"] == "actual"
    assert Decimal(cost["total"]) == Decimal("20.00")  # 2000 of 3000 g × $30
    assert Decimal(cost["per_portion"]) == Decimal("1.00")
    assert not cost["over_budget"]
    xl = client.get(f"{API}/events/{ev['id']}/cost/export", headers=director.headers)
    assert xl.status_code == 200
    ws = load_workbook(io.BytesIO(xl.content)).active
    assert ws is not None and ws["A1"].value.startswith(ev["name"])

    dash = ok(
        client.get(
            f"{API}/dashboard/costs",
            headers=director.headers,
            params={
                "semester_id": w["sem"]["semester_id"],
                "program_id": w["prog"]["id"],
            },
        )
    )
    ev_rows = [r for r in dash["rows"] if r["is_event"] and r["week_no"] == 2]
    assert sum(Decimal(r["cost"]) for r in ev_rows) == Decimal("20.00")

    xl = client.get(f"{API}/orders/{order['id']}/export", headers=director.headers)
    assert xl.status_code == 200
    sheet = load_workbook(io.BytesIO(xl.content)).active
    assert sheet is not None
    values = [str(c.value) for row in sheet.iter_rows(max_row=6) for c in row]
    assert any(v.startswith("Events North") for v in values)


def test_week_order_not_draft(
    client: TestClient, people_: dict[str, Person], w: dict[str, Any]
) -> None:
    director = people_["director"]
    ev = w["state"]["event"]
    # the request is on the order: the order week can't change
    r = client.put(
        f"{API}/events/{ev['id']}",
        headers=director.headers,
        json={"need_by_date": sem_day(w, 1).isoformat()},
    )
    assert r.status_code == 400
    # other fields still can
    upd = ok(
        client.put(
            f"{API}/events/{ev['id']}", headers=director.headers, json={"portions": 25}
        )
    )
    assert upd["portions"] == 25 and upd["week_no"] == 2

    ok(
        client.post(
            f"{API}/orders/{w['state']['order2']}/finalize", headers=director.headers
        )
    )
    r = new_event(client, director, w, 2, loc="south")
    assert r.status_code == 400
    assert "finalized" in r.json()["detail"] and "week 1" in r.json()["detail"]
    # cancelling needs the order back in draft
    r = client.post(f"{API}/events/{ev['id']}/cancel", headers=director.headers)
    assert r.status_code == 400 and "draft" in r.json()["detail"]


def test_cancel_takes_request_out(
    client: TestClient, people_: dict[str, Person], w: dict[str, Any], db: Session
) -> None:
    """An event alone in week 3: consolidate, cancel, the order empties."""
    director = people_["director"]
    ev = ok(new_event(client, director, w, 3, loc="south", name="Gala"))
    req = ok(client.post(f"{API}/events/{ev['id']}/request", headers=director.headers))
    rurl = f"{API}/order-requests/{req['id']}"
    ok(
        client.post(
            f"{rurl}/lines",
            headers=director.headers,
            json={
                "item_id": w["flour"]["id"],
                "qty": "1",
                "unit_id": unit_id(db, "kg"),
            },
        )
    )
    ok(client.post(f"{rurl}/submit", headers=director.headers))
    order = ok(consolidate(client, director, w, week=3))
    assert lines_by(order)[("Flour", "South")]["events"] == ["Gala"]

    done = ok(client.post(f"{API}/events/{ev['id']}/cancel", headers=director.headers))
    assert done["status"] == "cancelled" and done["request_id"] is None
    after = ok(client.get(f"{API}/orders/{order['id']}", headers=director.headers))
    assert after["lines"] == [] and after["requests"] == []
    assert order_of(client, director, w, 3)["events"] == []
    # cancelled events are read-only
    assert (
        client.put(
            f"{API}/events/{ev['id']}", headers=director.headers, json={"portions": 1}
        ).status_code
        == 400
    )
    assert client.post(f"{rurl}/submit", headers=director.headers).status_code == 403


def test_event_consumption(
    client: TestClient, people_: dict[str, Person], w: dict[str, Any], db: Session
) -> None:
    director, admin = people_["director"], people_["admin"]
    ev = w["state"]["event"]
    oid = w["state"]["order2"]
    ok(client.post(f"{API}/orders/{oid}/approve", headers=admin.headers))
    ok(client.post(f"{API}/orders/{oid}/mark-ordered", headers=admin.headers))
    rows = ok(
        client.get(
            f"{API}/consumption/",
            headers=director.headers,
            params={"semester_id": w["sem"]["semester_id"]},
        )
    )["data"]
    row = next(r for r in rows if r["event_id"] == ev["id"])
    assert row["course_name"] == ev["name"] and row["week_ends"] == ev["event_date"]
    assert row["state"] == "upcoming"

    res = ok(
        client.post(
            f"{API}/consumption/requests/{w['state']['event_request']}",
            headers=director.headers,
        )
    )
    assert res["requests_consumed"] == 1
    assert (
        ok(client.get(f"{API}/events/{ev['id']}", headers=director.headers))["status"]
        == "done"
    )
    db.expire_all()
    txns = db.exec(
        select(StockTransaction).where(
            StockTransaction.ref_id == w["state"]["event_request"]
        )
    ).all()
    assert txns and all(t.note == f"Event: {ev['name']}" for t in txns)
    assert all(str(t.location_id) == w["north"]["location_id"] for t in txns)
    r = client.post(f"{API}/events/{ev['id']}/cancel", headers=director.headers)
    assert r.status_code == 400
