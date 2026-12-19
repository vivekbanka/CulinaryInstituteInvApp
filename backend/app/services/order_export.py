"""Order download as .xlsx, laid out like the Pastry/Cuisine order spreadsheets:
items grouped by section, quantity needed per course level and location, packs
per location, supplier, price and cost; then one sheet per supplier."""

import io
import re
import uuid
from collections import defaultdict
from decimal import Decimal

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet
from sqlmodel import Session, col, select

from app.models import (
    CourseOffering,
    Courses,
    InventoryItem,
    ItemSubCategory,
    Locations,
    Order,
    OrderLine,
    OrderLineSource,
    OrderRequest,
    OrderRequestLine,
    Program,
    PurchaseOrderDetail,
    Semesters,
    SupplierItem,
    Suppliers,
    Unit,
)
from app.services.orders import active_order_lines

BOLD = Font(bold=True)
TITLE = Font(bold=True, size=14)
HEADER_FILL = PatternFill("solid", fgColor="F2EDE4")  # brand tint (cil.tint)
SECTION_FILL = PatternFill("solid", fgColor="E6E1D8")  # brand stone
QTY_FMT = "#,##0.###"
MONEY_FMT = "$#,##0.00"


def _num(v: Decimal | None) -> float | None:
    return float(v) if v is not None else None


def _sheet_name(name: str, used: set[str]) -> str:
    base = re.sub(r"[\[\]:*?/\\]", " ", name).strip()[:28] or "Supplier"
    candidate, n = base, 2
    while candidate.lower() in used:
        candidate, n = f"{base[:25]} {n}", n + 1
    used.add(candidate.lower())
    return candidate


def _header(ws: Worksheet, row: int, titles: list[str]) -> None:
    for c, title in enumerate(titles, start=1):
        cell = ws.cell(row=row, column=c, value=title)
        cell.font, cell.fill = BOLD, HEADER_FILL
        cell.alignment = Alignment(wrap_text=True, vertical="center")
    ws.freeze_panes = f"D{row + 1}"


def _widths(ws: Worksheet, widths: dict[int, int], default: int = 12) -> None:
    for c in range(1, ws.max_column + 1):
        ws.column_dimensions[get_column_letter(c)].width = widths.get(c, default)


def build_order_workbook(session: Session, order: Order) -> bytes:
    lines = active_order_lines(session, order.id)
    program = session.get(Program, order.program_id)
    semester = session.get(Semesters, order.semester_id)

    items = {
        i.id: i
        for i in session.exec(
            select(InventoryItem).where(
                col(InventoryItem.id).in_(
                    {ln.item_id for ln in lines} or {uuid.uuid4()}
                )
            )
        ).all()
    }
    units = {u.id: u.code for u in session.exec(select(Unit)).all()}
    sections = {
        s.item_subcategory_id: s.item_subcategory_name
        for s in session.exec(select(ItemSubCategory)).all()
    }
    locations = {
        loc.location_id: loc.location_name
        for loc in session.exec(select(Locations)).all()
    }
    supplier_items = {
        si.id: si
        for si in session.exec(
            select(SupplierItem).where(
                col(SupplierItem.id).in_(
                    {ln.supplier_item_id for ln in lines if ln.supplier_item_id}
                    or {uuid.uuid4()}
                )
            )
        ).all()
    }
    suppliers = {
        s.supplier_id: s.supplier_name for s in session.exec(select(Suppliers)).all()
    }

    # Quantity needed per (item, level, location), traced through the request lines.
    # Level 0 stands for event requests (courses have levels 1–5 or none).
    by_level: dict[tuple[uuid.UUID, int | None, uuid.UUID], Decimal] = defaultdict(
        Decimal
    )
    line_ids = [ln.id for ln in lines]
    if line_ids:
        rows = session.exec(
            select(OrderLine, OrderRequestLine, Courses, OrderRequest)
            .join(OrderLineSource, col(OrderLineSource.order_line_id) == OrderLine.id)
            .join(
                OrderRequestLine,
                col(OrderRequestLine.id) == OrderLineSource.request_line_id,
            )
            .join(OrderRequest, col(OrderRequest.id) == OrderRequestLine.request_id)
            .outerjoin(
                CourseOffering, col(CourseOffering.id) == OrderRequest.offering_id
            )
            .outerjoin(Courses, col(Courses.course_id) == CourseOffering.course_id)
            .where(col(OrderLine.id).in_(line_ids))
        ).all()
        for ol, rl, course, req in rows:
            level = 0 if req.event_id else course.level
            by_level[(ol.item_id, level, ol.location_id)] += Decimal(rl.qty)

    loc_ids = sorted(
        {ln.location_id for ln in lines}, key=lambda i: locations.get(i, "")
    )
    level_cols = sorted(
        {(lvl, loc) for (_, lvl, loc) in by_level},
        key=lambda k: (100 if k[0] == 0 else k[0] or 99, locations.get(k[1], "")),
    )

    # One row per item: location lines side by side.
    per_item: dict[uuid.UUID, dict[uuid.UUID, OrderLine]] = defaultdict(dict)
    for ln in lines:
        per_item[ln.item_id][ln.location_id] = ln

    def section_of(item_id: uuid.UUID) -> str:
        item = items[item_id]
        return (
            sections.get(item.item_subcategory_id, "Other")
            if item.item_subcategory_id
            else "Other"
        )

    wb = Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = "Order"
    ws["A1"] = (
        f"{program.name if program else ''} order: {semester.semester_name if semester else ''}, week {order.week_no}"
    )
    ws["A1"].font = TITLE
    ws["A2"] = (
        f"Status: {getattr(order.status, 'value', order.status)}. Quantities in base units (g, ml, piece)."
    )

    titles = ["Section", "Code", "Item", "Unit"]
    titles += [
        f"Events {locations.get(loc, '')}"
        if lvl == 0
        else f"L{lvl} {locations.get(loc, '')}"
        if lvl
        else f"No level {locations.get(loc, '')}"
        for lvl, loc in level_cols
    ]
    for loc in loc_ids:
        name = locations.get(loc, "")
        titles += [f"{name} need", f"{name} on hand", f"{name} packs"]
    titles += ["Total packs", "Pack", "Supplier", "Unit price", "Cost"]
    header_row = 4
    _header(ws, header_row, titles)

    row = header_row + 1
    total_cost = Decimal(0)
    supplier_rows: dict[
        str, list[tuple[InventoryItem, OrderLine, dict[uuid.UUID, OrderLine]]]
    ] = defaultdict(list)
    ordered = sorted(
        per_item, key=lambda i: (section_of(i).lower(), items[i].name.lower())
    )
    current_section = None
    for item_id in ordered:
        item, by_loc = items[item_id], per_item[item_id]
        section = section_of(item_id)
        if section != current_section:
            current_section = section
            cell = ws.cell(row=row, column=1, value=section)
            cell.font = BOLD
            for c in range(1, len(titles) + 1):
                ws.cell(row=row, column=c).fill = SECTION_FILL
            row += 1
        first = next(iter(by_loc.values()))
        values: list[str | float | None] = [
            section,
            item.code,
            item.name,
            units.get(item.base_unit_id),
        ]
        values += [_num(by_level.get((item_id, lvl, loc))) for lvl, loc in level_cols]
        total_packs = Decimal(0)
        for loc in loc_ids:
            at = by_loc.get(loc)
            values += [
                _num(at.requested_qty) if at else None,
                _num(at.on_hand_used) if at else None,
                _num(at.packs) if at else None,
            ]
            total_packs += Decimal(at.packs) if at else Decimal(0)
        price = first.unit_price_snapshot
        cost = Decimal(price) * total_packs if price is not None else None
        total_cost += cost or Decimal(0)
        si = (
            supplier_items.get(first.supplier_item_id)
            if first.supplier_item_id
            else None
        )
        supplier = suppliers.get(si.supplier_id) if si else None
        values += [
            _num(total_packs),
            first.pack_label,
            supplier or "No supplier",
            _num(price),
            _num(cost),
        ]
        for c, v in enumerate(values, start=1):
            cell = ws.cell(row=row, column=c, value=v)
            if isinstance(v, float):
                cell.number_format = MONEY_FMT if c >= len(titles) - 1 else QTY_FMT
        supplier_rows[supplier or "No supplier"].append((item, first, by_loc))
        row += 1
    ws.cell(row=row + 1, column=len(titles) - 1, value="Total").font = BOLD
    total = ws.cell(row=row + 1, column=len(titles), value=float(total_cost))
    total.font, total.number_format = BOLD, MONEY_FMT
    _widths(ws, {1: 18, 2: 12, 3: 34, len(titles) - 3: 18, len(titles) - 2: 20})

    # One sheet per supplier: what to phone in.
    used = {"order"}
    for supplier, entries in sorted(supplier_rows.items()):
        sws = wb.create_sheet(_sheet_name(supplier, used))
        sws["A1"] = f"{supplier}: week {order.week_no}"
        sws["A1"].font = TITLE
        stitles = ["SKU", "Code", "Item", "Pack"]
        stitles += [f"{locations.get(loc, '')} packs" for loc in loc_ids]
        stitles += ["Total packs", "Unit price", "Cost"]
        _header(sws, 3, stitles)
        srow, stotal = 4, Decimal(0)
        for item, first, by_loc in sorted(entries, key=lambda e: e[0].name.lower()):
            si = (
                supplier_items.get(first.supplier_item_id)
                if first.supplier_item_id
                else None
            )
            per_loc = [
                Decimal(by_loc[loc].packs) if loc in by_loc else Decimal(0)
                for loc in loc_ids
            ]
            packs = sum(per_loc, Decimal(0))
            price = first.unit_price_snapshot
            cost = Decimal(price) * packs if price is not None else None
            stotal += cost or Decimal(0)
            values = [
                si.supplier_sku if si else None,
                item.code,
                item.name,
                first.pack_label,
            ]
            values += [_num(p) for p in per_loc] + [
                _num(packs),
                _num(price),
                _num(cost),
            ]
            for c, v in enumerate(values, start=1):
                cell = sws.cell(row=srow, column=c, value=v)
                if isinstance(v, float):
                    cell.number_format = MONEY_FMT if c >= len(stitles) - 1 else QTY_FMT
            srow += 1
        sws.cell(row=srow + 1, column=len(stitles) - 1, value="Total").font = BOLD
        st = sws.cell(row=srow + 1, column=len(stitles), value=float(stotal))
        st.font, st.number_format = BOLD, MONEY_FMT
        _widths(sws, {3: 34, 4: 20})

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def build_purchase_order_workbook(po: PurchaseOrderDetail) -> bytes:
    """One purchase order: supplier header, then lines by location."""
    wb = Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = f"PO {po.number}"
    ws["A1"] = f"Purchase order PO-{po.number}"
    ws["A1"].font = TITLE
    info = [
        ("Supplier", po.supplier_name),
        ("Contact", po.supplier_contact),
        ("Phone", po.supplier_phone),
        ("Email", po.supplier_email),
        ("Semester", f"{po.semester_name}, week {po.week_no}"),
        ("Deliver by", po.expected_date.isoformat() if po.expected_date else None),
        ("Note", po.note),
    ]
    row = 2
    for label, value in info:
        if value:
            ws.cell(row=row, column=1, value=label).font = BOLD
            ws.cell(row=row, column=2, value=value)
            row += 1
    row += 1
    titles = ["Deliver to", "SKU", "Item", "Pack", "Packs", "Unit price", "Cost"]
    _header(ws, row, titles)
    ws.freeze_panes = f"A{row + 1}"
    lines = sorted(po.lines, key=lambda x: (x.location_name, x.item_name.lower()))
    for ln in lines:
        row += 1
        values = [
            ln.location_name,
            ln.supplier_sku,
            f"{ln.item_code} {ln.item_name}",
            ln.pack_label,
            _num(ln.packs),
            _num(ln.unit_price),
            _num(ln.line_cost),
        ]
        for c, v in enumerate(values, start=1):
            cell = ws.cell(row=row, column=c, value=v)
            if isinstance(v, float):
                cell.number_format = QTY_FMT if c == 5 else MONEY_FMT
    ws.cell(row=row + 2, column=6, value="Total").font = BOLD
    total = ws.cell(row=row + 2, column=7, value=float(po.total_cost))
    total.font, total.number_format = BOLD, MONEY_FMT
    _widths(ws, {1: 16, 2: 14, 3: 40, 4: 18})
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
