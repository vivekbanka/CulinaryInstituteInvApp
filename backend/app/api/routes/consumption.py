"""Consumption (Phase 5): take each finished week's class use out of stock.
`stock:count` holders; Directors see their programs, `academic:all` sees every one."""

import uuid
from datetime import date
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import col, select

from app.api.deps import CurrentUser, SessionDep
from app.api.helpers import commit_or_409, get_or_404
from app.api.permissions import forbidden, has_permission
from app.models import (
    ConsumptionList,
    ConsumptionResult,
    ConsumptionRow,
    Locations,
    Order,
    OrderRequest,
    OrderStatus,
    Program,
)
from app.services.consumption import (
    ConsumptionError,
    Totals,
    candidates_query,
    consume_due,
    consume_request,
    consumed_by_item,
    required_by_item,
    use_ends,
)
from app.services.orders import Scope
from app.services.stock import StockError

router = APIRouter(
    prefix="/consumption",
    tags=["Consumption"],
    dependencies=[Depends(has_permission("stock:count"))],
)
STATES = ("upcoming", "waiting_delivery", "due", "consumed")


def _programs(scope: Scope) -> set[uuid.UUID] | None:
    return None if scope.all_programs else scope.directed


def _result(t: Totals) -> ConsumptionResult:
    return ConsumptionResult(
        requests_consumed=t.requests,
        transactions=t.transactions,
        shortfall_lines=t.shortfall_lines,
    )


@router.get("/", response_model=ConsumptionList)
def read_consumption(
    session: SessionDep,
    current_user: CurrentUser,
    semester_id: uuid.UUID | None = None,
    state: str | None = None,
    skip: int = 0,
    limit: int = 200,
) -> Any:
    """Requests on placed orders and where they stand: upcoming (week not over),
    waiting_delivery (order not received), due, or consumed (with shortfalls)."""
    if state is not None and state not in STATES:
        raise HTTPException(status_code=400, detail=f"state must be one of {STATES}")
    scope = Scope.of(session, current_user)
    q = candidates_query(_programs(scope))
    if semester_id:
        q = q.where(col(Order.semester_id) == semester_id)
    rows = session.exec(q).all()
    today = date.today()
    programs = {p.id: p.name for p in session.exec(select(Program)).all()}
    locations = {
        loc.location_id: loc.location_name
        for loc in session.exec(select(Locations)).all()
    }
    out: list[ConsumptionRow] = []
    for request, offering, course, event, semester, order in rows:
        ends = use_ends(semester.start_date, request.week_no, event)
        if request.consumed_at is not None:
            st = "consumed"
        elif ends >= today:
            st = "upcoming"
        elif order.status != OrderStatus.received:
            st = "waiting_delivery"
        else:
            st = "due"
        if state and st != state:
            continue
        out.append(
            ConsumptionRow(
                request_id=request.id,
                event_id=event.id if event else None,
                program_name=programs.get(order.program_id, ""),
                course_name=event.name if event else course.course_name,
                course_level=None if event else course.level,
                location_name=locations.get(
                    event.location_id if event else offering.location_id, ""
                ),
                semester_name=semester.semester_name,
                week_no=request.week_no,
                week_ends=ends,
                order_status=order.status,
                state=st,
                consumed_at=request.consumed_at,
            )
        )
    order_of = {
        s: i for i, s in enumerate(("due", "waiting_delivery", "upcoming", "consumed"))
    }
    out.sort(key=lambda r: (order_of[r.state], r.week_ends, r.course_name.lower()))
    page = out[max(skip, 0) : max(skip, 0) + min(max(limit, 0), 500)]
    consumed_ids = [r.request_id for r in page if r.state == "consumed"]
    taken = consumed_by_item(session, consumed_ids)
    for r in page:
        need = required_by_item(session, r.request_id)
        r.required_lines = len(need)
        if r.state == "consumed":
            got = taken.get(r.request_id, {})
            r.shortfall_lines = sum(
                1 for item, qty in need.items() if got.get(item, Decimal(0)) < qty
            )
    return ConsumptionList(data=page, count=len(out))


@router.post("/run", response_model=ConsumptionResult)
def run_consumption(session: SessionDep, current_user: CurrentUser) -> Any:
    """Consume every due request now (the same as the scheduled job)."""
    scope = Scope.of(session, current_user)
    try:
        totals = consume_due(session, date.today(), current_user.id, _programs(scope))
    except (ConsumptionError, StockError) as exc:
        session.rollback()
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    commit_or_409(session)
    return _result(totals)


@router.post("/requests/{request_id}", response_model=ConsumptionResult)
def consume_one(
    session: SessionDep, current_user: CurrentUser, request_id: uuid.UUID
) -> Any:
    """Consume one request now, e.g. a class that ran before the week ended."""
    scope = Scope.of(session, current_user)
    request = get_or_404(session, OrderRequest, request_id, "Request")
    order = session.get(Order, request.order_id) if request.order_id else None
    if order is None:
        raise HTTPException(status_code=400, detail="The request isn't on an order")
    if not scope.in_program(order.program_id):
        raise forbidden()
    try:
        totals = consume_request(session, request, current_user.id)
    except (ConsumptionError, StockError) as exc:
        session.rollback()
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    commit_or_409(session)
    return _result(totals)
