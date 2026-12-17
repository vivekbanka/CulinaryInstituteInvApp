"""On-demand program report: what a program ordered over a range of weeks in one
semester, per item, with quantities, packs, price and cost, grouped by item
category. Built from the order lines of every order that isn't cancelled; cost is
packs × the price frozen on each order, as on the dashboard."""

import io
import uuid
from collections import defaultdict
from decimal import Decimal

from openpyxl import Workbook
from openpyxl.styles import Alignment
from sqlmodel import Session, col, select

from app.models import (
    InventoryItem,
    ItemCategory,
    ItemSubCategory,
    Order,
    OrderLine,
    OrderStatus,
    Program,
    ProgramReport,
    ProgramReportCategory,
    ProgramReportOrder,
    ProgramReportRow,
    Semesters,
    SupplierItem,
    Suppliers,
    Unit,
)
from app.services.order_export import (
    BOLD,
    MONEY_FMT,
    QTY_FMT,
    SECTION_FILL,
    TITLE,
    _header,
    _num,
    _widths,
)

UNCATEGORISED = "Uncategorised"
CENTS = Decimal("0.01")


def build_program_report(
    session: Session,
    program: Program,
    semester: Semesters,
    week_from: int,
    week_to: int,
) -> ProgramReport:
    orders = session.exec(
        select(Order)
        .where(
            Order.program_id == program.id,
            Order.semester_id == semester.semester_id,
            Order.status != OrderStatus.cancelled,
            Order.week_no >= week_from,
            Order.week_no <= week_to,
        )
        .order_by(col(Order.week_no))
    ).all()
    week_of = {o.id: o.week_no for o in orders}
    lines = session.exec(
        select(OrderLine).where(
            col(OrderLine.order_id).in_(set(week_of) or {uuid.uuid4()}),
            col(OrderLine.is_active).is_(True),
        )
    ).all()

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
    subcats = {
        s.item_subcategory_id: s for s in session.exec(select(ItemSubCategory)).all()
    }
    cats = {
        c.item_category_id: c.item_category_name
        for c in session.exec(select(ItemCategory)).all()
    }
    supplier_of = {
        si.id: si.supplier_id
        for si in session.exec(
            select(SupplierItem).where(
                col(SupplierItem.id).in_(
                    {ln.supplier_item_id for ln in lines if ln.supplier_item_id}
                    or {uuid.uuid4()}
                )
            )
        ).all()
    }
    supplier_names = {
        s.supplier_id: s.supplier_name for s in session.exec(select(Suppliers)).all()
    }

    by_item: dict[uuid.UUID, list[OrderLine]] = defaultdict(list)
    for ln in lines:
        by_item[ln.item_id].append(ln)

    grouped: dict[str, list[ProgramReportRow]] = defaultdict(list)
    for item_id, item_lines in by_item.items():
        item = items[item_id]
        sub = (
            subcats.get(item.item_subcategory_id) if item.item_subcategory_id else None
        )
        category = (
            cats.get(sub.item_category_id, UNCATEGORISED) if sub else UNCATEGORISED
        )
        priced = [ln for ln in item_lines if ln.unit_price_snapshot is not None]
        priced_packs = sum((Decimal(ln.packs) for ln in priced), start=Decimal(0))
        cost = (
            sum(
                (Decimal(ln.packs) * Decimal(ln.unit_price_snapshot) for ln in priced),  # type: ignore[arg-type]
                start=Decimal(0),
            )
            if priced
            else None
        )
        labels = {ln.pack_label for ln in item_lines if ln.pack_label}
        suppliers = {
            supplier_of[ln.supplier_item_id]
            for ln in item_lines
            if ln.supplier_item_id in supplier_of
        }
        grouped[category].append(
            ProgramReportRow(
                item_id=item_id,
                item_code=item.code,
                item_name=item.name,
                subcategory_name=sub.item_subcategory_name if sub else None,
                unit=units.get(item.base_unit_id, ""),
                requested_qty=sum(
                    (Decimal(ln.requested_qty) for ln in item_lines), start=Decimal(0)
                ),
                on_hand_used=sum(
                    (Decimal(ln.on_hand_used) for ln in item_lines), start=Decimal(0)
                ),
                net_qty=sum(
                    (Decimal(ln.net_qty) for ln in item_lines), start=Decimal(0)
                ),
                packs=sum((Decimal(ln.packs) for ln in item_lines), start=Decimal(0)),
                pack_label=labels.pop() if len(labels) == 1 else None,
                supplier_name=(
                    supplier_names.get(next(iter(suppliers)))
                    if len(suppliers) == 1
                    else ("Several" if suppliers else None)
                ),
                unit_price=(
                    (cost / priced_packs).quantize(CENTS)
                    if cost is not None and priced_packs
                    else None
                ),
                cost=cost.quantize(CENTS) if cost is not None else None,
                unpriced_packs=sum(
                    (
                        Decimal(ln.packs)
                        for ln in item_lines
                        if ln.unit_price_snapshot is None
                    ),
                    start=Decimal(0),
                ),
                weeks=sorted({week_of[ln.order_id] for ln in item_lines}),
            )
        )

    categories = [
        ProgramReportCategory(
            name=name,
            rows=sorted(
                rows, key=lambda r: (r.subcategory_name or "", r.item_name.lower())
            ),
            cost=sum((r.cost or Decimal(0) for r in rows), start=Decimal(0)),
        )
        for name, rows in grouped.items()
    ]
    categories.sort(key=lambda c: (c.name == UNCATEGORISED, c.name.lower()))
    return ProgramReport(
        program_id=program.id,
        program_name=program.name,
        semester_id=semester.semester_id,
        semester_name=semester.semester_name,
        week_from=week_from,
        week_to=week_to,
        orders=[
            ProgramReportOrder(
                order_id=o.id,
                week_no=o.week_no,
                status=str(OrderStatus(o.status).value),
            )
            for o in orders
        ],
        categories=categories,
        total=sum((c.cost for c in categories), start=Decimal(0)),
        item_count=sum(len(c.rows) for c in categories),
    )


def build_program_report_workbook(report: ProgramReport) -> bytes:
    wb = Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = "Program report"
    ws.cell(
        row=1, column=1, value=f"{report.program_name}: quantities and cost"
    ).font = TITLE
    weeks = (
        f"week {report.week_from}"
        if report.week_from == report.week_to
        else f"weeks {report.week_from}–{report.week_to}"
    )
    ws.cell(row=2, column=1, value=f"{report.semester_name}, {weeks}")
    ws.cell(
        row=3,
        column=1,
        value=(
            "Orders: "
            + (
                ", ".join(f"week {o.week_no} ({o.status})" for o in report.orders)
                or "none"
            )
            + ". Cost = packs × price frozen on each order; cancelled orders are left out."
        ),
    )
    titles = [
        "Code",
        "Item",
        "Subcategory",
        "Unit",
        "Needed",
        "On hand used",
        "To order",
        "Packs",
        "Pack",
        "Supplier",
        "Avg price / pack",
        "Cost",
        "Weeks",
    ]
    row = 5
    _header(ws, row, titles)
    for cat in report.categories:
        row += 1
        cell = ws.cell(row=row, column=1, value=cat.name)
        for c in range(1, len(titles) + 1):
            ws.cell(row=row, column=c).fill = SECTION_FILL
        cell.font = BOLD
        for r in cat.rows:
            row += 1
            values: list[str | float | None] = [
                r.item_code,
                r.item_name,
                r.subcategory_name,
                r.unit,
                _num(r.requested_qty),
                _num(r.on_hand_used),
                _num(r.net_qty),
                _num(r.packs),
                r.pack_label or ("Several" if r.packs else None),
                r.supplier_name or "No supplier",
                _num(r.unit_price),
                _num(r.cost),
                ", ".join(str(w) for w in r.weeks),
            ]
            for c, v in enumerate(values, start=1):
                ws.cell(row=row, column=c, value=v)
            for c in (5, 6, 7, 8):
                ws.cell(row=row, column=c).number_format = QTY_FMT
            for c in (11, 12):
                ws.cell(row=row, column=c).number_format = MONEY_FMT
        row += 1
        ws.cell(row=row, column=11, value=f"{cat.name} total").font = BOLD
        total = ws.cell(row=row, column=12, value=_num(cat.cost))
        total.font, total.number_format = BOLD, MONEY_FMT
    row += 2
    ws.cell(row=row, column=11, value="Program total").font = BOLD
    grand = ws.cell(row=row, column=12, value=_num(report.total))
    grand.font, grand.number_format = BOLD, MONEY_FMT
    for c in range(1, len(titles) + 1):
        ws.cell(row=5, column=c).alignment = Alignment(
            wrap_text=True, vertical="center"
        )
    _widths(ws, {1: 12, 2: 34, 3: 20, 4: 7, 9: 16, 10: 22, 13: 14})
    ws.freeze_panes = "C6"
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
