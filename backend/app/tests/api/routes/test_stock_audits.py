"""Monthly stock audit: snapshot, blind counts, reasons, review, posting."""

# ruff: noqa: F811 (pytest fixtures imported from test_orders are used as arguments)

from datetime import date
from decimal import Decimal
from typing import Any

from fastapi.testclient import TestClient
from sqlmodel import Session

from app.core.config import settings
from app.services.stock_audit import create_monthly_audits
from app.tests.api.routes.test_academic import Person, ok
from app.tests.api.routes.test_orders import (  # noqa: F401 (fixtures)
    people_,
    w,
)

API = settings.API_V1_STR
AUD = f"{API}/stock-audits"


def on_hand(
    client: TestClient, who: Person, item: dict[str, Any], loc: dict[str, Any]
) -> Decimal:
    rows = ok(
        client.get(
            f"{API}/stock/",
            headers=who.headers,
            params={"location_id": loc["location_id"], "limit": 500},
        )
    )["data"]
    return next(
        (Decimal(r["on_hand"]) for r in rows if r["item_id"] == item["id"]), Decimal(0)
    )


def line_of(audit: dict[str, Any], item: dict[str, Any]) -> dict[str, Any]:
    return next(ln for ln in audit["lines"] if ln["item_id"] == item["id"])


def count(
    client: TestClient, who: Person, audit_id: str, *lines: dict[str, Any]
) -> Any:
    return client.put(
        f"{AUD}/{audit_id}/lines", headers=who.headers, json={"lines": list(lines)}
    )


def test_monthly_audit_flow(
    client: TestClient, db: Session, people_: dict[str, Person], w: dict[str, Any]
) -> None:
    director, admin, fac = people_["director"], people_["admin"], people_["fac1"]
    admin2 = Person(client, db, "Admin")
    other_director = Person(client, db, "Director")  # directs no program
    north, flour, eggs = w["north"], w["flour"], w["eggs"]
    body = {
        "location_id": north["location_id"],
        "period": date.today().isoformat(),
        "blind": True,
    }

    assert client.get(f"{AUD}/", headers=fac.headers).status_code == 403
    assert (
        client.post(f"{AUD}/", headers=other_director.headers, json=body).status_code
        == 403
    )

    audit = ok(client.post(f"{AUD}/", headers=director.headers, json=body))
    assert audit["status"] == "draft" and audit["period"].endswith("-01")
    assert (
        client.post(f"{AUD}/", headers=director.headers, json=body).status_code == 409
    )
    aid = audit["id"]

    # snapshot: flour has 300 g on hand at North; blind hides it from the counter
    audit = ok(client.post(f"{AUD}/{aid}/start", headers=director.headers))
    assert audit["status"] == "counting" and audit["expected_hidden"] is True
    assert line_of(audit, flour)["expected_qty"] is None
    seen = ok(client.get(f"{AUD}/{aid}", headers=admin.headers))
    assert Decimal(line_of(seen, flour)["expected_qty"]) == 300

    # eggs found on the shelf: added by hand, expected 0
    audit = ok(
        client.post(
            f"{AUD}/{aid}/lines", headers=director.headers, json={"item_id": eggs["id"]}
        )
    )
    assert line_of(audit, eggs)["added_by_hand"] is True
    assert (
        client.post(f"{AUD}/{aid}/submit", headers=director.headers).status_code == 409
    )  # uncounted

    ok(
        count(
            client,
            director,
            aid,
            {"item_id": flour["id"], "counted_qty": "200"},
            {"item_id": eggs["id"], "counted_qty": "12"},
        )
    )
    # eggs: +12 with no cost → needs a reason; flour: −100 g is −33 % but only cents
    r = client.post(f"{AUD}/{aid}/submit", headers=director.headers)
    assert r.status_code == 409 and "reason" in r.json()["detail"]
    ok(
        count(
            client,
            director,
            aid,
            {"item_id": flour["id"], "counted_qty": "200"},
            {
                "item_id": eggs["id"],
                "counted_qty": "12",
                "reason_code": "receiving_error",
            },
        )
    )
    audit = ok(client.post(f"{AUD}/{aid}/submit", headers=director.headers))
    assert audit["status"] == "submitted" and audit["expected_hidden"] is False
    fl = line_of(audit, flour)
    assert Decimal(fl["variance"]) == -100 and fl["needs_reason"] is False
    assert Decimal(fl["value"]) < 0 and line_of(audit, eggs)["needs_reason"] is True

    # only approvers review; return it, then the admin recounts and submits
    assert (
        client.post(f"{AUD}/{aid}/approve", headers=director.headers).status_code == 403
    )
    audit = ok(
        client.post(
            f"{AUD}/{aid}/return", headers=admin.headers, json={"note": "Recount eggs"}
        )
    )
    assert audit["status"] == "counting" and audit["review_note"] == "Recount eggs"
    ok(client.post(f"{AUD}/{aid}/submit", headers=admin.headers))
    r = client.post(f"{AUD}/{aid}/approve", headers=admin.headers)
    assert r.status_code == 409 and "other than" in r.json()["detail"]

    # 50 g wasted after the snapshot: posting keeps that movement
    ok(
        client.post(
            f"{API}/stock/adjustments",
            headers=admin.headers,
            json={
                "item_id": flour["id"],
                "location_id": north["location_id"],
                "qty": "-50",
                "txn_type": "waste",
            },
        )
    )
    eggs_before = on_hand(client, admin, eggs, north)
    audit = ok(client.post(f"{AUD}/{aid}/approve", headers=admin2.headers))
    assert audit["status"] == "posted" and audit["posted_by_name"]
    assert on_hand(client, admin, flour, north) == 150  # 300 − 50 waste − 100 audit
    assert on_hand(client, admin, eggs, north) == eggs_before + 12
    assert Decimal(line_of(audit, flour)["posted_qty"]) == -100

    # posted audits are read-only
    assert (
        count(
            client, admin, aid, {"item_id": flour["id"], "counted_qty": "1"}
        ).status_code
        == 409
    )
    assert client.post(f"{AUD}/{aid}/cancel", headers=admin.headers).status_code == 409

    listing = ok(
        client.get(
            f"{AUD}/",
            headers=director.headers,
            params={"location_id": north["location_id"]},
        )
    )
    assert any(a["id"] == aid for a in listing["data"])
    assert client.get(f"{AUD}/{aid}", headers=other_director.headers).status_code == 404

    r = client.get(f"{AUD}/{aid}/export", headers=director.headers)
    assert r.status_code == 200 and "spreadsheetml" in r.headers["content-type"]


def test_cancel_and_spot_count_rules(
    client: TestClient, people_: dict[str, Person], w: dict[str, Any]
) -> None:
    director, admin = people_["director"], people_["admin"]
    south = w["south"]
    a = ok(
        client.post(
            f"{AUD}/",
            headers=director.headers,
            json={
                "location_id": south["location_id"],
                "period": date.today().isoformat(),
            },
        )
    )
    assert a["blind"] is False
    ok(client.post(f"{AUD}/{a['id']}/start", headers=director.headers))
    a = ok(client.post(f"{AUD}/{a['id']}/cancel", headers=director.headers))
    assert a["status"] == "cancelled"
    # a cancelled audit frees the month
    ok(
        client.post(
            f"{AUD}/",
            headers=director.headers,
            json={
                "location_id": south["location_id"],
                "period": date.today().isoformat(),
            },
        )
    )
    due = ok(client.get(f"{AUD}/due", headers=director.headers))
    assert {d["location_id"] for d in due} >= {
        south["location_id"],
        w["north"]["location_id"],
    }

    # spot counts skip review: Admin only now
    spot = {
        "location_id": south["location_id"],
        "lines": [{"item_id": w["flour"]["id"], "counted_qty": "5"}],
    }
    assert (
        client.post(
            f"{API}/stock/counts", headers=director.headers, json=spot
        ).status_code
        == 403
    )
    ok(client.post(f"{API}/stock/counts", headers=admin.headers, json=spot))


def test_monthly_job_is_idempotent(db: Session) -> None:
    create_monthly_audits(db, date.today())
    db.commit()
    assert create_monthly_audits(db, date.today()) == 0
    db.commit()
