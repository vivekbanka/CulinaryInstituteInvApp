"""Weekly orders (Phase 4b/4c): Director board, consolidation, adjustment,
finalizing, download, purchasing approval and receiving."""

import re
import uuid
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, HTTPException, Response
from sqlmodel import col, select

from app.api.deps import CurrentUser, SessionDep
from app.api.helpers import commit_or_409, get_or_404
from app.api.listing import paginate
from app.api.permissions import forbidden
from app.api.routes.order_requests import publics as request_publics
from app.models import (
    BoardRow,
    ConsolidateIn,
    CourseOffering,
    Courses,
    Event,
    EventBoardRow,
    EventStatus,
    FromPlansResult,
    InventoryItem,
    ItemSubCategory,
    LineAdjustIn,
    Locations,
    Message,
    OfferingFaculty,
    Order,
    OrderBoard,
    OrderDetail,
    OrderLine,
    OrderLineAdjustment,
    OrderLinePublic,
    OrderLineSource,
    OrderNoteIn,
    OrderPublic,
    OrderRequest,
    OrderRequestLine,
    OrdersPublic,
    OrderStatus,
    Program,
    ReceiveIn,
    Semesters,
    SupplierItem,
    Suppliers,
    Unit,
)
from app.services.academic import people
from app.services.course_plans import requests_from_plans
from app.services.order_export import build_order_workbook
from app.services.orders import (
    OrderError,
    Scope,
    active_order_lines,
    adjust_line,
    cancel,
    consolidate,
    open_order,
    receive,
    transition,
    week_event_requests,
    week_requests,
)
from app.services.stock import StockError

router = APIRouter(prefix="/orders", tags=["Order"])


def _bad(exc: Exception) -> HTTPException:
    return HTTPException(status_code=400, detail=str(exc))


def _order_publics(session: SessionDep, orders: list[Order]) -> list[OrderPublic]:
    if not orders:
        return []
    programs = {p.id: p.name for p in session.exec(select(Program)).all()}
    semesters = {
        s.semester_id: s.semester_name
        for s in session.exec(
            select(Semesters).where(
                col(Semesters.semester_id).in_({o.semester_id for o in orders})
            )
        ).all()
    }
    refs = people(
        session, [o.consolidated_by_id for o in orders if o.consolidated_by_id]
    )
    out = []
    for o in orders:
        lines = active_order_lines(session, o.id)
        requests = session.exec(
            select(OrderRequest.id).where(
                OrderRequest.order_id == o.id, col(OrderRequest.is_active).is_(True)
            )
        ).all()
        cost = sum(
            (
                Decimal(ln.unit_price_snapshot) * Decimal(ln.packs)
                for ln in lines
                if ln.unit_price_snapshot is not None
            ),
            start=Decimal(0),
        )
        out.append(
            OrderPublic(
                id=o.id,
                program_id=o.program_id,
                program_name=programs.get(o.program_id, ""),
                semester_id=o.semester_id,
                semester_name=semesters.get(o.semester_id, ""),
                week_no=o.week_no,
                status=o.status,
                note=o.note,
                created_at=o.created_at,
                consolidated_at=o.consolidated_at,
                consolidated_by=refs.get(o.consolidated_by_id)
                if o.consolidated_by_id
                else None,
                finalized_at=o.finalized_at,
                approved_at=o.approved_at,
                ordered_at=o.ordered_at,
                received_at=o.received_at,
                line_count=len(lines),
                request_count=len(requests),
                total_cost=cost,
            )
        )
    return out


def _detail(session: SessionDep, scope: Scope, order: Order) -> OrderDetail:
    base = _order_publics(session, [order])[0]
    lines = active_order_lines(session, order.id)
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
    sis = {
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
    event_names: dict[uuid.UUID, set[str]] = {}
    for line_id, name in session.exec(
        select(OrderLineSource.order_line_id, Event.name)
        .join(
            OrderRequestLine,
            col(OrderRequestLine.id) == OrderLineSource.request_line_id,
        )
        .join(OrderRequest, col(OrderRequest.id) == OrderRequestLine.request_id)
        .join(Event, col(Event.id) == OrderRequest.event_id)
        .where(
            col(OrderLineSource.order_line_id).in_(
                [ln.id for ln in lines] or [uuid.uuid4()]
            )
        )
    ).all():
        event_names.setdefault(line_id, set()).add(name)
    out = []
    for ln in lines:
        item = items[ln.item_id]
        si = sis.get(ln.supplier_item_id) if ln.supplier_item_id else None
        price = ln.unit_price_snapshot
        out.append(
            OrderLinePublic(
                id=ln.id,
                item_id=ln.item_id,
                item_code=item.code,
                item_name=item.name,
                section=sections.get(item.item_subcategory_id)
                if item.item_subcategory_id
                else None,
                base_unit_code=units.get(item.base_unit_id, ""),
                location_id=ln.location_id,
                location_name=locations.get(ln.location_id, ""),
                requested_qty=ln.requested_qty,
                on_hand_used=ln.on_hand_used,
                net_qty=ln.net_qty,
                supplier_item_id=ln.supplier_item_id,
                supplier_name=suppliers.get(si.supplier_id) if si else None,
                supplier_sku=si.supplier_sku if si else None,
                pack_label=ln.pack_label,
                pack_qty_base=ln.pack_qty_base,
                calculated_packs=ln.calculated_packs,
                packs=ln.packs,
                manual_adjustment=ln.manual_adjustment,
                note=ln.note,
                received_packs=ln.received_packs,
                unit_price=price,
                line_cost=Decimal(price) * Decimal(ln.packs)
                if price is not None
                else None,
                events=sorted(event_names.get(ln.id, set())),
            )
        )
    out.sort(
        key=lambda x: ((x.section or "~").lower(), x.item_name.lower(), x.location_name)
    )
    reqs = session.exec(
        select(OrderRequest).where(
            OrderRequest.order_id == order.id, col(OrderRequest.is_active).is_(True)
        )
    ).all()
    return OrderDetail(
        **base.model_dump(),
        lines=out,
        requests=request_publics(session, scope, list(reqs)),
    )


def _load(session: SessionDep, scope: Scope, id: uuid.UUID) -> Order:
    order = get_or_404(session, Order, id, "Order")
    if not scope.can_view_program(order.program_id):
        raise forbidden()
    return order


# --- board and consolidation ------------------------------------------------------------
@router.get("/board", response_model=OrderBoard)
def read_order_board(
    session: SessionDep,
    current_user: CurrentUser,
    program_id: uuid.UUID,
    semester_id: uuid.UUID,
    week_no: int,
) -> Any:
    """Every offering in the program that runs that week, with its request (if any)."""
    scope = Scope.of(session, current_user)
    if not scope.can_view_program(program_id):
        raise forbidden()
    offerings = session.exec(
        select(CourseOffering, Courses)
        .join(Courses, col(Courses.course_id) == CourseOffering.course_id)
        .where(
            Courses.program_id == program_id,
            CourseOffering.semester_id == semester_id,
            col(CourseOffering.is_active).is_(True),
            CourseOffering.start_week <= week_no,
            CourseOffering.end_week >= week_no,
        )
        .order_by(col(Courses.level), col(Courses.course_name))
    ).all()
    requests = {
        r.offering_id: r
        for r, _, _ in week_requests(session, program_id, semester_id, week_no)
    }
    pubs = {
        p.offering_id: p
        for p in request_publics(session, scope, list(requests.values()))
    }
    links = session.exec(
        select(OfferingFaculty).where(
            col(OfferingFaculty.offering_id).in_(
                {o.id for o, _ in offerings} or {uuid.uuid4()}
            ),
            col(OfferingFaculty.is_active).is_(True),
        )
    ).all()
    refs = people(session, [link.user_id for link in links])
    locations = {
        loc.location_id: loc.location_name
        for loc in session.exec(select(Locations)).all()
    }
    rows = [
        BoardRow(
            offering_id=o.id,
            course_name=c.course_name,
            course_level=c.level,
            location_name=locations.get(o.location_id, ""),
            student_count=o.student_count,
            faculty=[
                refs[link.user_id]
                for link in links
                if link.offering_id == o.id and link.user_id in refs
            ],
            request=pubs.get(o.id),
        )
        for o, c in offerings
    ]
    events = session.exec(
        select(Event)
        .where(
            Event.program_id == program_id,
            Event.semester_id == semester_id,
            Event.week_no == week_no,
            col(Event.is_active).is_(True),
            Event.status != EventStatus.cancelled,
        )
        .order_by(col(Event.event_date), col(Event.name))
    ).all()
    event_reqs = {
        r.event_id: r
        for r, _ in week_event_requests(session, program_id, semester_id, week_no)
    }
    event_pubs = {
        p.event_id: p
        for p in request_publics(session, scope, list(event_reqs.values()))
    }
    order = open_order(session, program_id, semester_id, week_no)
    return OrderBoard(
        program_id=program_id,
        semester_id=semester_id,
        week_no=week_no,
        rows=rows,
        events=[
            EventBoardRow(
                event_id=e.id,
                name=e.name,
                event_type=str(getattr(e.event_type, "value", e.event_type)),
                event_date=e.event_date,
                location_name=locations.get(e.location_id, ""),
                portions=e.portions,
                status=str(getattr(e.status, "value", e.status)),
                request=event_pubs.get(e.id),
            )
            for e in events
        ],
        order=_order_publics(session, [order])[0] if order else None,
    )


@router.post("/consolidate", response_model=OrderDetail)
def consolidate_order(
    session: SessionDep, current_user: CurrentUser, body: ConsolidateIn
) -> Any:
    scope = Scope.of(session, current_user)
    if not scope.can_consolidate(body.program_id):
        raise forbidden()
    try:
        order = consolidate(
            session, body.program_id, body.semester_id, body.week_no, current_user.id
        )
    except OrderError as exc:
        session.rollback()
        raise _bad(exc) from exc
    commit_or_409(session)
    session.refresh(order)
    return _detail(session, scope, order)


@router.post("/from-plans", response_model=FromPlansResult)
def create_requests_from_plans(
    session: SessionDep, current_user: CurrentUser, body: ConsolidateIn
) -> Any:
    """Create and submit the week's requests from the course plans, for every course
    of the program that has none yet. Consolidate afterwards to build the order."""
    scope = Scope.of(session, current_user)
    if not scope.can_consolidate(body.program_id):
        raise forbidden()
    result = requests_from_plans(
        session, body.program_id, body.semester_id, body.week_no, current_user.id
    )
    commit_or_409(session)
    return result


# --- orders ---------------------------------------------------------------------------
@router.get("/", response_model=OrdersPublic)
def read_orders(
    session: SessionDep,
    current_user: CurrentUser,
    program_id: uuid.UUID | None = None,
    semester_id: uuid.UUID | None = None,
    status: OrderStatus | None = None,
    include_cancelled: bool = False,
    skip: int = 0,
    limit: int = 100,
) -> Any:
    scope = Scope.of(session, current_user)
    query = session.query(Order)
    if not (
        scope.all_programs
        or scope.has("orders:approve_purchasing")
        or scope.has("stock:receive")
    ):
        if not (
            scope.has("orders:view_program") or scope.has("orders:request_program")
        ):
            raise forbidden()
        query = query.filter(
            col(Order.program_id).in_(scope.directed or {uuid.uuid4()})
        )
    if program_id:
        query = query.filter(col(Order.program_id) == program_id)
    if semester_id:
        query = query.filter(col(Order.semester_id) == semester_id)
    if status:
        query = query.filter(col(Order.status) == status)
    elif not include_cancelled:
        query = query.filter(col(Order.status) != OrderStatus.cancelled)
    query = query.order_by(col(Order.created_at).desc())
    rows, count = paginate(query, skip, limit)
    return OrdersPublic(data=_order_publics(session, rows), count=count)


@router.get("/{id}", response_model=OrderDetail)
def read_order(session: SessionDep, current_user: CurrentUser, id: uuid.UUID) -> Any:
    scope = Scope.of(session, current_user)
    return _detail(session, scope, _load(session, scope, id))


@router.put("/{id}/note", response_model=OrderDetail)
def update_order_note(
    session: SessionDep, current_user: CurrentUser, id: uuid.UUID, body: OrderNoteIn
) -> Any:
    scope = Scope.of(session, current_user)
    order = _load(session, scope, id)
    if not (
        scope.can_consolidate(order.program_id)
        or scope.has("orders:approve_purchasing")
    ):
        raise forbidden()
    order.note = (body.note or "").strip() or None
    session.add(order)
    commit_or_409(session)
    return _detail(session, scope, order)


def _act(
    session: SessionDep, current_user: CurrentUser, id: uuid.UUID, action: str
) -> OrderDetail:
    scope = Scope.of(session, current_user)
    order = _load(session, scope, id)
    if action in ("finalize", "reopen"):
        allowed = scope.can_consolidate(order.program_id)
    else:  # approve, mark_ordered
        allowed = scope.has("orders:approve_purchasing")
    if not allowed:
        raise forbidden()
    try:
        transition(session, order, action, current_user.id)
    except OrderError as exc:
        raise _bad(exc) from exc
    commit_or_409(session)
    return _detail(session, scope, order)


@router.post("/{id}/finalize", response_model=OrderDetail)
def finalize_order(
    session: SessionDep, current_user: CurrentUser, id: uuid.UUID
) -> Any:
    return _act(session, current_user, id, "finalize")


@router.post("/{id}/reopen", response_model=OrderDetail)
def reopen_order(session: SessionDep, current_user: CurrentUser, id: uuid.UUID) -> Any:
    return _act(session, current_user, id, "reopen")


@router.post("/{id}/approve", response_model=OrderDetail)
def approve_order(session: SessionDep, current_user: CurrentUser, id: uuid.UUID) -> Any:
    return _act(session, current_user, id, "approve")


@router.post("/{id}/mark-ordered", response_model=OrderDetail)
def mark_order_ordered(
    session: SessionDep, current_user: CurrentUser, id: uuid.UUID
) -> Any:
    return _act(session, current_user, id, "mark_ordered")


@router.post("/{id}/cancel", response_model=OrderDetail)
def cancel_order(session: SessionDep, current_user: CurrentUser, id: uuid.UUID) -> Any:
    """Directors cancel drafts and finalized orders; after purchasing approval only Admin."""
    scope = Scope.of(session, current_user)
    order = _load(session, scope, id)
    early = order.status in (OrderStatus.draft, OrderStatus.finalized)
    if not (
        scope.has("orders:approve_purchasing")
        or (early and scope.can_consolidate(order.program_id))
    ):
        raise forbidden()
    try:
        cancel(session, order, current_user.id)
    except OrderError as exc:
        raise _bad(exc) from exc
    commit_or_409(session)
    return _detail(session, scope, order)


@router.put("/{id}/lines/{line_id}", response_model=OrderDetail)
def adjust_order_line(
    session: SessionDep,
    current_user: CurrentUser,
    id: uuid.UUID,
    line_id: uuid.UUID,
    body: LineAdjustIn,
) -> Any:
    scope = Scope.of(session, current_user)
    order = _load(session, scope, id)
    if not scope.can_consolidate(order.program_id):
        raise forbidden()
    line = get_or_404(session, OrderLine, line_id, "Order line")
    try:
        adjust_line(
            session, order, line, body.packs, body.note.strip(), current_user.id
        )
    except OrderError as exc:
        raise _bad(exc) from exc
    commit_or_409(session)
    return _detail(session, scope, order)


@router.post("/{id}/receive", response_model=OrderDetail)
def receive_order(
    session: SessionDep, current_user: CurrentUser, id: uuid.UUID, body: ReceiveIn
) -> Any:
    """Record a delivery: packs received per line become `receive` stock transactions."""
    scope = Scope.of(session, current_user)
    if not scope.has("stock:receive"):
        raise forbidden()
    order = _load(session, scope, id)
    try:
        receive(
            session,
            order,
            [(x.line_id, x.packs) for x in body.lines],
            body.complete,
            current_user.id,
            body.note,
        )
    except (OrderError, StockError) as exc:
        session.rollback()
        raise _bad(exc) from exc
    commit_or_409(session)
    return _detail(session, scope, order)


@router.get(
    "/{id}/export",
    response_class=Response,
    responses={
        200: {
            "content": {
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": {}
            }
        }
    },
)
def export_order(
    session: SessionDep, current_user: CurrentUser, id: uuid.UUID
) -> Response:
    """Download the order form (.xlsx): order sheet plus one sheet per supplier."""
    scope = Scope.of(session, current_user)
    order = _load(session, scope, id)
    if not scope.has("orders:export"):
        raise forbidden()
    data = build_order_workbook(session, order)
    program = session.get(Program, order.program_id)
    semester = session.get(Semesters, order.semester_id)
    name = re.sub(
        r"[^A-Za-z0-9._-]+",
        "-",
        f"{program.code if program else 'order'}-{semester.semester_name if semester else ''}-week{order.week_no}",
    ).strip("-")
    return Response(
        content=data,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{name}.xlsx"'},
    )


@router.get("/{id}/lines/{line_id}/history", response_model=list[Message])
def read_line_history(
    session: SessionDep, current_user: CurrentUser, id: uuid.UUID, line_id: uuid.UUID
) -> Any:
    """Adjustments made to a line, oldest first (as readable messages)."""
    scope = Scope.of(session, current_user)
    order = _load(session, scope, id)
    line = get_or_404(session, OrderLine, line_id, "Order line")
    if line.order_id != order.id:
        raise HTTPException(status_code=404, detail="Order line not found")
    rows = session.exec(
        select(OrderLineAdjustment)
        .where(OrderLineAdjustment.order_line_id == line.id)
        .order_by(col(OrderLineAdjustment.created_at))
    ).all()
    refs = people(session, [r.created_by_id for r in rows if r.created_by_id])
    out = []
    for r in rows:
        who = refs.get(r.created_by_id) if r.created_by_id else None
        name = (who.full_name or who.email) if who else "unknown"
        out.append(
            Message(
                message=f"{r.created_at:%Y-%m-%d %H:%M} {name}: {Decimal(r.old_packs).normalize():f} → {Decimal(r.new_packs).normalize():f} packs ({r.note or ''})"
            )
        )
    return out
