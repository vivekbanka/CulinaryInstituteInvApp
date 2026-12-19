"""Ad-hoc events (Open House, graduation, catering…) ordered with their program's
weekly order. Plain functions; callers commit. Design: docs/brain/plans/event-orders.md.

- The order week is the semester week holding `need_by_date` (default: the event date).
- An event's request is one more request in that week: consolidation, finalize, POs
  and receiving don't change. It can only join a week whose order is still a draft.
- Recipes give quantities per student; for an event they're read per portion.
- Cost: estimated at today's prices until the request is on an order, then the
  event's share of each order line (split by requested quantity) × frozen price.
"""

import math
import uuid
from collections import defaultdict
from datetime import date, datetime, timedelta
from decimal import Decimal

from sqlmodel import Session, col, select

from app.models import (
    Event,
    EventCost,
    EventCostLine,
    EventStatus,
    InventoryItem,
    Order,
    OrderLine,
    OrderLineSource,
    OrderRequest,
    OrderRequestLine,
    OrderStatus,
    RequestStatus,
    Semesters,
    Unit,
)
from app.services.orders import (
    IN_ORDER,
    OrderError,
    active_request_lines,
    open_order,
    reopen_request,
)
from app.services.prices import price_on
from app.services.recipes import primary_packs

MANAGE = "events:manage"


class EventError(ValueError):
    pass


def _now() -> datetime:
    return datetime.now()


def _label(status: object) -> str:
    return str(getattr(status, "value", status))


# --- weeks ----------------------------------------------------------------------------
def _start(semester: Semesters) -> date:
    s = semester.start_date
    return s.date() if isinstance(s, datetime) else s


def semester_week_count(semester: Semesters) -> int:
    end = semester.end_date
    end_d = end.date() if isinstance(end, datetime) else end
    return max(1, math.ceil(((end_d - _start(semester)).days + 1) / 7))


def week_end(semester: Semesters, week_no: int) -> date:
    return _start(semester) + timedelta(days=7 * week_no - 1)


def order_week(session: Session, day: date) -> tuple[Semesters, int]:
    """The active semester and week holding `day`."""
    for semester in session.exec(
        select(Semesters).where(col(Semesters.is_active).is_(True))
    ).all():
        offset = (day - _start(semester)).days
        if offset < 0:
            continue
        week = offset // 7 + 1
        if week <= semester_week_count(semester):
            return semester, week
    raise EventError(
        f"{day.isoformat()} isn't in any semester week, so there's no weekly order to join"
    )


def ensure_week_open(
    session: Session, program_id: uuid.UUID, semester: Semesters, week_no: int
) -> None:
    """Refuse a week whose order is past draft, suggesting an earlier open week."""
    order = open_order(session, program_id, semester.semester_id, week_no)
    if order is None or order.status == OrderStatus.draft:
        return
    today = date.today()
    suggestion = next(
        (
            w
            for w in range(week_no - 1, 0, -1)
            if week_end(semester, w) >= today
            and (
                (o := open_order(session, program_id, semester.semester_id, w)) is None
                or o.status == OrderStatus.draft
            )
        ),
        None,
    )
    hint = (
        f" Set the need-by date in week {suggestion} (its order is still open),"
        if suggestion
        else ""
    )
    raise EventError(
        f"The week {week_no} order is already {_label(order.status)}.{hint}"
        " or ask the Director to return the week's order to draft."
    )


def set_dates(
    session: Session, event: Event, event_date: date, need_by: date | None
) -> None:
    """Validate the dates and derive the order week (semester_id, week_no)."""
    need_by = need_by or event_date
    if need_by > event_date:
        raise EventError("The need-by date can't be after the event")
    semester, week = order_week(session, need_by)
    event.event_date, event.need_by_date = event_date, need_by
    event.semester_id, event.week_no = semester.semester_id, week


# --- request --------------------------------------------------------------------------
def event_request(session: Session, event_id: uuid.UUID) -> OrderRequest | None:
    return session.exec(
        select(OrderRequest).where(
            OrderRequest.event_id == event_id, col(OrderRequest.is_active).is_(True)
        )
    ).first()


def refresh_status(session: Session, event: Event) -> None:
    """planned / requested / done from the request; cancelled stays."""
    if event.status == EventStatus.cancelled:
        return
    request = event_request(session, event.id)
    if request is not None and request.consumed_at is not None:
        status = EventStatus.done
    elif request is not None and request.status in IN_ORDER:
        status = EventStatus.requested
    else:
        status = EventStatus.planned
    if event.status != status:
        event.status = status
        session.add(event)


def ensure_request_week(session: Session, event: Event) -> None:
    """Before a request is submitted or opened: the week's order must take it."""
    semester = session.get(Semesters, event.semester_id)
    if semester is None:
        raise EventError("Semester not found")
    ensure_week_open(session, event.program_id, semester, event.week_no)


def cancel_event(session: Session, event: Event, user_id: uuid.UUID) -> None:
    """Cancel; a request on a draft order is pulled out and the order rebuilt."""
    if event.status == EventStatus.cancelled:
        raise EventError("The event is already cancelled")
    request = event_request(session, event.id)
    if request is not None:
        if request.consumed_at is not None:
            raise EventError(
                "The event's stock was already used; it can't be cancelled"
            )
        if request.status == RequestStatus.consolidated:
            order = session.get(Order, request.order_id) if request.order_id else None
            if order is None or order.status != OrderStatus.draft:
                raise EventError(
                    "The week's order is "
                    f"{_label(order.status) if order else 'gone'}; "
                    "a Director must return it to draft before the event can be cancelled"
                )
            try:
                reopen_request(session, request, "Event cancelled", user_id)
            except OrderError as exc:
                raise EventError(str(exc)) from exc
        request.is_active = False
        request.updated_at, request.updated_by_id = _now(), user_id
        session.add(request)
    event.status = EventStatus.cancelled
    event.updated_at, event.updated_by_id = _now(), user_id
    session.add(event)


# --- cost -------------------------------------------------------------------------------
def event_cost(session: Session, event: Event) -> EventCost:
    request = event_request(session, event.id)
    lines = active_request_lines(session, [request.id]) if request else []
    qty_by_item: dict[uuid.UUID, Decimal] = defaultdict(Decimal)
    for ln in lines:
        qty_by_item[ln.item_id] += Decimal(ln.qty)
    cost_by_item: dict[uuid.UUID, Decimal | None] = {}
    kind = "none"
    if request is not None and request.status == RequestStatus.consolidated:
        kind = "actual"
        cost_by_item = _actual(session, [ln.id for ln in lines])
    elif lines:
        kind = "estimated"
        packs = primary_packs(session, set(qty_by_item))
        today = date.today()
        for item_id, qty in qty_by_item.items():
            si, _ = packs.get(item_id, (None, None))
            price = price_on(session, si.id, today) if si else None
            cost_by_item[item_id] = (
                qty / Decimal(si.pack_qty_base) * Decimal(price)
                if si and price is not None and si.pack_qty_base
                else None
            )
    items = (
        {
            i.id: i
            for i in session.exec(
                select(InventoryItem).where(col(InventoryItem.id).in_(set(qty_by_item)))
            ).all()
        }
        if qty_by_item
        else {}
    )
    units = {u.id: u.code for u in session.exec(select(Unit)).all()}
    out = [
        EventCostLine(
            item_id=item_id,
            item_code=items[item_id].code,
            item_name=items[item_id].name,
            base_unit_code=units.get(items[item_id].base_unit_id, ""),
            qty=qty,
            cost=(
                c.quantize(Decimal("0.01"))
                if (c := cost_by_item.get(item_id)) is not None
                else None
            ),
        )
        for item_id, qty in qty_by_item.items()
    ]
    out.sort(key=lambda x: x.item_name.lower())
    total = sum((x.cost for x in out if x.cost is not None), start=Decimal(0))
    budget = Decimal(event.budget) if event.budget is not None else None
    return EventCost(
        event_id=event.id,
        kind=kind,
        total=total.quantize(Decimal("0.01")),
        unpriced_lines=sum(1 for x in out if x.cost is None),
        portions=event.portions,
        per_portion=(total / event.portions).quantize(Decimal("0.01"))
        if event.portions
        else None,
        budget=budget,
        over_budget=budget is not None and total > budget,
        lines=out,
    )


def _actual(
    session: Session, request_line_ids: list[uuid.UUID]
) -> dict[uuid.UUID, Decimal | None]:
    """item → the event's share of the order lines its request lines went into."""
    out: dict[uuid.UUID, Decimal | None] = {}
    if not request_line_ids:
        return out
    mine = set(request_line_ids)
    order_lines = session.exec(
        select(OrderLine)
        .join(OrderLineSource, col(OrderLineSource.order_line_id) == OrderLine.id)
        .where(
            col(OrderLineSource.request_line_id).in_(mine),
            col(OrderLine.is_active).is_(True),
        )
        .distinct()
    ).all()
    for ol in order_lines:
        sources = session.exec(
            select(col(OrderRequestLine.id), col(OrderRequestLine.qty))
            .join(
                OrderLineSource,
                col(OrderLineSource.request_line_id) == OrderRequestLine.id,
            )
            .where(OrderLineSource.order_line_id == ol.id)
        ).all()
        whole = sum((Decimal(q) for _, q in sources), start=Decimal(0))
        share = sum((Decimal(q) for i, q in sources if i in mine), start=Decimal(0))
        if ol.unit_price_snapshot is None:
            out.setdefault(ol.item_id, None)
            continue
        cost = Decimal(ol.unit_price_snapshot) * Decimal(ol.packs)
        part = cost * share / whole if whole else Decimal(0)
        out[ol.item_id] = (out.get(ol.item_id) or Decimal(0)) + part
    return out
