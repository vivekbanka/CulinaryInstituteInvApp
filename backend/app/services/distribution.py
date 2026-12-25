"""Distribution report: what arrived, split by location, then course level (or event),
then item. Read-only; nothing here changes stock.

Per order line: stock set aside at consolidation (`on_hand_used`) and the packs
received are shared between the request lines behind it. When everything arrived each
level gets what it asked for and the rest is left over for storage; when it didn't,
levels share in proportion to their need, in whole base units (g, ml, pieces).
"""

import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from decimal import ROUND_FLOOR, Decimal

from sqlmodel import Session, col, select

from app.models import (
    CourseOffering,
    Courses,
    DistributionCourse,
    DistributionGroup,
    DistributionLeftover,
    DistributionLocation,
    DistributionOrder,
    DistributionReport,
    DistributionRow,
    Event,
    InventoryItem,
    Locations,
    Order,
    OrderLine,
    OrderLineSource,
    OrderRequest,
    OrderRequestLine,
    OrderStatus,
    Program,
    PurchaseOrder,
    Semesters,
    Suppliers,
    Unit,
)

ZERO, ONE = Decimal(0), Decimal(1)
EVENT, NO_LEVEL = "event", "none"
# ("level", 1..5 or None) or ("event", event id)
GroupKey = tuple[str, int | uuid.UUID | None]


def allot(total: Decimal, needs: list[Decimal]) -> list[Decimal]:
    """Share `total` between `needs`, in proportion and never more than each need.
    The result always adds up to min(total, sum of needs)."""
    whole = sum(needs, ZERO)
    if total >= whole:
        return list(needs)
    if total <= 0:
        return [ZERO] * len(needs)
    exact = [total * n / whole for n in needs]
    out = [x.to_integral_value(ROUND_FLOOR) for x in exact]
    rest = total - sum(out, ZERO)
    # Largest remainder first; ties go to the first need, so results are repeatable.
    order = sorted(range(len(needs)), key=lambda i: (out[i] - exact[i], i))
    while rest > 0:
        for i in order:
            give = min(ONE, rest, needs[i] - out[i])
            out[i] += give
            rest -= give
    return out


@dataclass
class _Cell:
    needed: Decimal = ZERO
    from_stock: Decimal = ZERO
    from_delivery: Decimal = ZERO
    received: bool = False


@dataclass
class _Group:
    courses: dict[uuid.UUID, DistributionCourse] = field(default_factory=dict)
    cells: dict[uuid.UUID, _Cell] = field(default_factory=lambda: defaultdict(_Cell))


def _wanted(key: GroupKey, level: str | None) -> bool:
    if level is None:
        return True
    kind, value = key
    if level == EVENT:
        return kind == EVENT
    if level == NO_LEVEL:
        return kind == "level" and value is None
    return kind == "level" and str(value) == level


def build_distribution(
    session: Session,
    semester: Semesters,
    week_no: int,
    program_ids: set[uuid.UUID],
    purchase_order: PurchaseOrder | None = None,
    location_id: uuid.UUID | None = None,
    level: str | None = None,
) -> DistributionReport:
    """The week's orders of these programs that received something. `level` is
    "1".."5", "none" (courses without a level) or "event"."""
    programs = {p.id: p.name for p in session.exec(select(Program)).all()}
    orders = {
        o.id: o
        for o in session.exec(
            select(Order).where(
                Order.semester_id == semester.semester_id,
                Order.week_no == week_no,
                col(Order.program_id).in_(program_ids),
                col(Order.status).in_([OrderStatus.ordered, OrderStatus.received]),
            )
        ).all()
    }
    stmt = select(OrderLine).where(
        col(OrderLine.order_id).in_(set(orders)), col(OrderLine.is_active).is_(True)
    )
    if purchase_order is not None:
        stmt = stmt.where(OrderLine.purchase_order_id == purchase_order.id)
    lines = list(session.exec(stmt).all())
    started = {
        ln.order_id
        for ln in lines
        if ln.received_packs > 0 or orders[ln.order_id].status == OrderStatus.received
    }
    lines = [ln for ln in lines if ln.order_id in started]
    partial = any(
        ln.received_packs < ln.packs
        and orders[ln.order_id].status == OrderStatus.ordered
        for ln in lines
    )

    sources: dict[uuid.UUID, dict[GroupKey, Decimal]] = defaultdict(
        lambda: defaultdict(lambda: ZERO)
    )
    # (order line, group) → course or event behind it
    people: dict[tuple[uuid.UUID, GroupKey], dict[uuid.UUID, DistributionCourse]] = (
        defaultdict(dict)
    )
    for line_id, qty, request, offering, course, event in session.exec(
        select(  # type: ignore[call-overload]
            col(OrderLineSource.order_line_id),
            col(OrderRequestLine.qty),
            OrderRequest,
            CourseOffering,
            Courses,
            Event,
        )
        .join(
            OrderRequestLine,
            col(OrderRequestLine.id) == OrderLineSource.request_line_id,
        )
        .join(OrderRequest, col(OrderRequest.id) == OrderRequestLine.request_id)
        .outerjoin(CourseOffering, col(CourseOffering.id) == OrderRequest.offering_id)
        .outerjoin(Courses, col(Courses.course_id) == CourseOffering.course_id)
        .outerjoin(Event, col(Event.id) == OrderRequest.event_id)
        .where(col(OrderLineSource.order_line_id).in_({ln.id for ln in lines}))
    ).all():
        key: GroupKey = (EVENT, event.id) if event else ("level", course.level)
        sources[line_id][key] += Decimal(qty)
        people[(line_id, key)][request.id] = DistributionCourse(
            name=event.name if event else course.course_name,
            program_name=programs.get(
                event.program_id if event else course.program_id, ""
            ),
            count=event.portions if event else offering.student_count,
        )

    groups: dict[uuid.UUID, dict[GroupKey, _Group]] = defaultdict(
        lambda: defaultdict(_Group)
    )
    leftovers: dict[uuid.UUID, dict[uuid.UUID, Decimal]] = defaultdict(
        lambda: defaultdict(lambda: ZERO)
    )
    for ln in lines:
        if location_id is not None and ln.location_id != location_id:
            continue
        # A stable order keeps rounding the same on screen, in Excel and in the PDF.
        keys = sorted(sources[ln.id], key=lambda k: (k[0] == EVENT, str(k[1])))
        needs = [sources[ln.id][k] for k in keys]
        stock = allot(Decimal(ln.on_hand_used), needs)
        open_needs = [n - s for n, s in zip(needs, stock, strict=True)]
        received = Decimal(ln.received_packs) * Decimal(ln.pack_qty_base or 0)
        delivered = allot(received, open_needs)
        for key, need, st, dl in zip(keys, needs, stock, delivered, strict=True):
            group = groups[ln.location_id][key]
            group.courses.update(people[(ln.id, key)])
            cell = group.cells[ln.item_id]
            cell.needed += need
            cell.from_stock += st
            cell.from_delivery += dl
            cell.received = cell.received or received > 0
        extra = received - sum(delivered, ZERO)
        if extra > 0:
            leftovers[ln.location_id][ln.item_id] += extra

    items = {
        i.id: i
        for i in session.exec(
            select(InventoryItem).where(
                col(InventoryItem.id).in_({ln.item_id for ln in lines})
            )
        ).all()
    }
    units = {u.id: u.code for u in session.exec(select(Unit)).all()}
    names = {
        loc.location_id: loc.location_name
        for loc in session.exec(select(Locations)).all()
    }

    def rows_of(group: _Group) -> list[DistributionRow]:
        out = []
        for item_id, c in group.cells.items():
            item = items[item_id]
            short = c.needed - c.from_stock - c.from_delivery
            out.append(
                DistributionRow(
                    item_id=item_id,
                    item_code=item.code,
                    item_name=item.name,
                    unit=units.get(item.base_unit_id, ""),
                    needed=c.needed,
                    from_stock=c.from_stock,
                    from_delivery=c.from_delivery,
                    short=short,
                    status="complete"
                    if short <= 0
                    else "short"
                    if c.received
                    else "not_received",
                )
            )
        return sorted(out, key=lambda r: (r.item_name.lower(), r.item_code))

    def public(key: GroupKey, group: _Group) -> DistributionGroup:
        courses = sorted(group.courses.values(), key=lambda c: c.name.lower())
        is_event = key[0] == EVENT
        number = key[1] if isinstance(key[1], int) else None
        return DistributionGroup(
            label=f"Event: {courses[0].name}"
            if is_event
            else f"Level {number}"
            if number
            else "No level",
            level=number,
            is_event=is_event,
            courses=courses,
            rows=rows_of(group),
        )

    locations = []
    for loc in sorted(groups, key=lambda i: names.get(i, "").lower()):
        shown = [public(k, g) for k, g in groups[loc].items() if _wanted(k, level)]
        shown.sort(key=lambda g: (g.is_event, g.level or 99, g.label.lower()))
        # Leftovers belong to the location, not to a level: hidden by a level filter.
        extras = [] if level else leftovers[loc].items()
        if not shown and not extras:
            continue
        locations.append(
            DistributionLocation(
                location_id=loc,
                location_name=names.get(loc, ""),
                groups=shown,
                leftovers=sorted(
                    (
                        DistributionLeftover(
                            item_id=i,
                            item_code=items[i].code,
                            item_name=items[i].name,
                            unit=units.get(items[i].base_unit_id, ""),
                            qty=qty,
                        )
                        for i, qty in extras
                    ),
                    key=lambda x: x.item_name.lower(),
                ),
            )
        )

    supplier = (
        session.get(Suppliers, purchase_order.supplier_id) if purchase_order else None
    )
    return DistributionReport(
        semester_id=semester.semester_id,
        semester_name=semester.semester_name,
        week_no=week_no,
        purchase_order_id=purchase_order.id if purchase_order else None,
        purchase_order_number=purchase_order.number if purchase_order else None,
        supplier_name=supplier.supplier_name if supplier else None,
        partial=partial,
        orders=sorted(
            (
                DistributionOrder(
                    order_id=i,
                    program_name=programs.get(orders[i].program_id, ""),
                    status=getattr(orders[i].status, "value", orders[i].status),
                )
                for i in started
            ),
            key=lambda o: o.program_name.lower(),
        ),
        locations=locations,
    )
