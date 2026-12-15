"""Phase 4: order requests → consolidated order → finalize, export, approve, receive.

The tests run in file order and share one module-scoped world.
"""

import io
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from sqlmodel import Session, select

from app.core.config import settings
from app.models import OrderLineAdjustment, StockLevel
from app.tests.api.routes.test_academic import Person, ok
from app.tests.api.routes.test_master_data import (
    make_item,
    make_supplier,
    pack_id,
    unit_id,
)
from app.tests.utils.utils import random_lower_string

API = settings.API_V1_STR
BAG_G = Decimal("22679.61850")  # 50 lb


@pytest.fixture(scope="module")
def people_(client: TestClient, db: Session) -> dict[str, Person]:
    return {
        "admin": Person(client, db, "Admin"),
        "director": Person(client, db, "Director"),
        "fac1": Person(client, db, "Faculty"),
        "fac2": Person(client, db, "Faculty"),
        "outsider": Person(client, db, "Faculty"),
    }


@pytest.fixture(scope="module")
def w(client: TestClient, db: Session, people_: dict[str, Person]) -> dict[str, Any]:
    """Program run by `director`; L1 North (fac1, 10 students) and L2 South
    (fac2, 8 students); flour with a 50 lb bag at $30, eggs with no supplier."""
    admin, director = people_["admin"], people_["director"]
    h = admin.headers
    tag = random_lower_string()[:6].upper()
    prog = ok(
        client.post(
            f"{API}/programs/",
            headers=h,
            json={"code": f"O{tag}", "name": f"Prog {tag}"},
        )
    )
    ok(
        client.post(
            f"{API}/programs/{prog['id']}/directors",
            headers=h,
            json={"user_id": director.id},
        )
    )
    start = datetime(2300, 1, 1) + timedelta(days=200 * (hash(tag) % 1000))
    sem = ok(
        client.post(
            f"{API}/semesters/",
            headers=h,
            json={
                "semester_name": f"Sem {tag}",
                "start_date": start.date().isoformat(),
                "end_date": (start + timedelta(days=69)).date().isoformat(),
            },
        )
    )
    north = ok(
        client.post(
            f"{API}/locations/", headers=h, json={"location_name": f"North {tag}"}
        )
    )
    south = ok(
        client.post(
            f"{API}/locations/", headers=h, json={"location_name": f"South {tag}"}
        )
    )
    c1 = ok(
        client.post(
            f"{API}/courses/",
            headers=h,
            json={"course_name": f"Basics {tag}", "program_id": prog["id"], "level": 1},
        )
    )
    c2 = ok(
        client.post(
            f"{API}/courses/",
            headers=h,
            json={"course_name": f"Pastry {tag}", "program_id": prog["id"], "level": 2},
        )
    )

    def offering(
        course: dict[str, Any], loc: dict[str, Any], n: int, fac: Person
    ) -> dict[str, Any]:
        o = ok(
            client.post(
                f"{API}/offerings/",
                headers=h,
                json={
                    "semester_id": sem["semester_id"],
                    "course_id": course["course_id"],
                    "location_id": loc["location_id"],
                    "student_count": n,
                    "start_week": 1,
                    "end_week": 5,
                },
            )
        )
        ok(
            client.post(
                f"{API}/offerings/{o['id']}/faculty",
                headers=h,
                json={"user_id": fac.id},
            )
        )
        return o

    o1 = offering(c1, north, 10, people_["fac1"])
    o2 = offering(c2, south, 8, people_["fac2"])

    flour = make_item(client, h, db, "g", name="Flour")
    eggs = make_item(client, h, db, "piece", name="Eggs")
    saffron = make_item(client, h, db, "g", name="Saffron")
    ok(
        client.put(
            f"{API}/inventory-items/{saffron['id']}/levels",
            headers=h,
            json={"levels": [3]},
        )
    )
    si = ok(
        client.post(
            f"{API}/inventory-items/{flour['id']}/supplier-items",
            headers=h,
            json={
                "supplier_id": make_supplier(db, h, client),
                "pack_type_id": pack_id(db, "bag"),
                "inner_count": 1,
                "inner_qty": "50",
                "inner_unit_id": unit_id(db, "lb"),
            },
        )
    )
    ok(
        client.post(
            f"{API}/supplier-items/{si['id']}/prices",
            headers=h,
            json={"unit_price": "30", "effective_from": date.today().isoformat()},
        )
    )
    # 300 g of flour already on hand at North
    ok(
        client.post(
            f"{API}/stock/adjustments",
            headers=h,
            json={
                "item_id": flour["id"],
                "location_id": north["location_id"],
                "qty": "300",
            },
        )
    )
    recipe = ok(
        client.post(
            f"{API}/recipes/",
            headers=people_["fac1"].headers,
            json={"name": f"Bread {tag}"},
        )
    )
    ok(
        client.put(
            f"{API}/recipes/{recipe['id']}/ingredients",
            headers=people_["fac1"].headers,
            json={
                "ingredients": [
                    {
                        "item_id": flour["id"],
                        "qty_per_student": "100",
                        "unit_id": unit_id(db, "g"),
                    },
                    {
                        "item_id": eggs["id"],
                        "qty_per_student": "2",
                        "unit_id": unit_id(db, "piece"),
                    },
                ]
            },
        )
    )
    return {
        "prog": prog,
        "sem": sem,
        "north": north,
        "south": south,
        "o1": o1,
        "o2": o2,
        "flour": flour,
        "eggs": eggs,
        "saffron": saffron,
        "recipe": recipe,
        "state": {},
    }


def open_req(
    client: TestClient, who: Person, offering: dict[str, Any], week: int = 1
) -> Any:
    return client.post(
        f"{API}/order-requests/",
        headers=who.headers,
        json={"offering_id": offering["id"], "week_no": week},
    )


def qty_of(detail: dict[str, Any], item: dict[str, Any]) -> Decimal | None:
    for t in detail["items"]:
        if t["item_id"] == item["id"]:
            return Decimal(t["qty"])
    return None


def board(client: TestClient, who: Person, w: dict[str, Any], week: int = 1) -> Any:
    return client.get(
        f"{API}/orders/board",
        headers=who.headers,
        params={
            "program_id": w["prog"]["id"],
            "semester_id": w["sem"]["semester_id"],
            "week_no": week,
        },
    )


def consolidate(
    client: TestClient, who: Person, w: dict[str, Any], week: int = 1
) -> Any:
    return client.post(
        f"{API}/orders/consolidate",
        headers=who.headers,
        json={
            "program_id": w["prog"]["id"],
            "semester_id": w["sem"]["semester_id"],
            "week_no": week,
        },
    )


def lines_by(order: dict[str, Any]) -> dict[tuple[str, str], dict[str, Any]]:
    return {
        (ln["item_name"], ln["location_name"].split()[0]): ln for ln in order["lines"]
    }


def test_request_access(
    client: TestClient, people_: dict[str, Person], w: dict[str, Any]
) -> None:
    fac1, fac2, outsider, director = (
        people_[k] for k in ("fac1", "fac2", "outsider", "director")
    )
    r = ok(open_req(client, fac1, w["o1"]))
    assert r["status"] == "draft" and r["can_edit"] and r["offering_students"] == 10
    assert (
        ok(open_req(client, fac1, w["o1"]))["id"] == r["id"]
    )  # same week → same request
    assert (
        open_req(client, fac1, w["o1"], week=6).status_code == 400
    )  # course runs weeks 1–5
    assert open_req(client, outsider, w["o1"]).status_code == 403
    assert open_req(client, fac1, w["o2"]).status_code == 403  # not assigned
    assert (
        client.get(
            f"{API}/order-requests/{r['id']}", headers=outsider.headers
        ).status_code
        == 403
    )
    # the Director can create requests for any offering in their programs
    assert ok(open_req(client, director, w["o2"]))["can_edit"] is True
    mine = ok(
        client.get(
            f"{API}/order-requests/",
            headers=fac1.headers,
            params={"semester_id": w["sem"]["semester_id"]},
        )
    )
    assert {x["offering_id"] for x in mine["data"]} == {w["o1"]["id"]}
    w["state"]["r1"] = r["id"]


def test_recipe_lines_recalculate(
    client: TestClient, db: Session, people_: dict[str, Person], w: dict[str, Any]
) -> None:
    fac1 = people_["fac1"]
    url = f"{API}/order-requests/{w['state']['r1']}"
    d = ok(
        client.post(
            f"{url}/recipes",
            headers=fac1.headers,
            json={"recipe_id": w["recipe"]["id"]},
        )
    )
    assert d["recipes"][0]["student_count"] == 10  # defaults to the offering's count
    assert qty_of(d, w["flour"]) == 1000 and qty_of(d, w["eggs"]) == 20
    rr = d["recipes"][0]["id"]
    d = ok(
        client.put(
            f"{url}/recipes/{rr}", headers=fac1.headers, json={"student_count": 5}
        )
    )
    assert qty_of(d, w["flour"]) == 500
    d = ok(client.delete(f"{url}/recipes/{rr}", headers=fac1.headers))
    assert d["items"] == [] and d["recipes"] == []
    d = ok(
        client.post(
            f"{url}/recipes",
            headers=fac1.headers,
            json={"recipe_id": w["recipe"]["id"]},
        )
    )
    assert qty_of(d, w["flour"]) == 1000
    # calculated lines can't be removed by hand
    line = d["items"][0]["lines"][0]
    assert (
        client.delete(f"{url}/lines/{line['id']}", headers=fac1.headers).status_code
        == 400
    )
    # level rule: saffron is for level 3 only, this is a level 1 course
    body = {"item_id": w["saffron"]["id"], "qty": "1", "unit_id": unit_id(db, "g")}
    r = client.post(f"{url}/lines", headers=fac1.headers, json=body)
    assert r.status_code == 400 and "level" in r.json()["detail"]
    # no prices on requests
    assert "price" not in str(d).lower()


def test_submit_return_resubmit(
    client: TestClient, db: Session, people_: dict[str, Person], w: dict[str, Any]
) -> None:
    fac1, director = people_["fac1"], people_["director"]
    url = f"{API}/order-requests/{w['state']['r1']}"
    d = ok(client.post(f"{url}/submit", headers=fac1.headers))
    assert (
        d["status"] == "submitted"
        and not d["can_edit"]
        and d["submitted_by"]["user_id"] == fac1.id
    )
    assert (
        client.post(
            f"{url}/recipes",
            headers=fac1.headers,
            json={"recipe_id": w["recipe"]["id"]},
        ).status_code
        == 400
    )
    assert (
        client.post(
            f"{url}/return", headers=fac1.headers, json={"note": "x"}
        ).status_code
        == 403
    )
    d = ok(
        client.post(
            f"{url}/return", headers=director.headers, json={"note": "Check eggs"}
        )
    )
    assert d["status"] == "returned" and d["return_note"] == "Check eggs"
    assert (
        ok(client.post(f"{url}/submit", headers=fac1.headers))["status"] == "submitted"
    )

    # fac2: 4 students on the recipe plus 1 kg of flour by hand
    fac2 = people_["fac2"]
    r2 = ok(open_req(client, fac2, w["o2"]))
    assert r2["created_by"]["user_id"] == director.id  # the Director opened it earlier
    url2 = f"{API}/order-requests/{r2['id']}"
    assert (
        client.post(f"{url2}/submit", headers=fac2.headers).status_code == 400
    )  # empty
    ok(
        client.post(
            f"{url2}/recipes",
            headers=fac2.headers,
            json={"recipe_id": w["recipe"]["id"], "student_count": 4},
        )
    )
    d = ok(
        client.post(
            f"{url2}/lines",
            headers=fac2.headers,
            json={
                "item_id": w["flour"]["id"],
                "qty": "1",
                "unit_id": unit_id(db, "kg"),
            },
        )
    )
    assert qty_of(d, w["flour"]) == 1400 and qty_of(d, w["eggs"]) == 8
    ok(client.post(f"{url2}/submit", headers=fac2.headers))
    w["state"]["r2"] = r2["id"]


def test_board_and_consolidate(
    client: TestClient, people_: dict[str, Person], w: dict[str, Any]
) -> None:
    director, fac1 = people_["director"], people_["fac1"]
    assert board(client, fac1, w).status_code == 403
    b = ok(board(client, director, w))
    assert [row["request"]["status"] for row in b["rows"]] == ["submitted", "submitted"]
    assert b["order"] is None
    assert consolidate(client, fac1, w).status_code == 403
    order = ok(consolidate(client, director, w))
    lines = lines_by(order)
    north, south = lines[("Flour", "North")], lines[("Flour", "South")]
    assert (
        Decimal(north["requested_qty"]) == 1000
        and Decimal(north["on_hand_used"]) == 300
    )
    assert Decimal(north["net_qty"]) == 700 and Decimal(north["packs"]) == 1
    assert Decimal(south["requested_qty"]) == 1400 and Decimal(south["packs"]) == 1
    assert north["pack_label"].startswith("bag") and Decimal(north["unit_price"]) == 30
    eggs = lines[("Eggs", "North")]
    assert eggs["supplier_name"] is None and Decimal(eggs["packs"]) == 0
    assert Decimal(order["total_cost"]) == 60 and order["request_count"] == 2
    r1 = ok(
        client.get(f"{API}/order-requests/{w['state']['r1']}", headers=fac1.headers)
    )
    assert r1["status"] == "consolidated" and r1["order_id"] == order["id"]
    w["state"]["order"] = order["id"]


def test_adjust_and_rebuild_keeps_adjustment(
    client: TestClient, db: Session, people_: dict[str, Person], w: dict[str, Any]
) -> None:
    director, fac2 = people_["director"], people_["fac2"]
    oid = w["state"]["order"]
    order = ok(client.get(f"{API}/orders/{oid}", headers=director.headers))
    north = lines_by(order)[("Flour", "North")]
    order = ok(
        client.put(
            f"{API}/orders/{oid}/lines/{north['id']}",
            headers=director.headers,
            json={"packs": "2", "note": "Bread fair"},
        )
    )
    assert Decimal(order["total_cost"]) == 90
    assert (
        db.exec(
            select(OrderLineAdjustment).where(
                OrderLineAdjustment.order_line_id == north["id"]
            )
        )
        .one()
        .note
        == "Bread fair"
    )
    # pull fac2's request back out: the order is rebuilt without South
    ok(
        client.post(
            f"{API}/order-requests/{w['state']['r2']}/return",
            headers=director.headers,
            json={"note": "Fewer eggs"},
        )
    )
    order = ok(client.get(f"{API}/orders/{oid}", headers=director.headers))
    assert {k[1] for k in lines_by(order)} == {"North"}
    assert Decimal(lines_by(order)[("Flour", "North")]["packs"]) == 2  # adjustment kept
    ok(
        client.post(
            f"{API}/order-requests/{w['state']['r2']}/submit", headers=fac2.headers
        )
    )
    order = ok(consolidate(client, director, w))
    assert order["id"] == oid and {k[1] for k in lines_by(order)} == {"North", "South"}
    assert lines_by(order)[("Flour", "North")]["manual_adjustment"] is True


def test_finalize_export_approve(
    client: TestClient, people_: dict[str, Person], w: dict[str, Any]
) -> None:
    director, admin, fac1 = people_["director"], people_["admin"], people_["fac1"]
    oid = w["state"]["order"]
    order = ok(client.post(f"{API}/orders/{oid}/finalize", headers=director.headers))
    assert order["status"] == "finalized"
    line = order["lines"][0]
    assert (
        client.put(
            f"{API}/orders/{oid}/lines/{line['id']}",
            headers=director.headers,
            json={"packs": "3", "note": "x"},
        ).status_code
        == 400
    )
    assert consolidate(client, director, w).status_code == 400

    assert (
        client.get(f"{API}/orders/{oid}/export", headers=fac1.headers).status_code
        == 403
    )
    r = client.get(f"{API}/orders/{oid}/export", headers=director.headers)
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
    wb = load_workbook(io.BytesIO(r.content))
    assert (
        wb.sheetnames[0] == "Order" and len(wb.sheetnames) == 3
    )  # order, flour supplier, no supplier
    text = " ".join(
        str(c.value)
        for row in wb["Order"].iter_rows()
        for c in row
        if c.value is not None
    )
    assert "Flour" in text and "L1 North" in text and "L2 South" in text

    assert (
        client.post(f"{API}/orders/{oid}/approve", headers=director.headers).status_code
        == 403
    )
    assert (
        ok(client.post(f"{API}/orders/{oid}/approve", headers=admin.headers))["status"]
        == "purchasing_approved"
    )
    assert (
        client.post(f"{API}/orders/{oid}/cancel", headers=director.headers).status_code
        == 403
    )
    assert (
        ok(client.post(f"{API}/orders/{oid}/mark-ordered", headers=admin.headers))[
            "status"
        ]
        == "ordered"
    )


def test_receive_posts_stock(
    client: TestClient, db: Session, people_: dict[str, Person], w: dict[str, Any]
) -> None:
    director, admin = people_["director"], people_["admin"]
    oid = w["state"]["order"]
    order = ok(client.get(f"{API}/orders/{oid}", headers=admin.headers))
    north = lines_by(order)[("Flour", "North")]
    eggs = lines_by(order)[("Eggs", "North")]
    body = {"lines": [{"line_id": north["id"], "packs": "2"}], "complete": True}
    assert (
        client.post(
            f"{API}/orders/{oid}/receive", headers=director.headers, json=body
        ).status_code
        == 403
    )
    bad = {"lines": [{"line_id": eggs["id"], "packs": "1"}]}
    assert (
        client.post(
            f"{API}/orders/{oid}/receive", headers=admin.headers, json=bad
        ).status_code
        == 400
    )
    order = ok(
        client.post(f"{API}/orders/{oid}/receive", headers=admin.headers, json=body)
    )
    assert order["status"] == "received"
    assert Decimal(lines_by(order)[("Flour", "North")]["received_packs"]) == 2
    db.expire_all()
    level = db.exec(
        select(StockLevel).where(
            StockLevel.item_id == w["flour"]["id"],
            StockLevel.location_id == w["north"]["location_id"],
        )
    ).one()
    assert Decimal(level.on_hand) == 300 + 2 * BAG_G
    assert (
        client.post(
            f"{API}/orders/{oid}/receive", headers=admin.headers, json=body
        ).status_code
        == 400
    )


def test_cancel_releases_requests(
    client: TestClient, people_: dict[str, Person], w: dict[str, Any]
) -> None:
    fac1, director = people_["fac1"], people_["director"]
    r = ok(open_req(client, fac1, w["o1"], week=2))
    url = f"{API}/order-requests/{r['id']}"
    ok(
        client.post(
            f"{url}/recipes",
            headers=fac1.headers,
            json={"recipe_id": w["recipe"]["id"]},
        )
    )
    ok(client.post(f"{url}/submit", headers=fac1.headers))
    order = ok(consolidate(client, director, w, week=2))
    order = ok(
        client.post(f"{API}/orders/{order['id']}/cancel", headers=director.headers)
    )
    assert order["status"] == "cancelled"
    assert ok(client.get(url, headers=fac1.headers))["status"] == "submitted"
    again = ok(consolidate(client, director, w, week=2))
    assert again["id"] != order["id"]
    listed = ok(
        client.get(
            f"{API}/orders/",
            headers=director.headers,
            params={"program_id": w["prog"]["id"]},
        )
    )
    assert {o["id"] for o in listed["data"]} == {w["state"]["order"], again["id"]}
    assert client.get(f"{API}/orders/", headers=fac1.headers).status_code == 403


def test_item_list_level_filter(
    client: TestClient, people_: dict[str, Person], w: dict[str, Any]
) -> None:
    def names(level: int) -> set[str]:
        r = client.get(
            f"{API}/inventory-items/",
            headers=people_["fac1"].headers,
            params={"level": level, "search": w["saffron"]["code"]},
        )
        return {i["name"] for i in ok(r)["data"]}

    assert names(3) == {"Saffron"} and names(1) == set()
