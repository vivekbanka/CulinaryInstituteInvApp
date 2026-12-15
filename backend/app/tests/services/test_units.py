from decimal import Decimal

import pytest
from sqlmodel import Session, select

from app.models import InventoryItem, Unit
from app.services.unit_parser import resolve
from app.services.units import (
    UnitConversionError,
    describe_pack,
    from_base,
    pack_qty_base,
    packs_needed,
    to_base,
)


def unit(code: str, dimension: str, factor: str) -> Unit:
    return Unit(
        code=code, name=code, dimension=dimension, factor_to_base=Decimal(factor)
    )


G, LB, OZ = (
    unit("g", "mass", "1"),
    unit("lb", "mass", "453.59237"),
    unit("oz", "mass", "28.349523"),
)
ML, GAL = unit("ml", "volume", "1"), unit("gallon", "volume", "3785.411784")
PC, DZ = unit("piece", "count", "1"), unit("dozen", "count", "12")


def test_same_dimension() -> None:
    assert to_base(Decimal(2), LB, "mass") == Decimal("907.18474")
    assert to_base(Decimal(15), DZ, "count") == Decimal(180)
    assert from_base(Decimal("907.18474"), LB) == Decimal(2)


def test_mass_volume_only_through_density() -> None:
    assert to_base(Decimal(1), GAL, "mass") == Decimal(
        "3785.411784"
    )  # default density 1
    assert to_base(Decimal(1), GAL, "mass", Decimal("0.92")) == Decimal("3482.57884128")
    assert to_base(Decimal(920), G, "volume", Decimal("0.92")) == Decimal(1000)
    with pytest.raises(UnitConversionError):
        to_base(Decimal(1), PC, "mass")
    with pytest.raises(UnitConversionError):
        to_base(Decimal(1), G, "count")


def test_pack_qty_base_nested() -> None:
    item = InventoryItem(code="x", name="x", base_unit_id=G.id)
    assert pack_qty_base(12, Decimal(3), OZ, item, G) == Decimal("1020.582828")
    eggs = InventoryItem(code="e", name="e", base_unit_id=PC.id)
    assert pack_qty_base(15, Decimal(1), DZ, eggs, PC) == Decimal(180)


@pytest.mark.parametrize(
    "need,pack,minimum,step,expected",
    [
        ("0", "1000", "1", "1", "0"),
        ("-5", "1000", "1", "1", "0"),
        ("1", "1000", "1", "1", "1"),
        ("1000", "1000", "1", "1", "1"),
        ("1001", "1000", "1", "1", "2"),
        ("100", "1000", "2", "1", "2"),  # minimum order
        ("1100", "453.59237", "1", "0.5", "2.5"),  # meat by the half pound
        ("260", "16340", "1", "1", "1"),  # spreadsheet: butter box
    ],
)
def test_packs_needed(
    need: str, pack: str, minimum: str, step: str, expected: str
) -> None:
    assert packs_needed(
        Decimal(need), Decimal(pack), Decimal(minimum), Decimal(step)
    ) == Decimal(expected)


def test_spreadsheet_pack_in_grams_is_kept_exactly() -> None:
    # The sheets store 1 lb as 453 g; importing "453 g" must not turn into 453.59.
    item = InventoryItem(code="c", name="c", base_unit_id=G.id)
    assert pack_qty_base(1, Decimal(453), G, item, G) == Decimal(453)


def test_describe_pack() -> None:
    assert describe_pack(12, Decimal("3.000"), "oz", "case") == "case 12 × 3 oz"
    assert describe_pack(1, Decimal("50"), "lb", "bag") == "bag 50 lb"


def test_seeded_reference_data(db: Session) -> None:
    codes = {u.code: u for u in db.exec(select(Unit))}
    assert {"g", "ml", "piece"} <= {c for c, u in codes.items() if u.is_system}
    assert codes["lb"].factor_to_base == Decimal("453.592370")


@pytest.mark.parametrize(
    "text,pack,count,qty,unit_code",
    [
        ("caes", "case", None, None, None),
        ("cs", "case", None, None, None),
        ("btl", "bottle", None, None, None),
        ("lbs", "loose", 1, "1", "lb"),
        ("50 lbs bag", "bag", 1, "50", "lb"),
        ("2.2 lb box", "box", 1, "2.2", "lb"),
        ("15.4 lbs bucket", "bucket", 1, "15.4", "lb"),
        ("10lb/box", "box", 1, "10", "lb"),
        ("12/3 oz", "case", 12, "3", "oz"),
        ("4 oz", "loose", 1, "4", "oz"),
        ("half gallon", "loose", 1, "1", "half gallon"),
        ("1/2gl", "loose", 1, "1", "half gallon"),
    ],
)
def test_resolve_spreadsheet_strings(
    db: Session,
    text: str,
    pack: str,
    count: int | None,
    qty: str | None,
    unit_code: str | None,
) -> None:
    r = resolve(db, text)
    assert r.resolved, r.message
    assert r.pack_type_code == pack
    assert r.inner_count == count
    assert r.inner_qty == (Decimal(qty) if qty else None)
    assert r.unit_code == unit_code


@pytest.mark.parametrize("text", ["lb?case", "18/25 pc of something", "", "mystery"])
def test_resolve_reports_unknown(db: Session, text: str) -> None:
    assert not resolve(db, text).resolved
