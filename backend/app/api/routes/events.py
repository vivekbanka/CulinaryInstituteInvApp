"""Ad-hoc events ordered with their program's weekly order (plans/event-orders.md).

- `events:manage` (Director in their programs, Admin any): create, edit, cancel,
  assign staff.
- The event's request is opened with POST /events/{id}/request and then edited with
  the /order-requests/{id} routes (recipes × portions, extra items, submit, return).
- Lists are scoped: Admin all, Directors their programs, Faculty events they staff.
- Cost needs price access (same as the dashboard); Faculty never see prices.
"""

import io
import re
import uuid
from datetime import date, datetime
from typing import Any

from fastapi import APIRouter, HTTPException, Response
from openpyxl import Workbook
from sqlalchemy import or_
from sqlmodel import col, select

from app.api.deps import CurrentUser, SessionDep
from app.api.helpers import commit_or_409, get_or_404
from app.api.listing import paginate
from app.api.permissions import forbidden
from app.api.routes.dashboard import PRICE_VIEWERS
from app.api.routes.order_requests import _detail as request_detail
from app.models import (
    Event,
    EventCost,
    EventCreate,
    EventPublic,
    EventsPublic,
    EventStaff,
    EventStaffIn,
    EventStatus,
    EventType,
    EventUpdate,
    Locations,
    Order,
    OrderRequest,
    OrderRequestDetail,
    Program,
    RequestStatus,
    Semesters,
)
from app.services import events as event_service
from app.services.academic import people, user_has_role
from app.services.events import (
    MANAGE,
    EventError,
    ensure_request_week,
    ensure_week_open,
    event_cost,
    event_request,
    set_dates,
    week_end,
)
from app.services.order_export import BOLD, MONEY_FMT, QTY_FMT, TITLE, _header, _num
from app.services.orders import Scope, event_access

router = APIRouter(prefix="/events", tags=["Event"])
FACULTY_ROLE = "Faculty"
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _bad(exc: Exception) -> HTTPException:
    return HTTPException(status_code=400, detail=str(exc))


def _can_manage(scope: Scope, program_id: uuid.UUID) -> bool:
    return scope.has(MANAGE) and scope.in_program(program_id)


def _sees_prices(scope: Scope, program_id: uuid.UUID) -> bool:
    return any(scope.has(p) for p in PRICE_VIEWERS) and scope.can_view_program(
        program_id
    )


def _publics(
    session: SessionDep, scope: Scope, events: list[Event]
) -> list[EventPublic]:
    if not events:
        return []
    ids = [e.id for e in events]
    programs = {p.id: p.name for p in session.exec(select(Program)).all()}
    locations = {
        loc.location_id: loc.location_name
        for loc in session.exec(select(Locations)).all()
    }
    semesters = {
        s.semester_id: s
        for s in session.exec(
            select(Semesters).where(
                col(Semesters.semester_id).in_({e.semester_id for e in events})
            )
        ).all()
    }
    links = session.exec(
        select(EventStaff).where(
            col(EventStaff.event_id).in_(ids), col(EventStaff.is_active).is_(True)
        )
    ).all()
    refs = people(session, [link.user_id for link in links])
    requests = {
        r.event_id: r
        for r in session.exec(
            select(OrderRequest).where(
                col(OrderRequest.event_id).in_(ids),
                col(OrderRequest.is_active).is_(True),
            )
        ).all()
    }
    orders = {
        o.id: o
        for o in session.exec(
            select(Order).where(
                col(Order.id).in_(
                    {r.order_id for r in requests.values() if r.order_id}
                    or {uuid.uuid4()}
                )
            )
        ).all()
    }
    out = []
    for e in events:
        req = requests.get(e.id)
        order = orders.get(req.order_id) if req and req.order_id else None
        sem = semesters[e.semester_id]
        out.append(
            EventPublic(
                **e.model_dump(
                    exclude={"created_by_id", "updated_by_id", "status", "event_type"}
                ),
                event_type=e.event_type,
                status=e.status,
                semester_name=sem.semester_name,
                week_ends=week_end(sem, e.week_no),
                program_name=programs.get(e.program_id, ""),
                location_name=locations.get(e.location_id, ""),
                staff=[
                    refs[link.user_id]
                    for link in links
                    if link.event_id == e.id and link.user_id in refs
                ],
                request_id=req.id if req else None,
                request_status=req.status if req else None,
                order_id=order.id if order else None,
                order_status=order.status if order else None,
                cost=event_cost(session, e).total
                if _sees_prices(scope, e.program_id)
                else None,
                can_manage=_can_manage(scope, e.program_id)
                and e.status != EventStatus.cancelled,
                can_request=event_access(session, scope, e) == "edit",
            )
        )
    return out


def _visible(session: SessionDep, scope: Scope, id: uuid.UUID) -> Event:
    event = get_or_404(session, Event, id, "Event")
    if event_access(session, scope, event) is None:
        raise forbidden()
    return event


def _managed(session: SessionDep, scope: Scope, id: uuid.UUID) -> Event:
    event = _visible(session, scope, id)
    if not _can_manage(scope, event.program_id):
        raise forbidden()
    if event.status == EventStatus.cancelled:
        raise HTTPException(status_code=400, detail="The event is cancelled")
    return event


def _check_refs(
    session: SessionDep, scope: Scope, program_id: uuid.UUID, location_id: uuid.UUID
) -> None:
    program = session.get(Program, program_id)
    if program is None or not program.is_active:
        raise HTTPException(status_code=400, detail="Program not found or inactive")
    if not _can_manage(scope, program_id):
        raise forbidden()
    loc = session.get(Locations, location_id)
    if loc is None or not loc.location_is_active:
        raise HTTPException(status_code=400, detail="Location not found or inactive")


# --- list / read ---------------------------------------------------------------------
@router.get("/", response_model=EventsPublic)
def read_events(
    session: SessionDep,
    current_user: CurrentUser,
    program_id: uuid.UUID | None = None,
    semester_id: uuid.UUID | None = None,
    week_no: int | None = None,
    status: EventStatus | None = None,
    event_type: EventType | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    upcoming: bool | None = None,
    search: str | None = None,
    skip: int = 0,
    limit: int = 100,
) -> Any:
    """Events the user can see. `upcoming` true: event date today or later
    (soonest first); false: past events (latest first)."""
    scope = Scope.of(session, current_user)
    query = session.query(Event).filter(col(Event.is_active).is_(True))
    if not (
        scope.all_programs
        or scope.has("orders:approve_purchasing")
        or scope.has("stock:receive")
    ):
        staffed = select(EventStaff.event_id).where(
            EventStaff.user_id == current_user.id, col(EventStaff.is_active).is_(True)
        )
        conditions = [col(Event.id).in_(staffed)]
        if scope.directed and (
            scope.has("orders:view_program") or scope.has("orders:request_program")
        ):
            conditions.append(col(Event.program_id).in_(scope.directed))
        query = query.filter(or_(*conditions))
    if program_id:
        query = query.filter(col(Event.program_id) == program_id)
    if semester_id:
        query = query.filter(col(Event.semester_id) == semester_id)
    if week_no:
        query = query.filter(col(Event.week_no) == week_no)
    if status:
        query = query.filter(col(Event.status) == status)
    if event_type:
        query = query.filter(col(Event.event_type) == event_type)
    if date_from:
        query = query.filter(col(Event.event_date) >= date_from)
    if date_to:
        query = query.filter(col(Event.event_date) <= date_to)
    if search:
        query = query.filter(col(Event.name).ilike(f"%{search.strip()}%"))
    today = date.today()
    if upcoming is True:
        query = query.filter(col(Event.event_date) >= today).order_by(
            col(Event.event_date), col(Event.name)
        )
    elif upcoming is False:
        query = query.filter(col(Event.event_date) < today).order_by(
            col(Event.event_date).desc(), col(Event.name)
        )
    else:
        query = query.order_by(col(Event.event_date).desc(), col(Event.name))
    rows, count = paginate(query, skip, limit)
    return EventsPublic(data=_publics(session, scope, rows), count=count)


@router.get("/{id}", response_model=EventPublic)
def read_event(session: SessionDep, current_user: CurrentUser, id: uuid.UUID) -> Any:
    scope = Scope.of(session, current_user)
    return _publics(session, scope, [_visible(session, scope, id)])[0]


# --- create / edit / cancel -------------------------------------------------------------
@router.post("/", response_model=EventPublic)
def create_event(
    session: SessionDep, current_user: CurrentUser, body: EventCreate
) -> Any:
    scope = Scope.of(session, current_user)
    _check_refs(session, scope, body.program_id, body.location_id)
    event = Event.model_validate(
        body,
        update={
            "need_by_date": body.need_by_date or body.event_date,
            "semester_id": uuid.uuid4(),  # set by set_dates
            "week_no": 1,
            "created_by_id": current_user.id,
            "contact": (body.contact or "").strip() or None,
            "note": (body.note or "").strip() or None,
        },
    )
    try:
        set_dates(session, event, body.event_date, body.need_by_date)
        semester = session.get(Semesters, event.semester_id)
        assert semester is not None
        ensure_week_open(session, event.program_id, semester, event.week_no)
    except EventError as exc:
        raise _bad(exc) from exc
    session.add(event)
    commit_or_409(session)
    session.refresh(event)
    return _publics(session, scope, [event])[0]


@router.put("/{id}", response_model=EventPublic)
def update_event(
    session: SessionDep, current_user: CurrentUser, id: uuid.UUID, body: EventUpdate
) -> Any:
    """Program, location and dates can't change once the request is on an order."""
    scope = Scope.of(session, current_user)
    event = _managed(session, scope, id)
    data = body.model_dump(exclude_unset=True)
    for field in ("name", "event_type", "portions"):
        if data.get(field) is None:
            data.pop(field, None)
    program_id = data.get("program_id") or event.program_id
    location_id = data.get("location_id") or event.location_id
    event_date = data.get("event_date") or event.event_date
    need_by = data.get("need_by_date")
    if need_by is None:  # keep it, but follow the event date when it was the default
        need_by = (
            event_date
            if event.need_by_date == event.event_date or event.need_by_date > event_date
            else event.need_by_date
        )
    old = (event.program_id, event.location_id, event.semester_id, event.week_no)
    request = event_request(session, event.id)
    try:
        set_dates(session, event, event_date, need_by)
    except EventError as exc:
        session.rollback()
        raise _bad(exc) from exc
    new = (program_id, location_id, event.semester_id, event.week_no)
    if new != old:
        if request is not None and request.status == RequestStatus.consolidated:
            session.rollback()
            raise HTTPException(
                status_code=400,
                detail="The request is on the week's order: program, location and order "
                "week can't change. Ask the Director to return the request first.",
            )
        if request is not None and request.consumed_at is not None:
            session.rollback()
            raise HTTPException(status_code=400, detail="The event is done")
        if (program_id, location_id) != old[:2]:
            _check_refs(session, scope, program_id, location_id)
        semester = session.get(Semesters, event.semester_id)
        assert semester is not None
        try:
            ensure_week_open(session, program_id, semester, event.week_no)
        except EventError as exc:
            session.rollback()
            raise _bad(exc) from exc
        if request is not None:
            request.week_no = event.week_no
            request.updated_at, request.updated_by_id = datetime.now(), current_user.id
            session.add(request)
    for field in ("name", "event_type", "portions", "budget", "contact", "note"):
        if field in data:
            value = data[field]
            if isinstance(value, str) and field in ("contact", "note"):
                value = value.strip() or None
            setattr(event, field, value)
    event.program_id, event.location_id = program_id, location_id
    event.updated_at, event.updated_by_id = datetime.now(), current_user.id
    session.add(event)
    commit_or_409(session)
    session.refresh(event)
    return _publics(session, scope, [event])[0]


@router.post("/{id}/cancel", response_model=EventPublic)
def cancel_event(session: SessionDep, current_user: CurrentUser, id: uuid.UUID) -> Any:
    """Cancel the event. A request on a draft order is taken out and the order
    rebuilt; past draft, a Director must return the order to draft first."""
    scope = Scope.of(session, current_user)
    event = _managed(session, scope, id)
    try:
        event_service.cancel_event(session, event, current_user.id)
    except EventError as exc:
        session.rollback()
        raise _bad(exc) from exc
    commit_or_409(session)
    session.refresh(event)
    return _publics(session, scope, [event])[0]


@router.put("/{id}/staff", response_model=EventPublic)
def set_event_staff(
    session: SessionDep, current_user: CurrentUser, id: uuid.UUID, body: EventStaffIn
) -> Any:
    """Replace the Faculty assigned to the event (they can edit its request)."""
    scope = Scope.of(session, current_user)
    event = _managed(session, scope, id)
    wanted = set(body.user_ids)
    for uid in wanted:
        if not user_has_role(session, uid, FACULTY_ROLE):
            raise HTTPException(
                status_code=400,
                detail="Only users with the Faculty role can be assigned",
            )
    now = datetime.now()
    existing = {
        link.user_id: link
        for link in session.exec(
            select(EventStaff).where(EventStaff.event_id == event.id)
        ).all()
    }
    for uid, link in existing.items():
        active = uid in wanted
        if link.is_active != active:
            link.is_active = active
            link.updated_at, link.updated_by_id = now, current_user.id
            session.add(link)
    for uid in wanted - existing.keys():
        session.add(
            EventStaff(event_id=event.id, user_id=uid, created_by_id=current_user.id)
        )
    commit_or_409(session)
    return _publics(session, scope, [event])[0]


# --- request ---------------------------------------------------------------------------
@router.post("/{id}/request", response_model=OrderRequestDetail)
def open_event_request(
    session: SessionDep, current_user: CurrentUser, id: uuid.UUID
) -> Any:
    """Return the event's request, creating a draft if there is none."""
    scope = Scope.of(session, current_user)
    event = _visible(session, scope, id)
    existing = event_request(session, event.id)
    if existing is not None:
        return request_detail(session, scope, existing)
    if event_access(session, scope, event) != "edit":
        raise forbidden()
    try:
        ensure_request_week(session, event)
    except EventError as exc:
        raise _bad(exc) from exc
    request = OrderRequest(
        event_id=event.id, week_no=event.week_no, created_by_id=current_user.id
    )
    session.add(request)
    commit_or_409(session)
    session.refresh(request)
    return request_detail(session, scope, request)


# --- cost ---------------------------------------------------------------------------------
def _cost(
    session: SessionDep, current_user: CurrentUser, id: uuid.UUID
) -> tuple[Event, EventCost]:
    scope = Scope.of(session, current_user)
    event = _visible(session, scope, id)
    if not _sees_prices(scope, event.program_id):
        raise forbidden()
    return event, event_cost(session, event)


@router.get("/{id}/cost", response_model=EventCost)
def read_event_cost(
    session: SessionDep, current_user: CurrentUser, id: uuid.UUID
) -> Any:
    return _cost(session, current_user, id)[1]


@router.get(
    "/{id}/cost/export",
    response_class=Response,
    responses={200: {"content": {XLSX: {}}}},
)
def export_event_cost(
    session: SessionDep, current_user: CurrentUser, id: uuid.UUID
) -> Response:
    """The event's cost sheet as .xlsx."""
    event, cost = _cost(session, current_user, id)
    wb = Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = "Event cost"
    ws["A1"] = f"{event.name}: {event.event_date.isoformat()}"
    ws["A1"].font = TITLE
    ws["A2"] = (
        f"{cost.kind.capitalize()} cost, {event.portions} portions. "
        "Quantities in base units (g, ml, piece)."
    )
    _header(ws, 4, ["Code", "Item", "Unit", "Qty", "Cost"])
    row = 5
    for line in cost.lines:
        ws.append(
            [
                line.item_code,
                line.item_name,
                line.base_unit_code,
                _num(line.qty),
                _num(line.cost),
            ]
        )
        ws.cell(row=row, column=4).number_format = QTY_FMT
        ws.cell(row=row, column=5).number_format = MONEY_FMT
        row += 1
    for label, value in (
        ("Total", cost.total),
        ("Per portion", cost.per_portion),
        ("Budget", cost.budget),
    ):
        ws.cell(row=row, column=4, value=label).font = BOLD
        ws.cell(row=row, column=5, value=_num(value)).number_format = MONEY_FMT
        row += 1
    for letter, width in (("A", 12), ("B", 36), ("C", 8), ("D", 14), ("E", 14)):
        ws.column_dimensions[letter].width = width
    buf = io.BytesIO()
    wb.save(buf)
    name = re.sub(
        r"[^A-Za-z0-9._-]+", "-", f"{event.name}-{event.event_date}-cost"
    ).strip("-")
    return Response(
        content=buf.getvalue(),
        media_type=XLSX,
        headers={"Content-Disposition": f'attachment; filename="{name}.xlsx"'},
    )
