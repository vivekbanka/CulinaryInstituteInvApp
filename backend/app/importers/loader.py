"""Load parsed spreadsheet data into the database.

Pastry and Cuisine items are kept apart (codes PAS-/CUL-) even when names
match. Runs only while `inventory_items` is empty, inside one transaction: either
everything is imported or nothing is. Anything that can't be read reliably is
skipped and listed in the report for an Admin to fix in the app; nothing is
guessed. Pack sizes are kept exactly as the sheets give them (a pound is 453 g
there), so totals match the spreadsheets.
"""

from __future__ import annotations

import re
import uuid
from collections import Counter
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from sqlalchemy import text
from sqlmodel import Session, func, select

from app.importers.workbooks import CuisineItem, PastryData
from app.models import (
    Dimension,
    InventoryItem,
    ItemCategory,
    ItemLevelRule,
    ItemSubCategory,
    PackType,
    Program,
    Recipe,
    RecipeIngredient,
    SupplierItem,
    Suppliers,
    Unit,
    User,
)
from app.services.prices import add_price
from app.services.unit_parser import AliasIndex, resolve
from app.services.units import UnitConversionError, pack_qty_base

# Supplier legend from the Pastry workbook, plus names written out in it.
SUPPLIERS = {
    "RD": "Restaurant Depot",
    "S": "Sysco",
    "MF": "Martin Food",
    "A": "Amazon",
    "H": "Hardy's",
    "K": "Kroger",
    "L": "Lyly's",
    "WR": "Web Restaurant",
    "B": "Borden",
    "R": "Rodney",
    "BOI": "Boiron",
}
# The Cuisine form has item numbers and prices but no supplier column.
CUISINE_SUPPLIER = ("TBD", "Supplier to confirm (Cuisine order form)")
LOCK_KEY = 74_301_2026  # pg advisory lock: one import at a time


class AlreadyImported(Exception):
    pass


@dataclass
class Report:
    counts: Counter[str] = field(default_factory=Counter)
    warnings: list[str] = field(default_factory=list)

    def warn(self, msg: str) -> None:
        self.warnings.append(msg)

    def summary(self) -> str:
        lines = [f"  {k}: {v}" for k, v in sorted(self.counts.items())]
        lines.append(f"  items to review: {len(self.warnings)}")
        return "\n".join(lines)


def has_inventory(session: Session) -> bool:
    return session.exec(select(func.count()).select_from(InventoryItem)).one() > 0


def _code(text_: str, limit: int = 100) -> str:
    """'Fruits &Vegetables' → 'FruitsVegetables'."""
    words = re.findall(r"[A-Za-z0-9]+", text_)
    return "".join(w[:1].upper() + w[1:] for w in words)[:limit] or "Other"


def _key(text_: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text_.lower())


class Loader:
    def __init__(self, session: Session, owner: User, price_date: date):
        self.s = session
        self.owner = owner
        self.price_date = price_date
        self.report = Report()
        self.idx = AliasIndex(session)
        self.units = {u.code: u for u in session.exec(select(Unit)).all()}
        self.units_by_id = {u.id: u for u in self.units.values()}
        self.packs = {p.code: p for p in session.exec(select(PackType)).all()}
        self.programs = {p.code: p for p in session.exec(select(Program)).all()}
        self.suppliers = {
            s.code.upper(): s for s in session.exec(select(Suppliers)).all() if s.code
        }
        self.categories = {
            _key(c.item_category_name): c
            for c in session.exec(select(ItemCategory)).all()
        }
        self.category_codes = {c.item_category_code for c in self.categories.values()}
        self.subcategories: dict[tuple[uuid.UUID, str], ItemSubCategory] = {
            (sc.item_category_id, _key(sc.item_subcategory_name)): sc
            for sc in session.exec(select(ItemSubCategory)).all()
        }
        self.items_by_key: dict[str, InventoryItem] = {}
        self.primary_taken: set[uuid.UUID] = set()
        # Item numbers continue after any existing PAS-/CUL- codes.
        self.seq: Counter[str] = Counter()
        for code in session.exec(select(InventoryItem.code)).all():
            m = re.fullmatch(r"(PAS|CUL)-(\d+)", code)
            if m:
                self.seq[m[1]] = max(self.seq[m[1]], int(m[2]))

    # --- lookups that create what's missing -----------------------------------

    def program(self, code: str, name: str) -> Program:
        if code not in self.programs:
            p = Program(code=code, name=name, created_by_id=self.owner.id)
            self.s.add(p)
            self.s.flush()
            self.programs[code] = p
            self.report.counts["programs created"] += 1
        return self.programs[code]

    def supplier(self, code: str) -> Suppliers:
        code = code.upper()
        if code not in self.suppliers:
            if code == CUISINE_SUPPLIER[0]:
                name = CUISINE_SUPPLIER[1]
            else:
                name = SUPPLIERS.get(code, f"Supplier {code} (not in the legend)")
                if code not in SUPPLIERS:
                    self.report.warn(
                        f"Supplier code '{code}' isn't in the sheet's legend: created as '{name}'"
                    )
            sup = Suppliers(
                supplier_name=name, code=code[:10], created_by_id=self.owner.id
            )
            self.s.add(sup)
            self.s.flush()
            self.suppliers[code] = sup
            self.report.counts["suppliers created"] += 1
        return self.suppliers[code]

    def subcategory(self, section: str, program: Program) -> ItemSubCategory:
        section = section or "Other"
        cat = self.categories.get(_key(section))
        if cat is None:
            code = _code(section)
            base, n = code, 2
            while code in self.category_codes:
                code = f"{base[:96]}{n}"
                n += 1
            cat = ItemCategory(
                item_category_name=section,
                item_category_code=code,
                created_by_id=self.owner.id,
            )
            self.s.add(cat)
            self.s.flush()
            self.categories[_key(section)] = cat
            self.category_codes.add(code)
            self.report.counts["categories created"] += 1
        sk = (cat.item_category_id, _key(program.name))
        if sk not in self.subcategories:
            sc = ItemSubCategory(
                item_subcategory_name=program.name,
                item_subcategory_code=f"{cat.item_category_code[:90]}-{program.code}",
                item_category_id=cat.item_category_id,
                created_by_id=self.owner.id,
            )
            self.s.add(sc)
            self.s.flush()
            self.subcategories[sk] = sc
            self.report.counts["subcategories created"] += 1
        return self.subcategories[sk]

    def new_item(
        self, prefix: str, name: str, base: str, sub: ItemSubCategory
    ) -> InventoryItem:
        self.seq[prefix] += 1
        item = InventoryItem(
            code=f"{prefix}-{self.seq[prefix]:04d}",
            name=name[:255],
            base_unit_id=self.units[base].id,
            item_subcategory_id=sub.item_subcategory_id,
            created_by_id=self.owner.id,
        )
        self.s.add(item)
        self.s.flush()
        self.report.counts["items"] += 1
        return item

    def pack_type_for(self, text_: str) -> tuple[PackType, bool]:
        """Pack type named in an order-unit text; (loose, False) when none is."""
        t = text_.lower().strip()
        r = resolve(self.s, t, self.idx) if t else None
        if r and r.resolved and r.pack_type_code in self.packs:
            return self.packs[r.pack_type_code], True
        for word in re.split(r"[\s/]+", t):
            for w in (word, word.rstrip("s")):
                if w in self.idx.packs:
                    return self.idx.packs[w], True
        return self.packs["loose"], False

    def add_supplier_item(
        self,
        item: InventoryItem,
        supplier: Suppliers,
        *,
        pack: PackType,
        inner_count: int,
        inner_qty: Decimal,
        inner_unit: Unit,
        label: str,
        sku: str | None,
        want_primary: bool,
        price: Decimal | None,
    ) -> SupplierItem | None:
        base_unit = self.units_by_id[item.base_unit_id]
        try:
            qty_base = pack_qty_base(
                inner_count, inner_qty, inner_unit, item, base_unit
            )
        except UnitConversionError as exc:
            self.report.warn(
                f"{item.code} {item.name}: pack '{label}' not added ({exc})"
            )
            return None
        priority = 1 if want_primary and item.id not in self.primary_taken else 2
        si = SupplierItem(
            supplier_id=supplier.supplier_id,
            item_id=item.id,
            supplier_sku=(sku or None) and sku[:50],
            priority=priority,
            pack_type_id=pack.id,
            inner_count=inner_count,
            inner_qty=inner_qty,
            inner_unit_id=inner_unit.id,
            pack_qty_base=qty_base,
            pack_label=label[:100] or None,
            created_by_id=self.owner.id,
        )
        self.s.add(si)
        self.s.flush()
        if priority == 1:
            self.primary_taken.add(item.id)
        self.report.counts["supplier packs"] += 1
        if price is not None:
            add_price(
                self.s,
                supplier_item_id=si.id,
                unit_price=price,
                effective_from=self.price_date,
                user_id=self.owner.id,
            )
            self.report.counts["prices"] += 1
        return si

    # --- Pastry ------------------------------------------------------------------

    def load_pastry(self, data: PastryData) -> None:
        program = self.program("PAS", "Bakery/Pastry")
        for p in data.items.values():
            sub = self.subcategory(p.section, program)
            item = self.new_item("PAS", p.name, p.base_unit, sub)
            self.items_by_key[p.key] = item
            label = p.order_unit
            if not p.suppliers:
                if p.price:
                    self.report.warn(
                        f"{item.code} {item.name}: has a price but no supplier; price not imported"
                    )
                continue
            if p.pack_size is None:
                self.report.warn(
                    f"{item.code} {item.name}: no pack size in the sheet ('{label or 'none'}'); suppliers not linked"
                )
                continue
            pack, named = self.pack_type_for(label)
            if not named and label and not self.idx.units.get(label.lower().strip()):
                self.report.warn(
                    f"{item.code} {item.name}: order unit '{label}' not recognised; imported as loose"
                )
            for n, code in enumerate(p.suppliers[:2]):
                self.add_supplier_item(
                    item,
                    self.supplier(code),
                    pack=pack,
                    inner_count=1,
                    inner_qty=p.pack_size,
                    inner_unit=self.units[p.base_unit],
                    label=label,
                    sku=None,
                    want_primary=(n == 0),
                    price=p.price if n == 0 else None,
                )
            if len(p.suppliers) > 2:
                self.report.warn(
                    f"{item.code} {item.name}: more than two suppliers ({', '.join(p.suppliers)}); kept the first two"
                )
        self._load_recipes(data, program)

    def _load_recipes(self, data: PastryData, program: Program) -> None:
        seen: dict[tuple[str, tuple[tuple[str, Decimal], ...]], Recipe] = {}
        names: Counter[str] = Counter()
        for r in data.recipes:
            merged: dict[str, Decimal] = {}
            for key, qty in r.ingredients:
                merged[key] = merged.get(key, Decimal(0)) + qty
            fingerprint = (r.name.lower(), tuple(sorted(merged.items())))
            if fingerprint in seen:
                self.report.counts["recipes merged (identical copies)"] += 1
                continue
            names[r.name.lower()] += 1
            name = r.name if names[r.name.lower()] == 1 else f"{r.name} ({r.sheet})"
            recipe = Recipe(
                name=name.title()[:255],
                description=f"Imported from the Pastry class sheet '{r.sheet}'.",
                program_id=program.id,
                owner_id=self.owner.id,
                created_by_id=self.owner.id,
            )
            self.s.add(recipe)
            self.s.flush()
            seen[fingerprint] = recipe
            self.report.counts["recipes"] += 1
            for order, (key, qty) in enumerate(merged.items()):
                item = self.items_by_key[key]
                self.s.add(
                    RecipeIngredient(
                        recipe_id=recipe.id,
                        item_id=item.id,
                        qty_per_student=qty,
                        unit_id=item.base_unit_id,
                        sort_order=order,
                        created_by_id=self.owner.id,
                    )
                )
                self.report.counts["recipe ingredients"] += 1

    # --- Cuisine -----------------------------------------------------------------

    def _cuisine_pack(
        self, c: CuisineItem
    ) -> tuple[str, PackType, int, Decimal, Unit] | None:
        """(base unit, pack type, inner count, inner qty, inner unit) priced per sheet unit."""
        words = [w for w in re.split(r"[\s/]+", c.unit.lower()) if w]
        for w in words:  # sold by weight, volume or the dozen: one unit at a time
            u = self.idx.units.get(w)
            if u and u.code != "piece":
                base = (
                    "g"
                    if u.dimension == Dimension.mass
                    else "ml"
                    if u.dimension == Dimension.volume
                    else "piece"
                )
                return base, self.packs["loose"], 1, Decimal(1), u
        for w in words:
            if w in ("each", "ea") or self.idx.units.get(w, None) is self.units.get(
                "piece"
            ):
                return "piece", self.packs["each"], 1, Decimal(1), self.units["piece"]
            if w in self.idx.packs:
                m = re.match(
                    r"^(\d+)\s*(?:ct|pc|pcs|each|ea|/cs|/case|cs)?$",
                    c.packaging.lower(),
                )
                count = int(m.group(1)) if m and int(m.group(1)) > 0 else None
                if count is None:
                    self.report.warn(
                        f"{c.name}: '{c.unit}' contents unknown (packaging '{c.packaging or 'blank'}'); set to 1 piece per {w}, please check"
                    )
                return (
                    "piece",
                    self.idx.packs[w],
                    1,
                    Decimal(count or 1),
                    self.units["piece"],
                )
        return None

    def load_cuisine(self, items: list[CuisineItem]) -> None:
        program = self.program("CUL", "Culinary")
        tbd = self.supplier(CUISINE_SUPPLIER[0])
        for c in items:
            spec = self._cuisine_pack(c)
            base = spec[0] if spec else "piece"
            # Kept separate from Pastry items of the same name: level rules and
            # packs differ by program (e.g. Cuisine level rules must not limit
            # Pastry courses).
            clash = c.key in self.items_by_key
            name = f"{c.name} (Culinary)" if clash else c.name
            item = self.new_item(
                "CUL", name, base, self.subcategory(c.section, program)
            )
            if clash:
                self.report.counts["cuisine items named '(Culinary)'"] += 1
            else:
                self.items_by_key[c.key] = item
            for level in c.levels:
                self.s.add(
                    ItemLevelRule(
                        item_id=item.id, level=level, created_by_id=self.owner.id
                    )
                )
                self.report.counts["level rules"] += 1
            if spec is None:
                self.report.warn(
                    f"{item.code} {item.name}: unit '{c.unit or 'blank'}' not recognised; no supplier pack or price"
                )
                continue
            _, pack, count, qty, unit = spec
            label = c.unit + (f" · {c.packaging}" if c.packaging else "")
            self.add_supplier_item(
                item,
                tbd,
                pack=pack,
                inner_count=count,
                inner_qty=qty,
                inner_unit=unit,
                label=label,
                sku=c.sku,
                want_primary=True,
                price=c.price,
            )


def run_import(
    session: Session,
    owner: User,
    *,
    pastry: PastryData | None,
    cuisine: list[CuisineItem] | None,
    price_date: date,
) -> Report:
    """Import into an empty inventory. Caller commits (or rolls back for a dry run)."""
    if session.bind is not None and session.bind.dialect.name == "postgresql":
        session.exec(text("SELECT pg_advisory_xact_lock(:k)"), params={"k": LOCK_KEY})  # type: ignore[call-overload]
    if has_inventory(session):
        raise AlreadyImported("Inventory items already exist; import skipped")
    loader = Loader(session, owner, price_date)
    if pastry is not None:
        loader.load_pastry(pastry)
    if cuisine is not None:
        loader.load_cuisine(cuisine)
    return loader.report
