"""Consumption (Phase 5): when a scheduled week is over, take what the class used out
of stock. Plain functions; callers commit.

What a class uses is its request: the recipe lines (recipe × students, in base units)
plus the extra items added by hand, at the offering's location. A request is consumed
once (`order_requests.consumed_at`). Stock never goes below zero: if less is on hand
than the request needs, what is there is consumed and the rest is a shortfall
(visible on the Consumption page; fix it with a stock count).

Week N of a semester ends on start_date + 7·N − 1 days. A request is due the day
after, once its order is received. An event's request is due the day after the
event, at the event's location (plans/event-orders.md). `consume_due` runs on a timer (app/main.py) and
from the Consumption page; a Director can also consume a single request early.
"""

import uuid
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import func
from sqlmodel import Session, col, select

from app.models import (
    CourseOffering,
    Courses,
    Event,
    Order,
    OrderRequest,
    OrderStatus,
    RequestStatus,
    Semesters,
    StockTransaction,
    StockTxnType,
)
from app.services.events import refresh_status
from app.services.orders import active_request_lines
from app.services.stock import lock_level, post_transaction

REF_TYPE = "order_request"
CONSUMABLE_ORDER = {OrderStatus.ordered, OrderStatus.received}


class ConsumptionError(ValueError):
    pass


@dataclass
class Totals:
    requests: int = 0
    transactions: int = 0
    shortfall_lines: int = 0

    def add(self, other: "Totals") -> None:
        self.requests += other.requests
        self.transactions += other.transactions
        self.shortfall_lines += other.shortfall_lines


def week_end(semester_start: datetime | date, week_no: int) -> date:
    start = (
        semester_start.date()
        if isinstance(semester_start, datetime)
        else semester_start
    )
    return start + timedelta(days=7 * week_no - 1)


def use_ends(
    semester_start: datetime | date, week_no: int, event: Event | None
) -> date:
    """Last day of use: the event date, or the end of the course week."""
    return event.event_date if event is not None else week_end(semester_start, week_no)


def required_by_item(
    session: Session, request_id: uuid.UUID
) -> dict[uuid.UUID, Decimal]:
    need: dict[uuid.UUID, Decimal] = defaultdict(Decimal)
    for ln in active_request_lines(session, [request_id]):
        need[ln.item_id] += Decimal(ln.qty)
    return dict(need)


def consumed_by_item(
    session: Session, request_ids: list[uuid.UUID]
) -> dict[uuid.UUID, dict[uuid.UUID, Decimal]]:
    """request id → item id → quantity taken out (positive)."""
    out: dict[uuid.UUID, dict[uuid.UUID, Decimal]] = defaultdict(dict)
    if not request_ids:
        return out
    rows: list[Any] = session.exec(  # type: ignore[assignment]
        select(
            StockTransaction.ref_id,
            StockTransaction.item_id,
            func.sum(StockTransaction.qty),
        )
        .where(
            StockTransaction.ref_type == REF_TYPE,
            col(StockTransaction.ref_id).in_(request_ids),
            StockTransaction.txn_type == StockTxnType.consume,
        )
        .group_by(col(StockTransaction.ref_id), col(StockTransaction.item_id))
    ).all()
    for ref_id, item_id, qty in rows:
        out[ref_id][item_id] = -Decimal(qty)  # ref_id is set: filtered above
    return out


def consume_request(
    session: Session,
    request: OrderRequest,
    user_id: uuid.UUID | None,
    note: str | None = None,
) -> Totals:
    """Post `consume` transactions for one request (locks it first)."""
    locked = session.exec(
        select(OrderRequest).where(OrderRequest.id == request.id).with_for_update()
    ).one()
    if locked.consumed_at is not None:
        raise ConsumptionError("This request was already consumed")
    if not locked.is_active or locked.status != RequestStatus.consolidated:
        raise ConsumptionError("Only requests on an order can be consumed")
    order = session.get(Order, locked.order_id) if locked.order_id else None
    if order is None or order.status not in CONSUMABLE_ORDER:
        raise ConsumptionError("The order hasn't been placed with suppliers yet")
    event = session.get(Event, locked.event_id) if locked.event_id else None
    offering = (
        session.get(CourseOffering, locked.offering_id) if locked.offering_id else None
    )
    if event is not None:
        location_id, default_note = event.location_id, f"Event: {event.name}"
    elif offering is not None:
        location_id = offering.location_id
        default_note = f"Week {locked.week_no} class use"
    else:
        raise ConsumptionError("Offering not found")

    totals = Totals(requests=1)
    for item_id, need in sorted(required_by_item(session, locked.id).items()):
        level = lock_level(session, item_id, location_id)
        take = min(need, Decimal(level.on_hand))
        if take < need:
            totals.shortfall_lines += 1
        if take <= 0:
            continue
        post_transaction(
            session,
            item_id=item_id,
            location_id=location_id,
            qty=-take,
            txn_type=StockTxnType.consume,
            user_id=user_id,
            ref_type=REF_TYPE,
            ref_id=locked.id,
            note=note or default_note,
        )
        totals.transactions += 1
    now = datetime.now()
    locked.consumed_at, locked.consumed_by_id = now, user_id
    locked.updated_at, locked.updated_by_id = now, user_id
    session.add(locked)
    if event is not None:
        session.flush()
        refresh_status(session, event)
    return totals


def candidates_query(program_ids: set[uuid.UUID] | None = None) -> Any:
    """Requests on a placed order, with offering and course (None for an event),
    event (None for a course), semester and order."""
    q = (
        select(OrderRequest, CourseOffering, Courses, Event, Semesters, Order)  # type: ignore[call-overload]
        .join(Order, col(Order.id) == OrderRequest.order_id)
        .join(Semesters, col(Semesters.semester_id) == Order.semester_id)
        .outerjoin(CourseOffering, col(CourseOffering.id) == OrderRequest.offering_id)
        .outerjoin(Courses, col(Courses.course_id) == CourseOffering.course_id)
        .outerjoin(Event, col(Event.id) == OrderRequest.event_id)
        .where(
            col(OrderRequest.is_active).is_(True),
            OrderRequest.status == RequestStatus.consolidated,
            Order.status != OrderStatus.cancelled,
        )
    )
    if program_ids is not None:
        q = q.where(col(Order.program_id).in_(program_ids or {uuid.uuid4()}))
    return q


def consume_due(
    session: Session,
    today: date,
    user_id: uuid.UUID | None,
    program_ids: set[uuid.UUID] | None = None,
) -> Totals:
    """Consume every request whose week has ended and whose order was received.
    Rows another worker holds are skipped, so concurrent runs don't double-post."""
    totals = Totals()
    rows = session.exec(
        candidates_query(program_ids)
        .where(
            col(OrderRequest.consumed_at).is_(None),
            Order.status == OrderStatus.received,
        )
        .with_for_update(of=OrderRequest, skip_locked=True)
    ).all()
    for request, _off, _course, event, semester, _order in rows:
        if use_ends(semester.start_date, request.week_no, event) >= today:
            continue
        totals.add(consume_request(session, request, user_id))
    return totals
