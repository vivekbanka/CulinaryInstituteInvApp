from datetime import date, timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import DBAPIError
from sqlmodel import Session, select, text

from app.core.config import settings
from app.models import StockTransaction
from app.tests.api.routes.test_master_data import make_item
from app.tests.utils.user import headers_for_role
from app.tests.utils.utils import random_lower_string

API = settings.API_V1_STR


@pytest.fixture(scope="module")
def admin_headers(client: TestClient, db: Session) -> dict[str, str]:
    return headers_for_role(client, db, "Admin")


@pytest.fixture(scope="module")
def director_headers(client: TestClient, db: Session) -> dict[str, str]:
    return headers_for_role(client, db, "Director")


@pytest.fixture(scope="module")
def faculty_headers(client: TestClient, db: Session) -> dict[str, str]:
    return headers_for_role(client, db, "Faculty")


@pytest.fixture(scope="module")
def location(client: TestClient, superuser_token_headers: dict[str, str]) -> str:
    r = client.post(
        f"{API}/locations/",
        headers=superuser_token_headers,
        json={"location_name": f"North-{random_lower_string()[:6]}"},
    )
    return r.json()["location_id"]


def on_hand(
    client: TestClient, headers: dict[str, str], item_id: str, location: str
) -> Decimal:
    rows = client.get(
        f"{API}/stock/", headers=headers, params={"location_id": location, "limit": 500}
    ).json()["data"]
    return next(Decimal(r["on_hand"]) for r in rows if r["item_id"] == item_id)


def test_receive_waste_and_negative_guard(
    client: TestClient,
    admin_headers: dict[str, str],
    director_headers: dict[str, str],
    db: Session,
    location: str,
) -> None:
    item = make_item(client, admin_headers, db)
    adj = f"{API}/stock/adjustments"
    # Director can't receive (stock:receive is Admin only)
    r = client.post(
        adj,
        headers=director_headers,
        json={
            "item_id": item["id"],
            "location_id": location,
            "qty": "5000",
            "txn_type": "receive",
        },
    )
    assert r.status_code == 403
    assert (
        client.post(
            adj,
            headers=admin_headers,
            json={
                "item_id": item["id"],
                "location_id": location,
                "qty": "5000",
                "txn_type": "receive",
            },
        ).status_code
        == 200
    )
    assert (
        client.post(
            adj,
            headers=director_headers,
            json={
                "item_id": item["id"],
                "location_id": location,
                "qty": "-250",
                "txn_type": "waste",
                "note": "spilled",
            },
        ).status_code
        == 200
    )
    assert on_hand(client, admin_headers, item["id"], location) == Decimal(4750)
    # Wrong sign and going below zero are rejected
    assert (
        client.post(
            adj,
            headers=admin_headers,
            json={
                "item_id": item["id"],
                "location_id": location,
                "qty": "-1",
                "txn_type": "receive",
            },
        ).status_code
        == 422
    )
    r = client.post(
        adj,
        headers=director_headers,
        json={
            "item_id": item["id"],
            "location_id": location,
            "qty": "-9999",
            "txn_type": "waste",
        },
    )
    assert r.status_code == 422 and "Not enough stock" in r.json()["detail"]
    # Consumption isn't posted by hand
    assert (
        client.post(
            adj,
            headers=admin_headers,
            json={
                "item_id": item["id"],
                "location_id": location,
                "qty": "-1",
                "txn_type": "consume",
            },
        ).status_code
        == 422
    )
    ledger = client.get(
        f"{API}/stock/transactions",
        headers=admin_headers,
        params={"item_id": item["id"]},
    ).json()
    assert ledger["count"] == 2
    assert [Decimal(t["balance_after"]) for t in ledger["data"]] == [
        Decimal(4750),
        Decimal(5000),
    ]
    first = ledger["data"][0]
    assert first["item_name"] == item["name"]
    assert first["base_unit_code"] == "g"
    assert first["location_name"]
    assert first["created_by_name"]
    today = date.today()
    in_range = client.get(
        f"{API}/stock/transactions",
        headers=admin_headers,
        params={"item_id": item["id"], "date_from": str(today), "date_to": str(today)},
    ).json()
    assert in_range["count"] == 2
    future = client.get(
        f"{API}/stock/transactions",
        headers=admin_headers,
        params={"item_id": item["id"], "date_from": str(today + timedelta(days=1))},
    ).json()
    assert future["count"] == 0


def test_stock_count_posts_adjustments(
    client: TestClient,
    admin_headers: dict[str, str],
    director_headers: dict[str, str],
    faculty_headers: dict[str, str],
    db: Session,
    location: str,
) -> None:
    a, b = (
        make_item(client, admin_headers, db),
        make_item(client, admin_headers, db, base="piece"),
    )
    client.post(
        f"{API}/stock/adjustments",
        headers=admin_headers,
        json={
            "item_id": a["id"],
            "location_id": location,
            "qty": "1000",
            "txn_type": "receive",
        },
    )
    body = {
        "location_id": location,
        "note": "Monthly count",
        "lines": [
            {"item_id": a["id"], "counted_qty": "800"},
            {"item_id": b["id"], "counted_qty": "24"},
        ],
    }
    assert (
        client.post(
            f"{API}/stock/counts", headers=faculty_headers, json=body
        ).status_code
        == 403
    )
    # Spot counts skip review: Admin only (monthly counts use stock audits)
    assert (
        client.post(
            f"{API}/stock/counts", headers=director_headers, json=body
        ).status_code
        == 403
    )
    r = client.post(f"{API}/stock/counts", headers=admin_headers, json=body)
    assert r.status_code == 200, r.text
    assert r.json()["adjusted"] == 2
    assert on_hand(client, admin_headers, a["id"], location) == Decimal(800)
    assert on_hand(client, admin_headers, b["id"], location) == Decimal(24)
    # Same count again changes nothing
    again = client.post(f"{API}/stock/counts", headers=admin_headers, json=body).json()
    assert (again["adjusted"], again["unchanged"]) == (0, 2)
    dup = {**body, "lines": [body["lines"][0], body["lines"][0]]}
    assert (
        client.post(f"{API}/stock/counts", headers=admin_headers, json=dup).status_code
        == 422
    )


def test_par_level_and_below_par_filter(
    client: TestClient,
    admin_headers: dict[str, str],
    director_headers: dict[str, str],
    db: Session,
    location: str,
) -> None:
    item = make_item(client, admin_headers, db)
    r = client.put(
        f"{API}/stock/par-level",
        headers=director_headers,
        json={"item_id": item["id"], "location_id": location, "par_level": "500"},
    )
    assert r.status_code == 200 and r.json()["below_par"] is True
    below = client.get(
        f"{API}/stock/",
        headers=admin_headers,
        params={"location_id": location, "below_par": True, "limit": 500},
    ).json()["data"]
    assert item["id"] in {row["item_id"] for row in below}


def test_ledger_is_append_only(db: Session) -> None:
    txn = db.exec(select(StockTransaction)).first()
    assert txn is not None
    with pytest.raises(DBAPIError, match="append-only"):
        db.execute(
            text("UPDATE stock_transactions SET note = 'x' WHERE id = :id"),
            {"id": txn.id},
        )
    db.rollback()
    with pytest.raises(DBAPIError, match="append-only"):
        db.execute(
            text("DELETE FROM stock_transactions WHERE id = :id"), {"id": txn.id}
        )
    db.rollback()
