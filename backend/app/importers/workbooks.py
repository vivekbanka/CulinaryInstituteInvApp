"""Read the legacy Cuisine and Pastry workbooks into plain Python objects.

No database access here, so the parsing can be tested on its own. Layouts:

- Pastry ("OCTOBER 2023.xlsx"): WEEK 1-10 sheets list ingredients by section
  with first/second supplier (E, F), pack size in recipe units (O), order unit
  (Q) and price per order unit (V). Each class sheet has the unit (B), one
  column per recipe (C-Y, name in row 4, quantity per student in the cells),
  pack size (AA) and order unit (AC).
- Cuisine ("Order Cuisine cell blocked.xlsx"): one sheet per week with item
  number (A), name (B), unit (C), packaging (D), price per unit (E) and the
  levels allowed (F); upper-case rows in B are section headings.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

import openpyxl

FOOTER_LABELS = (
    "chef printed name",
    "approval head chef",
    "approval purchasing",
    "date:",
)
# Supplier names written out instead of legend codes.
SUPPLIER_NAME_TO_CODE = {"rodney": "R", "boiron": "BOI"}
PIECE_UNITS = {
    "ct",
    "ea",
    "each",
    "piece",
    "pieces",
    "pc",
    "pcs",
    "unite",
    "unit",
    "roll",
    "cs",
    "case",
    "pack",
    "box",
    "sheet",
    "bag",
    "can",
}


def clean(value: Any) -> str:
    """Strip and collapse whitespace; '' for empty cells."""
    if value is None:
        return ""
    return re.sub(r"\s+", " ", str(value)).strip()


def norm_name(value: Any) -> str:
    """Matching key for an ingredient: lower case, no trailing 'lbs'."""
    s = clean(value).lower()
    s = re.sub(r"\s*([/,&+-])\s*", r"\1", s)  # "butter / 3lb" = "butter /3lb"
    s = re.sub(r"\s*\blbs?\.?$", "", s)
    return s.strip()


def display_name(value: Any) -> str:
    s = re.sub(r"\s*\blbs?\.?$", "", clean(value), flags=re.IGNORECASE).strip()
    return s[:1].upper() + s[1:] if s else s


def to_decimal(value: Any) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        d = Decimal(str(value).strip().replace("$", "").replace(",", ""))
    except InvalidOperation:
        return None
    return d if d.is_finite() else None


def supplier_codes(*cells: Any) -> list[str]:
    """'RD' → ['RD']; 'S / A' → ['S', 'A']; 'Rodney' → ['R']. Order kept, no repeats."""
    out: list[str] = []
    for cell in cells:
        for part in re.split(r"[/,&]", clean(cell)):
            p = part.strip()
            if not p:
                continue
            code = SUPPLIER_NAME_TO_CODE.get(p.lower(), p.upper())
            if code not in out:
                out.append(code)
    return out


# ---------------------------------------------------------------------------
# Pastry
# ---------------------------------------------------------------------------


@dataclass
class PastryItem:
    key: str
    name: str
    section: str
    pack_size: Decimal | None = None  # in the recipe unit (g or pieces)
    order_unit: str = ""
    suppliers: list[str] = field(default_factory=list)
    price: Decimal | None = None
    unit_votes: dict[str, int] = field(default_factory=dict)  # recipe unit → rows

    @property
    def base_unit(self) -> str:
        """'g' or 'piece', from the recipe sheets' unit column, else the order unit."""
        votes = {"g": 0, "piece": 0}
        for unit, n in self.unit_votes.items():
            if unit in ("g", "gr", "gram", "grams"):
                votes["g"] += n
            elif unit in PIECE_UNITS:
                votes["piece"] += n
        if votes["g"] or votes["piece"]:
            return "g" if votes["g"] >= votes["piece"] else "piece"
        return "piece" if self.order_unit.lower() in PIECE_UNITS else "g"


@dataclass
class PastryRecipe:
    name: str
    sheet: str
    ingredients: list[tuple[str, Decimal]]  # (item key, qty per student)


@dataclass
class PastryData:
    items: dict[str, PastryItem]
    recipes: list[PastryRecipe]
    warnings: list[str]


def _is_week(name: str) -> bool:
    return name.strip().upper().startswith("WEEK")


def _is_footer(text: str) -> bool:
    t = text.lower()
    return any(t.startswith(f) for f in FOOTER_LABELS)


def read_pastry(path: Path) -> PastryData:
    wb = openpyxl.load_workbook(path, data_only=True, read_only=True)
    items: dict[str, PastryItem] = {}
    warnings: list[str] = []

    def upsert(key: str, name: str, section: str) -> PastryItem:
        if key not in items:
            items[key] = PastryItem(key=key, name=display_name(name), section=section)
        return items[key]

    week_sheets = [n for n in wb.sheetnames if _is_week(n)]
    class_sheets = [
        n for n in wb.sheetnames if not _is_week(n) and n.strip().lower() != "sheet1"
    ]

    # Weekly purchase lists: suppliers, pack, order unit, price.
    for sheet in week_sheets:
        rows = list(wb[sheet].iter_rows(min_row=10, max_col=22, values_only=True))
        section = ""
        for i, row in enumerate(rows):
            row = tuple(row) + (None,) * (22 - len(row))
            name = clean(row[0])
            if not name or _is_footer(name):
                continue
            first, second, pack, unit, price = row[4], row[5], row[14], row[16], row[21]
            if i == 0 or (
                clean(first) == "" and pack in (None, "") and clean(unit) == ""
            ):
                section = name  # row 10 holds the first section name
                continue
            item = upsert(norm_name(name), name, section)
            if item.pack_size is None:
                item.pack_size = to_decimal(pack)
            item.order_unit = item.order_unit or clean(unit)
            if not item.suppliers:
                item.suppliers = supplier_codes(first, second)
            if item.price is None:
                p = to_decimal(price)
                item.price = p if p and p > 0 else None

    # Class sheets: recipe unit per ingredient and the recipes themselves.
    recipes: list[PastryRecipe] = []
    for sheet in class_sheets:
        ws = wb[sheet]
        rows = list(ws.iter_rows(min_row=1, max_col=29, values_only=True))
        if len(rows) < 11:
            continue
        header = tuple(rows[3]) + (None,) * 29
        recipe_cols = [c for c in range(2, 25) if clean(header[c])]
        cols: dict[int, list[tuple[str, Decimal]]] = {c: [] for c in recipe_cols}
        section = ""
        for row in rows[9:]:
            row = tuple(row) + (None,) * (29 - len(row))
            name = clean(row[0])
            if not name or _is_footer(name):
                continue
            unit, pack, order_unit = clean(row[1]).lower(), row[26], clean(row[28])
            if not unit and pack in (None, "") and not order_unit:
                section = name
                continue
            key = norm_name(name)
            item = upsert(key, name, section or "Other")
            if unit and not unit.isdigit():
                item.unit_votes[unit] = item.unit_votes.get(unit, 0) + 1
            if item.pack_size is None:
                item.pack_size = to_decimal(pack)
            item.order_unit = item.order_unit or order_unit
            for c in recipe_cols:
                q = row[c]
                if isinstance(q, (int, float)) and not isinstance(q, bool) and q > 0:
                    cols[c].append((key, Decimal(str(q))))
        for c in recipe_cols:
            if cols[c]:
                recipes.append(
                    PastryRecipe(
                        name=clean(header[c]), sheet=sheet.strip(), ingredients=cols[c]
                    )
                )
    wb.close()

    for item in items.values():
        if item.pack_size is not None and item.pack_size <= 0:
            item.pack_size = None
    return PastryData(items=items, recipes=recipes, warnings=warnings)


# ---------------------------------------------------------------------------
# Cuisine
# ---------------------------------------------------------------------------


@dataclass
class CuisineItem:
    key: str
    name: str
    section: str
    sku: str
    unit: str  # as written, e.g. "lb", "case", "lb/case"
    packaging: str
    price: Decimal | None
    levels: list[int]


def parse_levels(value: Any) -> list[int]:
    return sorted({int(d) for d in re.findall(r"[1-5]", clean(value))})


def read_cuisine(path: Path) -> list[CuisineItem]:
    wb = openpyxl.load_workbook(path, data_only=True, read_only=True)
    ws = wb[wb.sheetnames[0]]  # the week sheets are copies of each other
    items: list[CuisineItem] = []
    seen: set[str] = set()
    section = "Other"
    started = False
    for row in ws.iter_rows(min_row=1, max_col=6, values_only=True):
        row = tuple(row) + (None,) * (6 - len(row))
        code, name, unit, packaging, price, levels = (clean(v) for v in row[:6])
        if code.upper() == "ITEM":  # column header row: items start below
            started = True
            continue
        if not started or not name or _is_footer(name):
            continue
        if not code and not unit and name.isupper():
            section = name.title()
            continue
        key = norm_name(name)
        if key in seen:
            continue
        seen.add(key)
        p = to_decimal(row[4])
        items.append(
            CuisineItem(
                key=key,
                name=display_name(name),
                section=section,
                sku=code,
                unit=unit,
                packaging=packaging,
                price=p if p and p > 0 else None,
                levels=parse_levels(levels),
            )
        )
    wb.close()
    return items


def detect(path: Path) -> str | None:
    """'pastry', 'cuisine' or None, from the workbook's content (not its name)."""
    try:
        wb = openpyxl.load_workbook(path, data_only=True, read_only=True)
    except Exception:  # not a readable workbook
        return None
    try:
        for name in wb.sheetnames[:12]:
            ws = wb[name]
            for row in ws.iter_rows(min_row=1, max_row=10, max_col=3, values_only=True):
                cells = [clean(v).lower() for v in row]
                if "cuisine orders" in cells:
                    return "cuisine"
                if cells and cells[0] == "recette":
                    return "pastry"
        return None
    finally:
        wb.close()
