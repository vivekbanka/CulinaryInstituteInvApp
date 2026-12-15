"""Spreadsheet import, on small workbooks with the real layouts (the real files hold prices and stay out of git)."""

from datetime import date
from decimal import Decimal
from pathlib import Path

import openpyxl
import pytest
from sqlmodel import Session, select

from app.core.config import settings
from app.importers import loader as loader_mod
from app.importers.loader import AlreadyImported, Loader, run_import
from app.importers.workbooks import (
    detect,
    norm_name,
    read_cuisine,
    read_pastry,
    supplier_codes,
)
from app.models import (
    InventoryItem,
    ItemCategory,
    ItemLevelRule,
    ItemSubCategory,
    Recipe,
    RecipeIngredient,
    SupplierItem,
    Suppliers,
    Unit,
    User,
)
from app.services.prices import price_on

PRICE_DATE = date(2026, 1, 5)


def _week(ws) -> None:
    ws["G1"] = "WEEK 1"
    ws["G4"] = "LEVEL 1 North"
    ws["A10"], ws["E10"], ws["F10"] = "Dairy ", "First supplier", "second supplier"
    rows = [
        # A name, E first, F second, O pack size, Q order unit, V price
        ("Butter", "RD", "B", 16340, "box", 110.9),
        ("Eggs", "S / A", None, 180, "box", 14.69),
        ("Blue cheese lbs", "Rodney", None, 453, "lbs", None),
        ("Mystery cream", "RD", None, "N / A", "lbs", 3),
        ("Flour", None, None, None, None, None),  # section heading
        ("Flour T55", "MF", "RD", 22600, "50 lbs bag", 25.5),
        ("Chef printed name and signed", None, None, None, None, None),
    ]
    for i, (a, e, f, o, q, v) in enumerate(rows, start=11):
        ws.cell(i, 1, a), ws.cell(i, 5, e), ws.cell(i, 6, f)
        ws.cell(i, 15, o), ws.cell(i, 17, q), ws.cell(i, 22, v)


def _class_sheet(ws, recipes: dict[str, dict[str, float]]) -> None:
    ws["A4"], ws["B4"] = "Recette", "Unit"
    ws["A10"] = "Dairy "
    names = ["Butter", "Eggs", "Glucose syrup"]
    units = ["grams", "pieces", "grams"]
    for col, recipe in enumerate(recipes, start=3):
        ws.cell(4, col, recipe)
    for r, (name, unit) in enumerate(zip(names, units, strict=True), start=11):
        ws.cell(r, 1, name), ws.cell(r, 2, unit)
        ws.cell(r, 27, 5000 if name == "Glucose syrup" else None)
        ws.cell(r, 29, "bucket" if name == "Glucose syrup" else None)
        for col, recipe in enumerate(recipes, start=3):
            q = recipes[recipe].get(name)
            if q:
                ws.cell(r, col, q)


@pytest.fixture()
def pastry_file(tmp_path: Path) -> Path:
    wb = openpyxl.Workbook()
    _week(wb.active)
    wb.active.title = "WEEK 1"
    floating = {"Eggs": 5, "Butter": 10}
    _class_sheet(
        wb.create_sheet("Cream Desserts"),
        {"FLOATING ISLAND": floating, "SABAYON": {"Eggs": 6, "Glucose syrup": 20}},
    )
    _class_sheet(
        wb.create_sheet("Cream Desserts (2)"), {"FLOATING ISLAND": floating}
    )  # identical copy
    _class_sheet(
        wb.create_sheet("Tarts"), {"FLOATING ISLAND": {"Eggs": 2}}
    )  # same name, other recipe
    path = tmp_path / "pastry.xlsx"
    wb.save(path)
    return path


@pytest.fixture()
def cuisine_file(tmp_path: Path) -> Path:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "WEEK 1"
    ws["B3"] = "Cuisine Orders"
    ws["A10"], ws["B10"], ws["C10"] = "ITEM", "MEATS", "UNIT"
    rows = [
        (None, "BEEF", None, None, None, None),
        ("928100-1", "Brisket", "lb", "10lb/box", "3.54", "1  2"),
        ("114241-1", "Beef shoulder Tender", "caes", "18/25 pc", "5.98", 4),
        (None, "VEGETABLE", None, None, None, None),
        ("5001", "Lemons", "case", "12", "30", "1 2 3 4 "),
        (None, "Galangal", "?????", None, None, None),
        ("6001", "Butter", "case", None, "95", "1 2 3 4"),  # same name as a Pastry item
    ]
    for i, row in enumerate(rows, start=11):
        for c, v in enumerate(row, start=1):
            ws.cell(i, c, v)
    path = tmp_path / "cuisine.xlsx"
    wb.save(path)
    return path


def test_norm_name() -> None:
    assert norm_name("Barry Cocoa butter / 3lb") == norm_name("Barry  cocoa butter /3lb")
    assert norm_name("Blue cheese lbs") == "blue cheese"
    assert norm_name("1/2 gallon") != norm_name("12 gallon")


def test_supplier_codes() -> None:
    assert supplier_codes("RD", "B") == ["RD", "B"]
    assert supplier_codes("S / A", None) == ["S", "A"]
    assert supplier_codes("Rodney", "rd") == ["R", "RD"]
    assert supplier_codes("Boiron", "") == ["BOI"]


def test_detect(pastry_file: Path, cuisine_file: Path, tmp_path: Path) -> None:
    assert detect(pastry_file) == "pastry"
    assert detect(cuisine_file) == "cuisine"
    other = tmp_path / "other.xlsx"
    openpyxl.Workbook().save(other)
    assert detect(other) is None
    (tmp_path / "broken.xlsx").write_text("not a workbook")
    assert detect(tmp_path / "broken.xlsx") is None


def test_read_pastry(pastry_file: Path) -> None:
    data = read_pastry(pastry_file)
    butter, eggs, cheese = (
        data.items["butter"],
        data.items["eggs"],
        data.items["blue cheese"],
    )
    assert (butter.section, butter.base_unit, butter.pack_size, butter.order_unit) == (
        "Dairy",
        "g",
        Decimal(16340),
        "box",
    )
    assert butter.suppliers == ["RD", "B"] and butter.price == Decimal("110.9")
    assert eggs.base_unit == "piece" and eggs.suppliers == ["S", "A"]
    assert (
        cheese.name == "Blue cheese"
        and cheese.suppliers == ["R"]
        and cheese.price is None
    )
    assert data.items["mystery cream"].pack_size is None  # "N / A"
    assert data.items["flour t55"].section == "Flour"
    assert "chef printed name and signed" not in data.items
    glucose = data.items["glucose syrup"]  # only on class sheets
    assert glucose.pack_size == Decimal(5000) and glucose.order_unit == "bucket"
    assert [(r.name, r.sheet) for r in data.recipes] == [
        ("FLOATING ISLAND", "Cream Desserts"),
        ("SABAYON", "Cream Desserts"),
        ("FLOATING ISLAND", "Cream Desserts (2)"),
        ("FLOATING ISLAND", "Tarts"),
    ]


def test_read_cuisine(cuisine_file: Path) -> None:
    items = {i.name: i for i in read_cuisine(cuisine_file)}
    assert set(items) == {
        "Brisket",
        "Beef shoulder Tender",
        "Lemons",
        "Galangal",
        "Butter",
    }
    b = items["Brisket"]
    assert (b.section, b.sku, b.unit, b.packaging, b.price, b.levels) == (
        "Beef",
        "928100-1",
        "lb",
        "10lb/box",
        Decimal("3.54"),
        [1, 2],
    )
    assert items["Lemons"].section == "Vegetable" and items["Lemons"].levels == [
        1,
        2,
        3,
        4,
    ]
    assert items["Galangal"].price is None


def _owner(db: Session) -> User:
    return db.exec(select(User).where(User.email == settings.FIRST_SUPERUSER)).one()


def _item(db: Session, name: str) -> InventoryItem:
    return db.exec(
        select(InventoryItem)
        .where(InventoryItem.name == name)
        .order_by(InventoryItem.created_at.desc())
    ).first()  # type: ignore[attr-defined]


def _packs(
    db: Session, item: InventoryItem
) -> list[tuple[str, int, str | None, Decimal, Decimal | None]]:
    sis = db.exec(
        select(SupplierItem)
        .where(SupplierItem.item_id == item.id)
        .order_by(SupplierItem.priority)
    ).all()
    return [
        (
            db.get(Suppliers, si.supplier_id).code,
            si.priority,
            si.pack_label,
            si.pack_qty_base,
            price_on(db, si.id, PRICE_DATE),
        )
        for si in sis
    ]


def test_load_both_workbooks(
    db: Session, pastry_file: Path, cuisine_file: Path
) -> None:
    try:
        ld = Loader(db, _owner(db), PRICE_DATE)
        ld.load_pastry(read_pastry(pastry_file))
        ld.load_cuisine(read_cuisine(cuisine_file))
        db.flush()
        report = ld.report

        butter = _item(db, "Butter")
        assert butter.code.startswith("PAS-")
        assert db.get(Unit, butter.base_unit_id).code == "g"
        assert _packs(db, butter) == [
            ("RD", 1, "box", Decimal(16340), Decimal("110.9")),
            ("B", 2, "box", Decimal(16340), None),
        ]
        sub = db.get(ItemSubCategory, butter.item_subcategory_id)
        assert (
            db.get(ItemCategory, sub.item_category_id).item_category_name.strip()
            == "Dairy"
        )
        assert sub.item_subcategory_name == "Bakery/Pastry"

        assert [p[:4] for p in _packs(db, _item(db, "Flour T55"))][0] == (
            "MF",
            1,
            "50 lbs bag",
            Decimal(22600),
        )
        assert _packs(db, _item(db, "Mystery cream")) == []  # no pack size: not linked
        assert any(
            "Mystery cream" in w and "no pack size" in w for w in report.warnings
        )

        brisket = _item(db, "Brisket")
        assert brisket.code.startswith("CUL-")
        ((code, prio, label, qty, price),) = _packs(db, brisket)
        assert (code, prio, label, price) == (
            "TBD",
            1,
            "lb · 10lb/box",
            Decimal("3.54"),
        )
        assert qty.quantize(Decimal("0.01")) == Decimal("453.59")
        rules = db.exec(
            select(ItemLevelRule.level).where(ItemLevelRule.item_id == brisket.id)
        ).all()
        assert sorted(rules) == [1, 2]

        assert _packs(db, _item(db, "Lemons"))[0][3] == Decimal(12)  # case of 12 pieces
        assert _packs(db, _item(db, "Beef shoulder Tender"))[0][3] == Decimal(1)
        assert any(
            "Beef shoulder Tender" in w and "contents unknown" in w
            for w in report.warnings
        )
        assert _packs(db, _item(db, "Galangal")) == []
        assert any("Galangal" in w and "not recognised" in w for w in report.warnings)

        culinary_butter = _item(
            db, "Butter (Culinary)"
        )  # kept apart from the Pastry item
        assert culinary_butter.code.startswith("CUL-")
        assert (
            db.exec(
                select(ItemLevelRule).where(ItemLevelRule.item_id == butter.id)
            ).all()
            == []
        )

        recipes = db.exec(
            select(Recipe).where(
                Recipe.created_by_id == _owner(db).id,
                Recipe.name.like("Floating Island%"),
            )
        ).all()  # type: ignore[attr-defined]
        assert sorted(r.name for r in recipes) == [
            "Floating Island",
            "Floating Island (Tarts)",
        ]
        assert report.counts["recipes merged (identical copies)"] == 1
        fi = next(r for r in recipes if r.name == "Floating Island")
        lines = {
            db.get(InventoryItem, i.item_id).name: i.qty_per_student
            for i in db.exec(
                select(RecipeIngredient).where(RecipeIngredient.recipe_id == fi.id)
            )
        }
        assert lines == {"Butter": Decimal(10), "Eggs": Decimal(5)}
    finally:
        db.rollback()


def test_run_import_only_when_empty(
    db: Session, pastry_file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(loader_mod, "has_inventory", lambda _s: True)
    with pytest.raises(AlreadyImported):
        run_import(
            db,
            _owner(db),
            pastry=read_pastry(pastry_file),
            cuisine=None,
            price_date=PRICE_DATE,
        )
    db.rollback()


def test_cli_skips_without_files(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    from app import import_data

    caplog.set_level("INFO")
    assert import_data.main(["--dir", str(tmp_path / "missing")]) == 0
    assert import_data.main(["--dir", str(tmp_path)]) == 0
    assert "nothing to import" in caplog.text or "skipped" in caplog.text
