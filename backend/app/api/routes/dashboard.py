"""Dashboard (Phase 5): weekly order cost by program, course level and location, and
recent supplier price changes. Low-stock alerts use GET /stock/?below_par=true.
Prices are shown to whoever can see orders (Directors for their programs, Admin)."""

import uuid
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from fastapi import APIRouter
from sqlmodel import col, select

from app.api.deps import CurrentUser, SessionDep
from app.api.permissions import forbidden
from app.models import (
    CostReport,
    CostRow,
    CourseOffering,
    Courses,
    InventoryItem,
    Locations,
    Order,
    OrderLine,
    OrderLineSource,
    OrderRequest,
    OrderRequestLine,
    OrderStatus,
    PriceChange,
    Program,
    SupplierItem,
    SupplierItemPrice,
    Suppliers,
)
from app.services.orders import Scope

router = APIRouter(prefix="/dashboard", tags=["Dashboard"])
PRICE_VIEWERS = ("orders:view_program", "orders:approve_purchasing", "prices:write")
EVENT = "event"  # cost series key for event requests (levels are ints or None)


def _levels_by_line(
    session: SessionDep, line_ids: list[uuid.UUID]
) -> dict[uuid.UUID, dict[int | str | None, Decimal]]:
    """order line → course level (or EVENT) → requested quantity behind it."""
    out: dict[uuid.UUID, dict[int | str | None, Decimal]] = defaultdict(
        lambda: defaultdict(Decimal)
    )
    if not line_ids:
        return out
    rows = session.exec(
        select(
            col(OrderLineSource.order_line_id),
            col(OrderRequestLine.qty),
            col(Courses.level),
            col(OrderRequest.event_id),
        )
        .join(
            OrderRequestLine,
            col(OrderRequestLine.id) == OrderLineSource.request_line_id,
        )
        .join(OrderRequest, col(OrderRequest.id) == OrderRequestLine.request_id)
        .outerjoin(CourseOffering, col(CourseOffering.id) == OrderRequest.offering_id)
        .outerjoin(Courses, col(Courses.course_id) == CourseOffering.course_id)
        .where(col(OrderLineSource.order_line_id).in_(line_ids))
    ).all()
    for line_id, qty, level, event_id in rows:
        out[line_id][EVENT if event_id else level] += Decimal(qty)
    return out


@router.get("/costs", response_model=CostReport)
def read_costs(
    session: SessionDep,
    current_user: CurrentUser,
    semester_id: uuid.UUID,
    program_id: uuid.UUID | None = None,
) -> Any:
    """Order cost (packs × price frozen on the order) of every order that isn't
    cancelled, per week, program, course level and location."""
    scope = Scope.of(session, current_user)
    if not any(scope.has(p) for p in PRICE_VIEWERS):
        raise forbidden()
    programs = {
        p.id: p.name
        for p in session.exec(select(Program)).all()
        if scope.can_view_program(p.id)
    }
    if program_id is not None:
        if program_id not in programs:
            raise forbidden()
        programs = {program_id: programs[program_id]}
    orders = {
        o.id: o
        for o in session.exec(
            select(Order).where(
                Order.semester_id == semester_id,
                Order.status != OrderStatus.cancelled,
                col(Order.program_id).in_(set(programs) or {uuid.uuid4()}),
            )
        ).all()
    }
    lines = session.exec(
        select(OrderLine).where(
            col(OrderLine.order_id).in_(set(orders) or {uuid.uuid4()}),
            col(OrderLine.is_active).is_(True),
            col(OrderLine.unit_price_snapshot).is_not(None),
            OrderLine.packs > 0,
        )
    ).all()
    levels = _levels_by_line(session, [ln.id for ln in lines])
    locations = {
        loc.location_id: loc.location_name
        for loc in session.exec(select(Locations)).all()
    }
    totals: dict[tuple[int, uuid.UUID, int | str | None, str], Decimal] = defaultdict(
        Decimal
    )
    for ln in lines:
        order = orders[ln.order_id]
        cost = Decimal(ln.unit_price_snapshot) * Decimal(ln.packs)  # type: ignore[arg-type]
        loc = locations.get(ln.location_id, "")
        shares = levels.get(ln.id) or {None: Decimal(1)}
        whole = sum(shares.values()) or Decimal(1)
        for level, qty in shares.items():
            totals[(order.week_no, order.program_id, level, loc)] += cost * qty / whole
    rows = [
        CostRow(
            week_no=week,
            program_id=pid,
            program_name=programs[pid],
            level=None if level == EVENT else level,
            is_event=level == EVENT,
            location_name=loc,
            cost=cost.quantize(Decimal("0.01")),
        )
        for (week, pid, level, loc), cost in totals.items()
    ]
    rows.sort(
        key=lambda r: (
            r.week_no,
            r.program_name,
            100 if r.is_event else r.level or 99,
            r.location_name,
        )
    )
    return CostReport(
        semester_id=semester_id,
        rows=rows,
        total=sum((r.cost for r in rows), start=Decimal(0)),
    )


@router.get("/price-changes", response_model=list[PriceChange])
def read_price_changes(
    session: SessionDep,
    current_user: CurrentUser,
    days: int = 365,
    limit: int = 20,
) -> Any:
    """Price changes that took effect in the last `days` days, biggest change first:
    each supplier item's price in effect today compared with the one before it."""
    scope = Scope.of(session, current_user)
    if not any(scope.has(p) for p in PRICE_VIEWERS):
        raise forbidden()
    today = date.today()
    since = today - timedelta(days=max(days, 1))
    prices = session.exec(
        select(SupplierItemPrice)
        .where(
            col(SupplierItemPrice.is_active).is_(True),
            SupplierItemPrice.effective_from <= today,
        )
        .order_by(
            col(SupplierItemPrice.supplier_item_id),
            col(SupplierItemPrice.effective_from).desc(),
        )
    ).all()
    latest: dict[uuid.UUID, list[SupplierItemPrice]] = defaultdict(list)
    for p in prices:
        if len(latest[p.supplier_item_id]) < 2:
            latest[p.supplier_item_id].append(p)
    changes = [
        (new, old)
        for new, old in (v for v in latest.values() if len(v) == 2)
        if new.effective_from >= since
        and Decimal(old.unit_price) > 0
        and new.unit_price != old.unit_price
    ]
    if not changes:
        return []
    sis = {
        si.id: si
        for si in session.exec(
            select(SupplierItem).where(
                col(SupplierItem.id).in_({new.supplier_item_id for new, _ in changes})
            )
        ).all()
    }
    items = {
        i.id: i
        for i in session.exec(
            select(InventoryItem).where(
                col(InventoryItem.id).in_({si.item_id for si in sis.values()})
            )
        ).all()
    }
    suppliers = {
        s.supplier_id: s.supplier_name for s in session.exec(select(Suppliers)).all()
    }
    out = []
    for new, old in changes:
        si = sis[new.supplier_item_id]
        item = items[si.item_id]
        pct = (Decimal(new.unit_price) - Decimal(old.unit_price)) / Decimal(
            old.unit_price
        )
        out.append(
            PriceChange(
                supplier_item_id=si.id,
                item_code=item.code,
                item_name=item.name,
                supplier_name=suppliers.get(si.supplier_id, ""),
                pack_label=si.pack_label,
                old_price=old.unit_price,
                new_price=new.unit_price,
                change_pct=(pct * 100).quantize(Decimal("0.1")),
                effective_from=new.effective_from,
            )
        )
    out.sort(key=lambda c: abs(c.change_pct), reverse=True)
    return out[: min(max(limit, 1), 200)]
