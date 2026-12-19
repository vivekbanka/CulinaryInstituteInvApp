"""Order requests and consolidated orders (Phase 4). Plain functions; callers commit.

Flow (docs/brain/roadmap.md):
- request: draft → submitted → (returned → submitted) → consolidated
- order:   draft → finalized → purchasing_approved → ordered → received, or cancelled

Access (docs/brain/roles.md), enforced here and not only in the screens:
- `orders:request_own`: requests for offerings the user teaches (offering_faculty)
- `orders:request_program`: requests for any offering in programs the user directs
- `orders:view_program`: read requests and orders in those programs
- `academic:all` widens both to every program
- event requests (`event_id` set, no offering): Faculty in `event_staff` edit with
  `orders:request_own`; Directors with `orders:request_program` in the event's program.
  They join the program's weekly order like a course request (plans/event-orders.md).
"""

import uuid
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

from sqlmodel import Session, col, select

from app.api.permissions import get_user_permissions
from app.models import (
    CourseOffering,
    Courses,
    Event,
    EventStaff,
    EventStatus,
    InventoryItem,
    LineSource,
    OfferingFaculty,
    Order,
    OrderLine,
    OrderLineAdjustment,
    OrderLineSource,
    OrderRequest,
    OrderRequestLine,
    OrderRequestRecipe,
    OrderStatus,
    RequestStatus,
    StockLevel,
    StockTxnType,
    Unit,
    User,
)
from app.services.academic import (
    ALL_SCOPE,
    directed_program_ids,
    item_allowed_for_level,
)
from app.services.prices import price_on
from app.services.purchasing import PurchasingError, release_order
from app.services.recipes import (
    RecipeError,
    ingredient_base_qty,
    primary_packs,
    recipe_totals,
)
from app.services.stock import post_transaction
from app.services.units import UnitConversionError, packs_needed

EDITABLE = {RequestStatus.draft, RequestStatus.returned}
IN_ORDER = {RequestStatus.submitted, RequestStatus.consolidated}


class OrderError(ValueError):
    pass


def _now() -> datetime:
    return datetime.now()


def _label(status: object) -> str:
    """Status read from the database is a plain str; a new one is the enum."""
    return str(getattr(status, "value", status))


# --- access ------------------------------------------------------------------------
@dataclass
class Scope:
    """What the user may do, computed once per request."""

    user: User
    perms: set[str]
    directed: set[uuid.UUID]

    @classmethod
    def of(cls, session: Session, user: User) -> "Scope":
        return cls(
            user,
            get_user_permissions(session, user),
            directed_program_ids(session, user),
        )

    def has(self, perm: str) -> bool:
        return self.user.is_superuser or perm in self.perms

    @property
    def all_programs(self) -> bool:
        return self.has(ALL_SCOPE)

    def in_program(self, program_id: uuid.UUID | None) -> bool:
        return self.all_programs or (
            program_id is not None and program_id in self.directed
        )

    def can_view_program(self, program_id: uuid.UUID | None) -> bool:
        if self.has("orders:approve_purchasing") or self.has("stock:receive"):
            return True
        return (
            self.has("orders:view_program") or self.has("orders:request_program")
        ) and self.in_program(program_id)

    def can_consolidate(self, program_id: uuid.UUID | None) -> bool:
        return self.has("orders:consolidate") and self.in_program(program_id)


def teaches(session: Session, user_id: uuid.UUID, offering_id: uuid.UUID) -> bool:
    return (
        session.exec(
            select(OfferingFaculty.id).where(
                OfferingFaculty.offering_id == offering_id,
                OfferingFaculty.user_id == user_id,
                col(OfferingFaculty.is_active).is_(True),
            )
        ).first()
        is not None
    )


def request_access(
    session: Session, scope: Scope, offering: CourseOffering, course: Courses
) -> str | None:
    """'edit' (create, change, submit), 'view', or None."""
    if scope.has("orders:request_program") and scope.in_program(course.program_id):
        return "edit"
    if scope.has("orders:request_own") and (
        scope.all_programs or teaches(session, scope.user.id, offering.id)
    ):
        return "edit"
    if scope.can_view_program(course.program_id):
        return "view"
    return None


def staffs(session: Session, user_id: uuid.UUID, event_id: uuid.UUID) -> bool:
    return (
        session.exec(
            select(EventStaff.id).where(
                EventStaff.event_id == event_id,
                EventStaff.user_id == user_id,
                col(EventStaff.is_active).is_(True),
            )
        ).first()
        is not None
    )


def event_access(session: Session, scope: Scope, event: Event) -> str | None:
    """Access to an event's request: 'edit', 'view', or None. A cancelled event is
    read-only."""
    staffed = staffs(session, scope.user.id, event.id)
    editable = event.is_active and event.status != EventStatus.cancelled
    if editable and (
        (scope.has("orders:request_program") and scope.in_program(event.program_id))
        or (scope.has("orders:request_own") and (scope.all_programs or staffed))
    ):
        return "edit"
    if scope.can_view_program(event.program_id) or staffed:
        return "view"
    return None


@dataclass
class RequestCtx:
    """What a request belongs to: a course offering or an event."""

    request: OrderRequest
    offering: CourseOffering | None
    course: Courses | None
    event: Event | None

    @property
    def program_id(self) -> uuid.UUID | None:
        return self.event.program_id if self.event else self.course.program_id  # type: ignore[union-attr]

    @property
    def semester_id(self) -> uuid.UUID:
        return self.event.semester_id if self.event else self.offering.semester_id  # type: ignore[union-attr]

    @property
    def location_id(self) -> uuid.UUID:
        return self.event.location_id if self.event else self.offering.location_id  # type: ignore[union-attr]

    @property
    def level(self) -> int | None:
        """Course level for the item rules; events have none (no rules apply)."""
        return None if self.event else self.course.level  # type: ignore[union-attr]

    @property
    def name(self) -> str:
        return self.event.name if self.event else self.course.course_name  # type: ignore[union-attr]

    @property
    def default_count(self) -> int:
        """Students of the offering, or the event's portions."""
        return self.event.portions if self.event else self.offering.student_count  # type: ignore[union-attr]


def request_ctx(session: Session, request: OrderRequest) -> RequestCtx:
    if request.event_id is not None:
        event = session.get(Event, request.event_id)
        if event is None:
            raise OrderError("Event not found")
        return RequestCtx(request, None, None, event)
    offering = session.get(CourseOffering, request.offering_id)
    course = session.get(Courses, offering.course_id) if offering else None
    if offering is None or course is None:
        raise OrderError("Offering not found")
    return RequestCtx(request, offering, course, None)


def ctx_access(session: Session, scope: Scope, ctx: RequestCtx) -> str | None:
    if ctx.event is not None:
        return event_access(session, scope, ctx.event)
    assert ctx.offering is not None and ctx.course is not None
    return request_access(session, scope, ctx.offering, ctx.course)


# --- requests ------------------------------------------------------------------------
def active_request_recipes(
    session: Session, request_id: uuid.UUID
) -> list[OrderRequestRecipe]:
    return list(
        session.exec(
            select(OrderRequestRecipe)
            .where(
                OrderRequestRecipe.request_id == request_id,
                col(OrderRequestRecipe.is_active).is_(True),
            )
            .order_by(col(OrderRequestRecipe.created_at))
        ).all()
    )


def active_request_lines(
    session: Session, request_ids: list[uuid.UUID]
) -> list[OrderRequestLine]:
    if not request_ids:
        return []
    return list(
        session.exec(
            select(OrderRequestLine)
            .where(
                col(OrderRequestLine.request_id).in_(request_ids),
                col(OrderRequestLine.is_active).is_(True),
            )
            .order_by(col(OrderRequestLine.created_at))
        ).all()
    )


def ensure_editable(request: OrderRequest) -> None:
    if not request.is_active or request.status not in EDITABLE:
        raise OrderError(
            f"The request is {_label(request.status)}; it can't be changed now"
        )


def recalculate(session: Session, request: OrderRequest, user_id: uuid.UUID) -> None:
    """Replace the request's recipe lines with Σ qty_per_student × students.

    Old recipe lines are deactivated (kept for history); manual lines stay.
    """
    now = _now()
    for line in active_request_lines(session, [request.id]):
        if line.source == LineSource.recipe:
            line.is_active, line.updated_at, line.updated_by_id = False, now, user_id
            session.add(line)
    for rr in active_request_recipes(session, request.id):
        try:
            totals = recipe_totals(session, [(rr.recipe_id, rr.student_count)])
        except RecipeError as exc:
            raise OrderError(str(exc)) from exc
        for t in totals:
            if t.total_base > 0:
                session.add(
                    OrderRequestLine(
                        request_id=request.id,
                        item_id=t.item.id,
                        qty=t.total_base,
                        source=LineSource.recipe,
                        request_recipe_id=rr.id,
                        created_by_id=user_id,
                    )
                )
    session.flush()


def manual_qty_base(
    session: Session,
    item_id: uuid.UUID,
    qty: Decimal,
    unit_id: uuid.UUID,
    level: int | None,
) -> Decimal:
    """Validate a hand-added line (active item, level rule, unit) and convert it."""
    item = session.get(InventoryItem, item_id)
    if item is None or not item.is_active:
        raise OrderError("Item not found or inactive")
    if not item_allowed_for_level(session, item.id, level):
        raise OrderError(f"{item.name} isn't allowed for level {level} courses")
    unit = session.get(Unit, unit_id)
    base = session.get(Unit, item.base_unit_id)
    if unit is None or not unit.is_active or base is None:
        raise OrderError("Unit not found or inactive")
    try:
        return ingredient_base_qty(qty, unit, item, base)
    except UnitConversionError as exc:
        raise OrderError(f"{item.name}: {exc}") from exc


def submit(session: Session, request: OrderRequest, user_id: uuid.UUID) -> None:
    ensure_editable(request)
    recalculate(session, request, user_id)  # pick up recipe edits made since
    if not active_request_lines(session, [request.id]):
        raise OrderError("Add a recipe or an item before submitting")
    request.status = RequestStatus.submitted
    request.submitted_at, request.submitted_by_id = _now(), user_id
    request.updated_at, request.updated_by_id = _now(), user_id
    session.add(request)


# --- consolidation ---------------------------------------------------------------------
def week_requests(
    session: Session, program_id: uuid.UUID, semester_id: uuid.UUID, week_no: int
) -> list[tuple[OrderRequest, CourseOffering, Courses]]:
    rows = session.exec(
        select(OrderRequest, CourseOffering, Courses)
        .join(CourseOffering, col(CourseOffering.id) == OrderRequest.offering_id)
        .join(Courses, col(Courses.course_id) == CourseOffering.course_id)
        .where(
            Courses.program_id == program_id,
            CourseOffering.semester_id == semester_id,
            col(CourseOffering.is_active).is_(True),
            OrderRequest.week_no == week_no,
            col(OrderRequest.is_active).is_(True),
        )
    ).all()
    return [(r, o, c) for r, o, c in rows]


def week_event_requests(
    session: Session, program_id: uuid.UUID, semester_id: uuid.UUID, week_no: int
) -> list[tuple[OrderRequest, Event]]:
    """Active requests of the program's events ordered that week (not cancelled)."""
    rows = session.exec(
        select(OrderRequest, Event)
        .join(Event, col(Event.id) == OrderRequest.event_id)
        .where(
            Event.program_id == program_id,
            Event.semester_id == semester_id,
            Event.week_no == week_no,
            col(Event.is_active).is_(True),
            Event.status != EventStatus.cancelled,
            OrderRequest.week_no == week_no,
            col(OrderRequest.is_active).is_(True),
        )
    ).all()
    return [(r, e) for r, e in rows]


def week_all_requests(
    session: Session, program_id: uuid.UUID, semester_id: uuid.UUID, week_no: int
) -> list[tuple[OrderRequest, uuid.UUID]]:
    """Course and event requests of the week, with the location they draw stock at."""
    return [
        (r, o.location_id)
        for r, o, _ in week_requests(session, program_id, semester_id, week_no)
    ] + [
        (r, e.location_id)
        for r, e in week_event_requests(session, program_id, semester_id, week_no)
    ]


def open_order(
    session: Session, program_id: uuid.UUID, semester_id: uuid.UUID, week_no: int
) -> Order | None:
    return session.exec(
        select(Order).where(
            Order.program_id == program_id,
            Order.semester_id == semester_id,
            Order.week_no == week_no,
            Order.status != OrderStatus.cancelled,
        )
    ).first()


def active_order_lines(session: Session, order_id: uuid.UUID) -> list[OrderLine]:
    return list(
        session.exec(
            select(OrderLine).where(
                OrderLine.order_id == order_id, col(OrderLine.is_active).is_(True)
            )
        ).all()
    )


def consolidate(
    session: Session,
    program_id: uuid.UUID,
    semester_id: uuid.UUID,
    week_no: int,
    user_id: uuid.UUID,
    on: date | None = None,
) -> Order:
    """Build (or rebuild, while draft) the week's order for a program.

    Σ submitted request lines by item and location → minus stock on hand →
    packs = ceil(net ÷ pack) of the priority-1 supplier → price in effect `on`.
    Packs a Director adjusted by hand are carried over on a rebuild.
    """
    order = open_order(session, program_id, semester_id, week_no)
    if order is not None and order.status != OrderStatus.draft:
        raise OrderError(
            f"The week's order is {_label(order.status)}; reopen it to change it"
        )
    rows = [
        (r, location_id)
        for r, location_id in week_all_requests(
            session, program_id, semester_id, week_no
        )
        if r.status in IN_ORDER
        and (r.order_id is None or order is None or r.order_id == order.id)
    ]
    if not rows:
        raise OrderError("No submitted requests for this week")
    if order is None:
        order = Order(
            program_id=program_id,
            semester_id=semester_id,
            week_no=week_no,
            created_by_id=user_id,
        )
        session.add(order)
        session.flush()

    now = _now()
    previous = {
        (ln.item_id, ln.location_id): ln for ln in active_order_lines(session, order.id)
    }
    for line in previous.values():
        line.is_active, line.updated_at, line.updated_by_id = False, now, user_id
        session.add(line)

    location_of = {r.id: location_id for r, location_id in rows}
    need: dict[tuple[uuid.UUID, uuid.UUID], Decimal] = defaultdict(Decimal)
    sources: dict[tuple[uuid.UUID, uuid.UUID], list[uuid.UUID]] = defaultdict(list)
    for rl in active_request_lines(session, list(location_of)):
        key = (rl.item_id, location_of[rl.request_id])
        need[key] += Decimal(rl.qty)
        sources[key].append(rl.id)

    item_ids = {k[0] for k in need}
    stock = {
        (s.item_id, s.location_id): Decimal(s.on_hand)
        for s in session.exec(
            select(StockLevel).where(col(StockLevel.item_id).in_(item_ids))
        ).all()
    }
    packs = primary_packs(session, item_ids)
    on = on or date.today()

    for key, requested in need.items():
        item_id, location_id = key
        used = min(max(stock.get(key, Decimal(0)), Decimal(0)), requested)
        net = requested - used
        si, label = packs.get(item_id, (None, None))
        calculated = (
            packs_needed(net, si.pack_qty_base, si.min_order_packs, si.order_increment)
            if si
            else Decimal(0)
        )
        old = previous.get(key)
        carried = old is not None and old.manual_adjustment
        line = OrderLine(
            order_id=order.id,
            item_id=item_id,
            location_id=location_id,
            requested_qty=requested,
            on_hand_used=used,
            net_qty=net,
            supplier_item_id=si.id if si else None,
            pack_qty_base=si.pack_qty_base if si else None,
            pack_label=label,
            calculated_packs=calculated,
            packs=old.packs if carried and old else calculated,
            manual_adjustment=carried,
            note=old.note if carried and old else None,
            unit_price_snapshot=price_on(session, si.id, on) if si else None,
            created_by_id=user_id,
        )
        session.add(line)
        session.flush()
        for request_line_id in sources[key]:
            session.add(
                OrderLineSource(order_line_id=line.id, request_line_id=request_line_id)
            )

    for request, _ in rows:
        request.status, request.order_id = RequestStatus.consolidated, order.id
        request.updated_at, request.updated_by_id = now, user_id
        session.add(request)
    order.consolidated_at, order.consolidated_by_id = now, user_id
    order.updated_at, order.updated_by_id = now, user_id
    session.add(order)
    return order


def release_requests(
    session: Session, order: Order, user_id: uuid.UUID, status: RequestStatus
) -> None:
    for request in session.exec(
        select(OrderRequest).where(
            OrderRequest.order_id == order.id, col(OrderRequest.is_active).is_(True)
        )
    ).all():
        request.status, request.order_id = status, None
        request.updated_at, request.updated_by_id = _now(), user_id
        session.add(request)


def reopen_request(
    session: Session, request: OrderRequest, note: str, user_id: uuid.UUID
) -> None:
    """Return a submitted request, or pull a consolidated one out of its draft order."""
    order = session.get(Order, request.order_id) if request.order_id else None
    if request.status == RequestStatus.consolidated:
        if order is None or order.status != OrderStatus.draft:
            raise OrderError("The order is finalized; reopen the order first")
    elif request.status != RequestStatus.submitted:
        raise OrderError(f"A {_label(request.status)} request can't be returned")
    request.status, request.order_id, request.return_note = (
        RequestStatus.returned,
        None,
        note,
    )
    request.updated_at, request.updated_by_id = _now(), user_id
    session.add(request)
    session.flush()
    if order is not None:
        others = [
            r
            for r, _ in week_all_requests(
                session, order.program_id, order.semester_id, order.week_no
            )
            if r.status in IN_ORDER
        ]
        if others:
            consolidate(
                session, order.program_id, order.semester_id, order.week_no, user_id
            )
        else:  # nothing left in the order
            for line in active_order_lines(session, order.id):
                line.is_active = False
                session.add(line)


# --- order workflow ---------------------------------------------------------------------
TRANSITIONS = {
    "finalize": ({OrderStatus.draft}, OrderStatus.finalized),
    "reopen": ({OrderStatus.finalized}, OrderStatus.draft),
    "approve": ({OrderStatus.finalized}, OrderStatus.purchasing_approved),
    "mark_ordered": ({OrderStatus.purchasing_approved}, OrderStatus.ordered),
}


def transition(session: Session, order: Order, action: str, user_id: uuid.UUID) -> None:
    allowed, target = TRANSITIONS[action]
    if order.status not in allowed:
        raise OrderError(
            f"Can't {action.replace('_', ' ')} a {_label(order.status)} order"
        )
    if action == "finalize" and not active_order_lines(session, order.id):
        raise OrderError("The order has no lines")
    now = _now()
    order.status = target
    if action == "finalize":
        order.finalized_at, order.finalized_by_id = now, user_id
    elif action == "approve":
        order.approved_at, order.approved_by_id = now, user_id
    elif action == "mark_ordered":
        order.ordered_at, order.ordered_by_id = now, user_id
    elif action == "reopen":
        order.finalized_at = order.finalized_by_id = None
    order.updated_at, order.updated_by_id = now, user_id
    session.add(order)


def cancel(session: Session, order: Order, user_id: uuid.UUID) -> None:
    """Cancel the order; its requests go back to submitted for a new consolidation."""
    if order.status in {OrderStatus.received, OrderStatus.cancelled}:
        raise OrderError(f"A {_label(order.status)} order can't be cancelled")
    if any(
        Decimal(ln.received_packs) > 0 for ln in active_order_lines(session, order.id)
    ):
        raise OrderError("Deliveries were already recorded for this order")
    try:
        release_order(session, order, user_id)
    except PurchasingError as exc:
        raise OrderError(str(exc)) from exc
    release_requests(session, order, user_id, RequestStatus.submitted)
    order.status = OrderStatus.cancelled
    order.updated_at, order.updated_by_id = _now(), user_id
    session.add(order)


def adjust_line(
    session: Session,
    order: Order,
    line: OrderLine,
    packs: Decimal,
    note: str,
    user_id: uuid.UUID,
) -> None:
    if order.status != OrderStatus.draft:
        raise OrderError("Only draft orders can be adjusted")
    if line.order_id != order.id or not line.is_active:
        raise OrderError("Line not found in this order")
    session.add(
        OrderLineAdjustment(
            order_line_id=line.id,
            old_packs=line.packs,
            new_packs=packs,
            note=note,
            created_by_id=user_id,
        )
    )
    line.packs = packs
    line.manual_adjustment = packs != line.calculated_packs
    line.note = note
    line.updated_at, line.updated_by_id = _now(), user_id
    session.add(line)


def receive(
    session: Session,
    order: Order,
    deliveries: list[tuple[uuid.UUID, Decimal]],
    complete: bool,
    user_id: uuid.UUID,
    note: str | None = None,
) -> int:
    """Record packs received per line → `receive` stock transactions at the line's
    location (packs × pack contents). Returns the number of lines posted."""
    if order.status != OrderStatus.ordered:
        raise OrderError("Only orders marked as ordered can be received")
    lines = {ln.id: ln for ln in active_order_lines(session, order.id)}
    seen: set[uuid.UUID] = set()
    for line_id, received in deliveries:
        line = lines.get(line_id)
        if line is None or line_id in seen:
            raise OrderError("Line not found in this order")
        seen.add(line_id)
        if not line.pack_qty_base:
            raise OrderError("The line has no supplier pack; adjust stock instead")
        post_transaction(
            session,
            item_id=line.item_id,
            location_id=line.location_id,
            qty=Decimal(received) * Decimal(line.pack_qty_base),
            txn_type=StockTxnType.receive,
            user_id=user_id,
            ref_type="order_line",
            ref_id=line.id,
            note=note,
        )
        line.received_packs = Decimal(line.received_packs) + Decimal(received)
        line.updated_at, line.updated_by_id = _now(), user_id
        session.add(line)
    if complete:
        order.status = OrderStatus.received
        order.received_at, order.received_by_id = _now(), user_id
        order.updated_at, order.updated_by_id = _now(), user_id
        session.add(order)
    return len(seen)
