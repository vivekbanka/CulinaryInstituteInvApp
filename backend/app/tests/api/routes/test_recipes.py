"""Phase 3: recipe library, ownership, ingredient grid, totals, copy."""

from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app.core.config import settings
from app.models import RecipeIngredient
from app.tests.api.routes.test_academic import Person, ok
from app.tests.api.routes.test_master_data import (
    make_item,
    make_supplier,
    pack_id,
    unit_id,
)
from app.tests.utils.utils import random_lower_string

API = settings.API_V1_STR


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


@pytest.fixture(scope="module")
def nobody(client: TestClient, db: Session) -> Person:
    return Person(client, db)


@pytest.fixture(scope="module")
def items(client: TestClient, db: Session, admin: Person) -> dict[str, Any]:
    flour = make_item(client, admin.headers, db, "g", name="Flour")
    milk = make_item(client, admin.headers, db, "ml", name="Milk")
    cream = make_item(
        client, admin.headers, db, "g", name="Cream", density_g_per_ml="1.01"
    )
    eggs = make_item(client, admin.headers, db, "piece", name="Eggs")
    # Flour: priority-1 pack, bag of 50 lb = 22,679.6185 g
    r = client.post(
        f"{API}/inventory-items/{flour['id']}/supplier-items",
        headers=admin.headers,
        json={
            "supplier_id": make_supplier(db, admin.headers, client),
            "pack_type_id": pack_id(db, "bag"),
            "inner_count": 1,
            "inner_qty": "50",
            "inner_unit_id": unit_id(db, "lb"),
        },
    )
    assert r.status_code == 200, r.text
    return {"flour": flour, "milk": milk, "cream": cream, "eggs": eggs}


def new_recipe(client: TestClient, who: Person, **extra: Any) -> dict[str, Any]:
    body = {"name": f"Recipe {random_lower_string()[:6]}", **extra}
    return ok(client.post(f"{API}/recipes/", headers=who.headers, json=body))


def line(
    item: dict[str, Any], qty: str, unit: str, db: Session, **extra: Any
) -> dict[str, Any]:
    return {
        "item_id": item["id"],
        "qty_per_student": qty,
        "unit_id": unit_id(db, unit),
        **extra,
    }


def put_lines(
    client: TestClient, who: Person, recipe_id: str, lines: list[dict[str, Any]]
) -> Any:
    return client.put(
        f"{API}/recipes/{recipe_id}/ingredients",
        headers=who.headers,
        json={"ingredients": lines},
    )


def test_read_needs_claim(client: TestClient, nobody: Person, faculty: Person) -> None:
    assert client.get(f"{API}/recipes/", headers=nobody.headers).status_code == 403
    assert (
        client.post(
            f"{API}/recipes/", headers=nobody.headers, json={"name": "x"}
        ).status_code
        == 403
    )
    ok(client.get(f"{API}/recipes/", headers=faculty.headers))


def test_create_sets_owner_and_checks_program(
    client: TestClient, faculty: Person
) -> None:
    programs = ok(client.get(f"{API}/programs/", headers=faculty.headers))["data"]
    pas = next(p for p in programs if p["code"] == "PAS")
    r = new_recipe(client, faculty, program_id=pas["id"], description="Choux")
    assert r["owner_id"] == faculty.id
    assert r["program_name"] == pas["name"]
    assert r["can_edit"] is True and r["ingredients"] == []
    bad = client.post(
        f"{API}/recipes/",
        headers=faculty.headers,
        json={"name": "x", "program_id": faculty.id},  # not a program
    )
    assert bad.status_code == 400


def test_owner_edits_own_supervisor_edits_any(
    client: TestClient, faculty: Person, other_faculty: Person, director: Person
) -> None:
    r = new_recipe(client, faculty)
    url = f"{API}/recipes/{r['id']}"
    # another faculty member can read but not change it
    got = ok(client.get(url, headers=other_faculty.headers))
    assert got["can_edit"] is False
    assert (
        client.put(url, headers=other_faculty.headers, json={"name": "x"}).status_code
        == 403
    )
    assert (
        client.post(f"{url}/deactivate", headers=other_faculty.headers).status_code
        == 403
    )
    assert put_lines(client, other_faculty, r["id"], []).status_code == 403
    # owner and Director (recipes:write_any) can
    assert (
        ok(client.put(url, headers=faculty.headers, json={"name": "Mine"}))["name"]
        == "Mine"
    )
    upd = ok(client.put(url, headers=director.headers, json={"name": "Fixed"}))
    assert upd["name"] == "Fixed" and upd["owner_id"] == faculty.id


def test_ingredient_grid_converts_and_soft_deletes(
    client: TestClient, db: Session, faculty: Person, items: dict[str, Any]
) -> None:
    r = new_recipe(client, faculty)
    saved = put_lines(
        client,
        faculty,
        r["id"],
        [
            line(items["flour"], "0.5", "lb", db, note="sifted"),
            line(items["cream"], "100", "ml", db),  # volume -> g via density
            line(items["eggs"], "1", "dozen", db),
        ],
    )
    detail = ok(saved)
    lines = detail["ingredients"]
    assert [i["item_name"] for i in lines] == ["Flour", "Cream", "Eggs"]
    assert Decimal(lines[0]["qty_base_per_student"]) == Decimal("226.796185")
    assert Decimal(lines[1]["qty_base_per_student"]) == Decimal("101")
    assert Decimal(lines[2]["qty_base_per_student"]) == Decimal("12")
    assert lines[0]["note"] == "sifted" and lines[0]["base_unit_code"] == "g"

    # count can't convert to mass
    bad = put_lines(client, faculty, r["id"], [line(items["flour"], "2", "piece", db)])
    assert bad.status_code == 400 and "Flour" in bad.json()["detail"]
    # quantity must be positive
    assert (
        put_lines(
            client, faculty, r["id"], [line(items["flour"], "0", "g", db)]
        ).status_code
        == 422
    )

    # keep flour (by id, new qty), drop cream and eggs, add milk
    flour_id = lines[0]["id"]
    detail = ok(
        put_lines(
            client,
            faculty,
            r["id"],
            [
                {**line(items["flour"], "200", "g", db), "id": flour_id},
                line(items["milk"], "0.25", "l", db),
            ],
        )
    )
    assert [i["id"] for i in detail["ingredients"]][0] == flour_id
    assert [i["item_name"] for i in detail["ingredients"]] == ["Flour", "Milk"]
    assert Decimal(detail["ingredients"][1]["qty_base_per_student"]) == 250
    # removed lines are kept, inactive
    db.expire_all()
    rows = db.exec(
        select(RecipeIngredient).where(RecipeIngredient.recipe_id == r["id"])
    ).all()
    assert len(rows) == 4 and sum(1 for x in rows if x.is_active) == 2
    # an id from another recipe is rejected
    other = new_recipe(client, faculty)
    assert (
        put_lines(
            client,
            faculty,
            other["id"],
            [{**line(items["flour"], "1", "g", db), "id": flour_id}],
        ).status_code
        == 400
    )


def test_totals_for_students(
    client: TestClient, db: Session, faculty: Person, items: dict[str, Any]
) -> None:
    r = new_recipe(client, faculty)
    ok(
        put_lines(
            client,
            faculty,
            r["id"],
            [
                line(items["flour"], "500", "g", db),
                line(items["flour"], "1", "kg", db),  # same item twice: merged
                line(items["eggs"], "2", "piece", db),
            ],
        )
    )
    totals = ok(
        client.get(
            f"{API}/recipes/{r['id']}/totals",
            headers=faculty.headers,
            params={"students": 20},
        )
    )
    assert totals["students"] == 20
    by_name = {t["item_name"]: t for t in totals["lines"]}
    flour, eggs = by_name["Flour"], by_name["Eggs"]
    assert Decimal(flour["qty_base_per_student"]) == 1500
    assert Decimal(flour["total_base"]) == 30000
    # 30,000 g ÷ 22,679.6 g per bag → 2 bags
    assert flour["pack_label"].startswith("bag") and Decimal(flour["packs"]) == 2
    assert Decimal(eggs["total_base"]) == 40 and eggs["packs"] is None
    assert (
        client.get(
            f"{API}/recipes/{r['id']}/totals",
            headers=faculty.headers,
            params={"students": -1},
        ).status_code
        == 422
    )


def test_copy_belongs_to_copier(
    client: TestClient,
    db: Session,
    faculty: Person,
    director: Person,
    items: dict[str, Any],
) -> None:
    src = new_recipe(client, director, description="Director's")
    ok(put_lines(client, director, src["id"], [line(items["milk"], "1", "l", db)]))
    copy = ok(
        client.post(f"{API}/recipes/{src['id']}/copy", headers=faculty.headers, json={})
    )
    assert copy["owner_id"] == faculty.id and copy["copied_from_id"] == src["id"]
    assert copy["name"] == f"Copy of {src['name']}" and copy["can_edit"] is True
    assert [i["item_name"] for i in copy["ingredients"]] == ["Milk"]
    assert copy["ingredients"][0]["id"] != ""
    named = ok(
        client.post(
            f"{API}/recipes/{src['id']}/copy",
            headers=faculty.headers,
            json={"name": "My version"},
        )
    )
    assert named["name"] == "My version"


def test_list_filters_and_deactivate(
    client: TestClient, faculty: Person, other_faculty: Person
) -> None:
    tag = random_lower_string()[:8]
    a = new_recipe(client, faculty, name=f"Tart {tag}")
    b = new_recipe(client, other_faculty, name=f"Tart {tag} two")

    def names(who: Person, **params: Any) -> set[str]:
        r = client.get(
            f"{API}/recipes/", headers=who.headers, params={"search": tag, **params}
        )
        return {x["name"] for x in ok(r)["data"]}

    assert names(faculty) == {a["name"], b["name"]}
    assert names(faculty, mine=True) == {a["name"]}
    ok(client.post(f"{API}/recipes/{a['id']}/deactivate", headers=faculty.headers))
    assert names(faculty) == {b["name"]}
    assert names(faculty, include_inactive=True) == {a["name"], b["name"]}
    # an inactive recipe's ingredients can't be changed until it's activated
    assert put_lines(client, faculty, a["id"], []).status_code == 400
    ok(client.post(f"{API}/recipes/{a['id']}/activate", headers=faculty.headers))
    assert (
        client.get(
            f"{API}/recipes/", headers=faculty.headers, params={"sortBy": "owner_id"}
        ).status_code
        == 400
    )


def test_unit_used_by_recipe_cannot_be_deactivated(
    client: TestClient,
    admin: Person,
    faculty: Person,
    items: dict[str, Any],
) -> None:
    unit = ok(
        client.post(
            f"{API}/units/",
            headers=admin.headers,
            json={
                "code": f"cup{random_lower_string()[:4]}",
                "name": "Cup",
                "dimension": "volume",
                "factor_to_base": "240",
            },
        )
    )
    r = new_recipe(client, faculty)
    ok(
        put_lines(
            client,
            faculty,
            r["id"],
            [
                {
                    "item_id": items["milk"]["id"],
                    "qty_per_student": "1",
                    "unit_id": unit["id"],
                }
            ],
        )
    )
    res = client.post(f"{API}/units/{unit['id']}/deactivate", headers=admin.headers)
    assert res.status_code == 409
    assert any(e["kind"] == "recipe" for e in res.json()["detail"]["usage"]["entries"])


def test_copy_program_kept_or_cleared(client: TestClient, faculty: Person) -> None:
    programs = ok(client.get(f"{API}/programs/", headers=faculty.headers))["data"]
    cul = next(p for p in programs if p["code"] == "CUL")
    src = new_recipe(client, faculty, program_id=cul["id"])
    url = f"{API}/recipes/{src['id']}/copy"
    kept = ok(client.post(url, headers=faculty.headers, json={}))
    assert kept["program_id"] == cul["id"]
    cleared = ok(client.post(url, headers=faculty.headers, json={"program_id": None}))
    assert cleared["program_id"] is None
