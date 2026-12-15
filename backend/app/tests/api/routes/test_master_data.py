from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app.core.config import settings
from app.models import PackType, Suppliers, Unit
from app.tests.utils.user import headers_for_role
from app.tests.utils.utils import random_lower_string

API = settings.API_V1_STR


@pytest.fixture(scope="module")
def admin_headers(client: TestClient, db: Session) -> dict[str, str]:
    return headers_for_role(client, db, "Admin")


@pytest.fixture(scope="module")
def faculty_headers(client: TestClient, db: Session) -> dict[str, str]:
    return headers_for_role(client, db, "Faculty")


def unit_id(db: Session, code: str) -> str:
    return str(db.exec(select(Unit).where(Unit.code == code)).one().id)


def pack_id(db: Session, code: str) -> str:
    return str(db.exec(select(PackType).where(PackType.code == code)).one().id)


def make_supplier(
    _db: Session, owner_headers: dict[str, str], client: TestClient
) -> str:
    r = client.post(
        f"{API}/suppliers/",
        headers=owner_headers,
        json={"supplier_name": f"sup-{random_lower_string()[:8]}"},
    )
    assert r.status_code == 200, r.text
    return r.json()["supplier_id"]


def make_item(
    client: TestClient,
    headers: dict[str, str],
    db: Session,
    base: str = "g",
    **extra: Any,
) -> dict[str, Any]:
    r = client.post(
        f"{API}/inventory-items/",
        headers=headers,
        json={
            "code": f"it-{random_lower_string()[:8]}",
            "name": "Test item",
            "base_unit_id": unit_id(db, base),
            **extra,
        },
    )
    assert r.status_code == 200, r.text
    return r.json()


def test_reads_open_to_any_user_writes_need_claim(
    client: TestClient, faculty_headers: dict[str, str], admin_headers: dict[str, str]
) -> None:
    assert client.get(f"{API}/units/", headers=faculty_headers).json()["count"] >= 12
    body = {
        "code": f"u{random_lower_string()[:6]}",
        "name": "Test",
        "dimension": "mass",
        "factor_to_base": "2",
    }
    assert (
        client.post(f"{API}/units/", headers=faculty_headers, json=body).status_code
        == 403
    )
    r = client.post(
        f"{API}/units/", headers=admin_headers, json=body
    )  # seeded Admin role, not superuser
    assert r.status_code == 200, r.text
    assert r.json()["code"] == body["code"].lower()
    assert (
        client.post(f"{API}/units/", headers=admin_headers, json=body).status_code
        == 409
    )


def test_system_units_locked(
    client: TestClient, admin_headers: dict[str, str], db: Session
) -> None:
    g = unit_id(db, "g")
    assert (
        client.put(
            f"{API}/units/{g}", headers=admin_headers, json={"factor_to_base": "2"}
        ).status_code
        == 409
    )
    assert (
        client.post(f"{API}/units/{g}/deactivate", headers=admin_headers).status_code
        == 409
    )


def test_supplier_item_pack_preview_and_recompute(
    client: TestClient,
    admin_headers: dict[str, str],
    superuser_token_headers: dict[str, str],
    db: Session,
) -> None:
    # A custom unit "tub" = 500 g; pack = case of 4 tubs = 2000 g
    r = client.post(
        f"{API}/units/",
        headers=admin_headers,
        json={
            "code": f"tub{random_lower_string()[:4]}",
            "name": "Tub",
            "dimension": "mass",
            "factor_to_base": "500",
        },
    )
    tub = r.json()["id"]
    item = make_item(client, admin_headers, db)
    supplier = make_supplier(db, superuser_token_headers, client)
    r = client.post(
        f"{API}/inventory-items/{item['id']}/supplier-items",
        headers=admin_headers,
        json={
            "supplier_id": supplier,
            "pack_type_id": pack_id(db, "case"),
            "inner_count": 4,
            "inner_qty": "1",
            "inner_unit_id": tub,
        },
    )
    assert r.status_code == 200, r.text
    si = r.json()
    assert Decimal(si["pack_qty_base"]) == Decimal(2000)
    assert si["pack_label"].startswith("case 4 × 1 tub")

    # Unit in use: can't deactivate
    r = client.post(f"{API}/units/{tub}/deactivate", headers=admin_headers)
    assert r.status_code == 409 and r.json()["detail"]["usage"]["in_use"]

    preview = client.post(
        f"{API}/units/{tub}/preview",
        headers=admin_headers,
        json={"factor_to_base": "600"},
    ).json()
    assert len(preview) == 1 and Decimal(preview[0]["new_pack_qty_base"]) == Decimal(
        2400
    )
    # Preview changed nothing
    rows = client.get(
        f"{API}/inventory-items/{item['id']}/supplier-items", headers=admin_headers
    ).json()["data"]
    assert Decimal(rows[0]["pack_qty_base"]) == Decimal(2000)

    assert (
        client.put(
            f"{API}/units/{tub}", headers=admin_headers, json={"factor_to_base": "600"}
        ).status_code
        == 200
    )
    rows = client.get(
        f"{API}/inventory-items/{item['id']}/supplier-items", headers=admin_headers
    ).json()["data"]
    assert Decimal(rows[0]["pack_qty_base"]) == Decimal(2400)


def test_density_change_recomputes_volume_packs(
    client: TestClient,
    admin_headers: dict[str, str],
    superuser_token_headers: dict[str, str],
    db: Session,
) -> None:
    oil = make_item(client, admin_headers, db, base="g")
    supplier = make_supplier(db, superuser_token_headers, client)
    r = client.post(
        f"{API}/inventory-items/{oil['id']}/supplier-items",
        headers=admin_headers,
        json={
            "supplier_id": supplier,
            "pack_type_id": pack_id(db, "bottle"),
            "inner_qty": "1",
            "inner_unit_id": unit_id(db, "gallon"),
        },
    )
    assert Decimal(r.json()["pack_qty_base"]) == Decimal("3785.411784")
    client.put(
        f"{API}/inventory-items/{oil['id']}",
        headers=admin_headers,
        json={"density_g_per_ml": "0.92"},
    )
    rows = client.get(
        f"{API}/inventory-items/{oil['id']}/supplier-items", headers=admin_headers
    ).json()["data"]
    assert Decimal(rows[0]["pack_qty_base"]) == Decimal("3482.578841")


def test_wrong_dimension_pack_rejected(
    client: TestClient,
    admin_headers: dict[str, str],
    superuser_token_headers: dict[str, str],
    db: Session,
) -> None:
    eggs = make_item(client, admin_headers, db, base="piece")
    supplier = make_supplier(db, superuser_token_headers, client)
    r = client.post(
        f"{API}/inventory-items/{eggs['id']}/supplier-items",
        headers=admin_headers,
        json={
            "supplier_id": supplier,
            "pack_type_id": pack_id(db, "box"),
            "inner_qty": "1",
            "inner_unit_id": unit_id(db, "lb"),
        },
    )
    assert r.status_code == 422


def test_one_primary_supplier_per_item(
    client: TestClient,
    admin_headers: dict[str, str],
    superuser_token_headers: dict[str, str],
    db: Session,
) -> None:
    item = make_item(client, admin_headers, db)
    body = {
        "pack_type_id": pack_id(db, "bag"),
        "inner_qty": "50",
        "inner_unit_id": unit_id(db, "lb"),
        "priority": 1,
    }
    a = client.post(
        f"{API}/inventory-items/{item['id']}/supplier-items",
        headers=admin_headers,
        json={
            **body,
            "supplier_id": make_supplier(db, superuser_token_headers, client),
        },
    )
    assert a.status_code == 200
    b = client.post(
        f"{API}/inventory-items/{item['id']}/supplier-items",
        headers=admin_headers,
        json={
            **body,
            "supplier_id": make_supplier(db, superuser_token_headers, client),
        },
    )
    assert b.status_code == 409 and "priority-1" in b.json()["detail"]


def test_base_unit_must_be_system(
    client: TestClient, admin_headers: dict[str, str], db: Session
) -> None:
    r = client.post(
        f"{API}/inventory-items/",
        headers=admin_headers,
        json={
            "code": f"x{random_lower_string()[:6]}",
            "name": "x",
            "base_unit_id": unit_id(db, "lb"),
        },
    )
    assert r.status_code == 422


def test_alias_rules(
    client: TestClient, admin_headers: dict[str, str], db: Session
) -> None:
    both = {
        "alias": f"a{random_lower_string()[:6]}",
        "unit_id": unit_id(db, "lb"),
        "pack_type_id": pack_id(db, "case"),
    }
    assert (
        client.post(
            f"{API}/unit-aliases/", headers=admin_headers, json=both
        ).status_code
        == 422
    )
    one = {
        "alias": f"  A{random_lower_string()[:6]} ",
        "pack_type_id": pack_id(db, "case"),
    }
    r = client.post(f"{API}/unit-aliases/", headers=admin_headers, json=one)
    assert r.status_code == 200 and r.json()["alias"] == one["alias"].strip().lower()
    r = client.get(
        f"{API}/unit-aliases/resolve",
        headers=admin_headers,
        params={"text": one["alias"]},
    )
    assert r.json()["pack_type_code"] == "case"


def test_prices_keep_history(
    client: TestClient,
    admin_headers: dict[str, str],
    faculty_headers: dict[str, str],
    superuser_token_headers: dict[str, str],
    db: Session,
) -> None:
    item = make_item(client, admin_headers, db)
    r = client.post(
        f"{API}/inventory-items/{item['id']}/supplier-items",
        headers=admin_headers,
        json={
            "supplier_id": make_supplier(db, superuser_token_headers, client),
            "pack_type_id": pack_id(db, "box"),
            "inner_qty": "1",
            "inner_unit_id": unit_id(db, "kg"),
        },
    )
    si = r.json()["id"]
    url = f"{API}/supplier-items/{si}/prices"
    assert (
        client.post(
            url,
            headers=faculty_headers,
            json={"unit_price": "9.99", "effective_from": "2024-01-01"},
        ).status_code
        == 403
    )
    assert (
        client.post(
            url,
            headers=admin_headers,
            json={"unit_price": "10.00", "effective_from": "2024-01-01"},
        ).status_code
        == 200
    )
    assert (
        client.post(
            url,
            headers=admin_headers,
            json={"unit_price": "12.50", "effective_from": "2024-06-01"},
        ).status_code
        == 200
    )
    r = client.post(
        url,
        headers=admin_headers,
        json={"unit_price": "11", "effective_from": "2024-03-01"},
    )
    assert r.status_code == 422  # can't start before the current price
    history = client.get(url, headers=admin_headers).json()["data"]
    assert [
        (h["unit_price"], h["effective_from"], h["effective_to"]) for h in history
    ] == [
        ("12.5000", "2024-06-01", None),
        ("10.0000", "2024-01-01", "2024-06-01"),
    ]
    rows = client.get(
        f"{API}/inventory-items/{item['id']}/supplier-items", headers=admin_headers
    ).json()["data"]
    assert Decimal(rows[0]["current_price"]) == Decimal("12.5")


def test_my_permissions(
    client: TestClient,
    faculty_headers: dict[str, str],
    superuser_token_headers: dict[str, str],
) -> None:
    perms = client.get(f"{API}/users/me/permissions", headers=faculty_headers).json()
    assert "orders:request_own" in perms and "master_data:write" not in perms
    assert client.get(
        f"{API}/users/me/permissions", headers=superuser_token_headers
    ).json() == ["*"]


def test_supplier_code(
    client: TestClient, superuser_token_headers: dict[str, str], db: Session
) -> None:
    code = random_lower_string()[:6].upper()
    r = client.post(
        f"{API}/suppliers/",
        headers=superuser_token_headers,
        json={"supplier_name": f"s{code}", "code": code},
    )
    assert r.status_code == 200, r.text
    assert db.exec(select(Suppliers).where(Suppliers.code == code)).one()


def test_supplier_writes_need_master_data(client: TestClient, faculty_headers: dict[str, str], admin_headers: dict[str, str]) -> None:
    body = {"supplier_name": f"s-{random_lower_string()[:8]}"}
    assert client.post(f"{API}/suppliers/", headers=faculty_headers, json=body).status_code == 403
    r = client.post(f"{API}/suppliers/", headers=admin_headers, json=body)
    assert r.status_code == 200
    sid = r.json()["supplier_id"]
    assert client.put(f"{API}/suppliers/{sid}", headers=faculty_headers, json={"supplier_name": "x"}).status_code == 403
    assert client.put(f"{API}/suppliers/{sid}", headers=admin_headers, json={"supplier_name": body["supplier_name"] + "-2"}).status_code == 200
