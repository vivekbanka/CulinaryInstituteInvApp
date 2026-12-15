# ruff: noqa: F811  (pytest fixtures imported from test_orders)
"""Phase 5: purchase orders per supplier, consumption, transfers, dashboard.

Reuses the Phase 4 world (test_orders.w): L1 North (10 students) and L2 South
(8 students), bread = 100 g flour + 2 eggs per student, flour in 50 lb bags at $30,
eggs with no supplier, 300 g flour already at North. Tests run in file order.
"""

import io
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any

from fastapi.testclient import TestClient
from openpyxl import load_workbook
from sqlmodel import Session, select

from app.core.config import settings
from app.models import Semesters, StockLevel, SupplierItem, SupplierItemPrice
from app.tests.api.routes.test_academic import Person, ok
from app.tests.api.routes.test_orders import (  # noqa: F401 (fixtures)
    BAG_G,
    consolidate,
    lines_by,
    open_req,
    people_,
    w,
)

API = settings.API_V1_STR


def on_hand(db: Session, item: dict[str, Any], loc: dict[str, Any]) -> Decimal:
    db.expire_all()
    level = db.exec(
        select(StockLevel).where(
            StockLevel.item_id == item["id"],
            StockLevel.location_id == loc["location_id"],
        )
    ).first()
    return Decimal(level.on_hand) if level else Decimal(0)


def generate(client: TestClient, who: Person, w: dict[str, Any]) -> Any:
    return client.post(
        f"{API}/purchase-orders/generate",
        headers=who.headers,
        json={"semester_id": w["sem"]["semester_id"], "week_no": 1},
    )


def test_setup_approved_order(
    client: TestClient, people_: dict[str, Person], w: dict[str, Any]
) -> None:
    director, admin = people_["director"], people_["admin"]
    for fac, off in ((people_["fac1"], w["o1"]), (people_["fac2"], w["o2"])):
        r = ok(open_req(client, fac, off))
        url = f"{API}/order-requests/{r['id']}"
        ok(
            client.post(
                f"{url}/recipes",
                headers=fac.headers,
                json={"recipe_id": w["recipe"]["id"]},
            )
        )
        ok(client.post(f"{url}/submit", headers=fac.headers))
        w["state"].setdefault("requests", []).append(r["id"])
    order = ok(consolidate(client, director, w))
    assert generate(client, admin, w).status_code == 400  # not approved yet
    ok(client.post(f"{API}/orders/{order['id']}/finalize", headers=director.headers))
    ok(client.post(f"{API}/orders/{order['id']}/approve", headers=admin.headers))
    w["state"]["order"] = order["id"]
    by = lines_by(order)
    assert Decimal(by[("Flour", "North")]["packs"]) == 1  # 1000 g − 300 on hand
    assert Decimal(by[("Flour", "South")]["packs"]) == 1  # 800 g


def test_generate_purchase_orders(
    client: TestClient, people_: dict[str, Person], w: dict[str, Any]
) -> None:
    admin, director = people_["admin"], people_["director"]
    assert generate(client, director, w).status_code == 403
    res = ok(generate(client, admin, w))
    assert res["lines_assigned"] == 2 and res["lines_without_supplier"] == 0
    [po] = res["purchase_orders"]
    assert po["status"] == "draft" and po["line_count"] == 2
    assert Decimal(po["total_cost"]) == 60
    again = ok(generate(client, admin, w))
    assert again["lines_assigned"] == 0 and again["purchase_orders"] == []

    detail = ok(client.get(f"{API}/purchase-orders/{po['id']}", headers=admin.headers))
    assert {ln["location_name"].split()[0] for ln in detail["lines"]} == {
        "North",
        "South",
    }
    assert (
        client.get(
            f"{API}/purchase-orders/{po['id']}", headers=director.headers
        ).status_code
        == 403
    )
    r = client.get(f"{API}/purchase-orders/{po['id']}/export", headers=admin.headers)
    assert r.status_code == 200
    ws = load_workbook(io.BytesIO(r.content)).active
    assert ws is not None and ws["A1"].value == f"Purchase order PO-{po['number']}"

    listed = ok(
        client.get(
            f"{API}/purchase-orders/",
            headers=admin.headers,
            params={"semester_id": w["sem"]["semester_id"]},
        )
    )
    assert [p["id"] for p in listed["data"]] == [po["id"]]

    # Cancelling a draft releases its lines; generating again makes a new draft.
    ok(client.post(f"{API}/purchase-orders/{po['id']}/cancel", headers=admin.headers))
    res = ok(generate(client, admin, w))
    [po2] = res["purchase_orders"]
    assert po2["number"] > po["number"] and res["lines_assigned"] == 2
    w["state"]["po"] = po2["id"]


def test_send_marks_order_ordered(
    client: TestClient, people_: dict[str, Person], w: dict[str, Any]
) -> None:
    admin = people_["admin"]
    po_id, oid = w["state"]["po"], w["state"]["order"]
    upd = ok(
        client.put(
            f"{API}/purchase-orders/{po_id}",
            headers=admin.headers,
            json={"expected_date": date.today().isoformat(), "note": "Back door"},
        )
    )
    assert upd["note"] == "Back door"
    sent = ok(client.post(f"{API}/purchase-orders/{po_id}/send", headers=admin.headers))
    assert sent["status"] == "sent" and sent["sent_at"]
    assert (
        client.post(
            f"{API}/purchase-orders/{po_id}/cancel", headers=admin.headers
        ).status_code
        == 400
    )
    order = ok(client.get(f"{API}/orders/{oid}", headers=admin.headers))
    assert order["status"] == "ordered"
    r = client.post(f"{API}/orders/{oid}/cancel", headers=admin.headers)
    assert r.status_code == 400 and "sent" in r.json()["detail"]


def test_consumption(
    client: TestClient, db: Session, people_: dict[str, Person], w: dict[str, Any]
) -> None:
    admin, director, fac1 = people_["admin"], people_["director"], people_["fac1"]
    oid = w["state"]["order"]
    order = ok(client.get(f"{API}/orders/{oid}", headers=admin.headers))
    by = lines_by(order)
    ok(
        client.post(
            f"{API}/orders/{oid}/receive",
            headers=admin.headers,
            json={
                "lines": [
                    {"line_id": by[("Flour", "North")]["id"], "packs": "1"},
                    {"line_id": by[("Flour", "South")]["id"], "packs": "1"},
                ],
                "complete": True,
            },
        )
    )
    po = ok(
        client.get(f"{API}/purchase-orders/{w['state']['po']}", headers=admin.headers)
    )
    assert po["fully_received"]
    north_before = on_hand(db, w["flour"], w["north"])

    params = {"semester_id": w["sem"]["semester_id"]}
    assert client.get(f"{API}/consumption/", headers=fac1.headers).status_code == 403
    rows = ok(
        client.get(f"{API}/consumption/", headers=director.headers, params=params)
    )
    states = {r["request_id"]: r["state"] for r in rows["data"]}
    assert all(states[r] == "upcoming" for r in w["state"]["requests"])
    assert (
        ok(client.post(f"{API}/consumption/run", headers=director.headers))[
            "requests_consumed"
        ]
        == 0
    )

    # Move the semester into the past: week 1 is over and due.
    sem = db.get(Semesters, w["sem"]["semester_id"])
    assert sem is not None
    sem.start_date = datetime.combine(
        date.today() - timedelta(days=30), datetime.min.time()
    )
    db.add(sem)
    db.commit()
    rows = ok(
        client.get(
            f"{API}/consumption/",
            headers=director.headers,
            params={**params, "state": "due"},
        )
    )
    assert {r["request_id"] for r in rows["data"]} >= set(w["state"]["requests"])

    res = ok(client.post(f"{API}/consumption/run", headers=director.headers))
    assert res["requests_consumed"] == 2
    assert res["shortfall_lines"] == 2  # eggs: none in stock at either location
    assert on_hand(db, w["flour"], w["north"]) == north_before - 1000
    assert on_hand(db, w["flour"], w["south"]) == BAG_G - 800

    rows = ok(
        client.get(f"{API}/consumption/", headers=director.headers, params=params)
    )
    mine = [r for r in rows["data"] if r["request_id"] in w["state"]["requests"]]
    assert all(r["state"] == "consumed" and r["shortfall_lines"] == 1 for r in mine)
    assert (
        ok(client.post(f"{API}/consumption/run", headers=admin.headers))[
            "requests_consumed"
        ]
        == 0
    )
    one = client.post(
        f"{API}/consumption/requests/{w['state']['requests'][0]}",
        headers=director.headers,
    )
    assert one.status_code == 400


def test_transfers(
    client: TestClient, db: Session, people_: dict[str, Person], w: dict[str, Any]
) -> None:
    director, fac1 = people_["director"], people_["fac1"]
    north, south, flour = w["north"], w["south"], w["flour"]
    n0, s0 = on_hand(db, flour, north), on_hand(db, flour, south)
    body = {
        "from_location_id": south["location_id"],
        "to_location_id": north["location_id"],
        "note": "Short at North",
        "lines": [{"item_id": flour["id"], "qty": "500"}],
    }
    assert (
        client.post(
            f"{API}/stock/transfers", headers=fac1.headers, json=body
        ).status_code
        == 403
    )
    t = ok(client.post(f"{API}/stock/transfers", headers=director.headers, json=body))
    assert t["from_location_name"] == south["location_name"]
    assert t["lines"][0]["qty"] and Decimal(t["lines"][0]["qty"]) == 500
    assert on_hand(db, flour, north) == n0 + 500
    assert on_hand(db, flour, south) == s0 - 500

    too_much = {**body, "lines": [{"item_id": flour["id"], "qty": str(s0)}]}
    r = client.post(f"{API}/stock/transfers", headers=director.headers, json=too_much)
    assert r.status_code == 422 and "Not enough stock" in r.json()["detail"]
    assert on_hand(db, flour, north) == n0 + 500  # nothing half-posted
    same = {**body, "to_location_id": south["location_id"]}
    assert (
        client.post(
            f"{API}/stock/transfers", headers=director.headers, json=same
        ).status_code
        == 422
    )

    listed = ok(
        client.get(
            f"{API}/stock/transfers",
            headers=fac1.headers,
            params={"location_id": north["location_id"]},
        )
    )
    assert listed["count"] == 1 and listed["data"][0]["id"] == t["id"]


def test_dashboard(
    client: TestClient, db: Session, people_: dict[str, Person], w: dict[str, Any]
) -> None:
    director, admin, fac1 = people_["director"], people_["admin"], people_["fac1"]
    params = {"semester_id": w["sem"]["semester_id"]}
    assert (
        client.get(
            f"{API}/dashboard/costs", headers=fac1.headers, params=params
        ).status_code
        == 403
    )
    rep = ok(
        client.get(f"{API}/dashboard/costs", headers=director.headers, params=params)
    )
    got = {
        (r["week_no"], r["level"], r["location_name"].split()[0]): Decimal(r["cost"])
        for r in rep["rows"]
    }
    assert got == {(1, 1, "North"): 30, (1, 2, "South"): 30}
    assert Decimal(rep["total"]) == 60
    outsider = people_["outsider"]
    assert (
        client.get(
            f"{API}/dashboard/costs", headers=outsider.headers, params=params
        ).status_code
        == 403
    )

    si = db.exec(
        select(SupplierItem).where(SupplierItem.item_id == w["flour"]["id"])
    ).one()
    db.add(
        SupplierItemPrice(
            supplier_item_id=si.id,
            unit_price=Decimal(25),
            effective_from=date.today() - timedelta(days=60),
            effective_to=date.today(),
        )
    )
    db.commit()
    changes: Any = ok(
        client.get(
            f"{API}/dashboard/price-changes",
            headers=admin.headers,
            params={"limit": 200},
        )
    )
    mine = [c for c in changes if c["supplier_item_id"] == str(si.id)]
    assert len(mine) == 1 and Decimal(mine[0]["change_pct"]) == Decimal("20.0")
    assert (
        client.get(f"{API}/dashboard/price-changes", headers=fac1.headers).status_code
        == 403
    )
