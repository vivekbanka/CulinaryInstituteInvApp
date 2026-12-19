"""Faculty order requests (Phase 4a): one per offering and week, or one per event
(opened from POST /events/{id}/request; event requests have no level rules).

Faculty pick recipes and student counts; the server calculates the lines. Extra
items are added by hand (checked against the course level rules). Prices are
never returned here.
"""

import uuid
from collections import defaultdict
from datetime import datetime
from typing import Any

from fastapi import APIRouter, HTTPException
from sqlalchemy import func
from sqlmodel import col, select

from app.api.deps import CurrentUser, SessionDep
from app.api.helpers import commit_or_409, get_or_404
from app.api.listing import paginate
from app.api.permissions import forbidden
from app.api.routes.offerings import semester_weeks
from app.models import (
    CourseOffering,
    Courses,
    Event,
    InventoryItem,
    LineSource,
    Locations,
    ManualLineIn,
    Message,
    OrderRequest,
    OrderRequestDetail,
    OrderRequestLine,
    OrderRequestOpen,
    OrderRequestPublic,
    OrderRequestRecipe,
    OrderRequestsPublic,
    Program,
    Recipe,
    RequestItemTotal,
    RequestLinePublic,
    RequestRecipeIn,
    RequestRecipePublic,
    RequestRecipeUpdate,
    RequestStatus,
    ReturnNote,
    Semesters,
    Unit,
)
from app.services.academic import people, scope_offerings
from app.services.course_plans import apply_plan, course_week, planned_recipe_ids
from app.services.events import (
    EventError,
    ensure_request_week,
    refresh_status,
)
from app.services.orders import (
    EDITABLE,
    OrderError,
    RequestCtx,
    Scope,
    active_request_lines,
    active_request_recipes,
    ctx_access,
    ensure_editable,
    manual_qty_base,
    recalculate,
    reopen_request,
    request_access,
    request_ctx,
    submit,
)

router = APIRouter(prefix="/order-requests", tags=["OrderRequest"])


def _bad(exc: Exception) -> HTTPException:
    return HTTPException(status_code=400, detail=str(exc))


def publics(
    session: SessionDep, scope: Scope, requests: list[OrderRequest]
) -> list[OrderRequestPublic]:
    if not requests:
        return []
    offerings = {
        o.id: o
        for o in session.exec(
            select(CourseOffering).where(
                col(CourseOffering.id).in_(
                    {r.offering_id for r in requests if r.offering_id} or {uuid.uuid4()}
                )
            )
        ).all()
    }
    events = {
        e.id: e
        for e in session.exec(
            select(Event).where(
                col(Event.id).in_(
                    {r.event_id for r in requests if r.event_id} or {uuid.uuid4()}
                )
            )
        ).all()
    }
    courses = {
        c.course_id: c
        for c in session.exec(
            select(Courses).where(
                col(Courses.course_id).in_({o.course_id for o in offerings.values()})
            )
        ).all()
    }
    semesters = {
        s.semester_id: s.semester_name
        for s in session.exec(
            select(Semesters).where(
                col(Semesters.semester_id).in_(
                    {o.semester_id for o in offerings.values()}
                    | {e.semester_id for e in events.values()}
                )
            )
        ).all()
    }
    locations = {
        loc.location_id: loc.location_name
        for loc in session.exec(select(Locations)).all()
    }
    programs = {p.id: p.name for p in session.exec(select(Program)).all()}
    counts = dict(
        session.exec(
            select(OrderRequestLine.request_id, func.count())
            .where(
                col(OrderRequestLine.request_id).in_([r.id for r in requests]),
                col(OrderRequestLine.is_active).is_(True),
            )
            .group_by(col(OrderRequestLine.request_id))
        ).all()
    )
    refs = people(
        session,
        [r.created_by_id for r in requests if r.created_by_id]
        + [r.submitted_by_id for r in requests if r.submitted_by_id],
    )
    out = []
    for r in requests:
        if r.event_id is not None:
            e = events[r.event_id]
            ctx = RequestCtx(r, None, None, e)
        else:
            o = offerings[r.offering_id]  # type: ignore[index]
            ctx = RequestCtx(r, o, courses[o.course_id], None)
        access = ctx_access(session, scope, ctx)
        out.append(
            OrderRequestPublic(
                id=r.id,
                offering_id=r.offering_id,
                event_id=r.event_id,
                week_no=r.week_no,
                status=r.status,
                is_active=r.is_active,
                course_name=ctx.name,
                course_level=ctx.level,
                program_id=ctx.program_id,
                program_name=programs.get(ctx.program_id) if ctx.program_id else None,
                semester_id=ctx.semester_id,
                semester_name=semesters.get(ctx.semester_id, ""),
                location_id=ctx.location_id,
                location_name=locations.get(ctx.location_id, ""),
                offering_students=ctx.default_count,
                created_at=r.created_at,
                created_by=refs.get(r.created_by_id) if r.created_by_id else None,
                submitted_at=r.submitted_at,
                submitted_by=refs.get(r.submitted_by_id) if r.submitted_by_id else None,
                return_note=r.return_note,
                order_id=r.order_id,
                line_count=counts.get(r.id, 0),
                can_edit=access == "edit" and r.is_active and r.status in EDITABLE,
            )
        )
    return out


def _detail(
    session: SessionDep, scope: Scope, request: OrderRequest
) -> OrderRequestDetail:
    base = publics(session, scope, [request])[0]
    offering = (
        session.get(CourseOffering, request.offering_id)
        if request.offering_id
        else None
    )
    week = course_week(offering, request.week_no) if offering else 1
    rrs = active_request_recipes(session, request.id)
    recipes = (
        {
            r.id: r
            for r in session.exec(
                select(Recipe).where(col(Recipe.id).in_({x.recipe_id for x in rrs}))
            ).all()
        }
        if rrs
        else {}
    )
    lines = active_request_lines(session, [request.id])
    item_ids = {line.item_id for line in lines}
    items = (
        {
            i.id: i
            for i in session.exec(
                select(InventoryItem).where(col(InventoryItem.id).in_(item_ids))
            ).all()
        }
        if item_ids
        else {}
    )
    units = {u.id: u.code for u in session.exec(select(Unit)).all()}
    grouped: dict[uuid.UUID, list[OrderRequestLine]] = defaultdict(list)
    for line in lines:
        grouped[line.item_id].append(line)
    totals = [
        RequestItemTotal(
            item_id=item_id,
            item_code=items[item_id].code,
            item_name=items[item_id].name,
            base_unit_code=units.get(items[item_id].base_unit_id, ""),
            qty=sum((line.qty for line in group), start=0),
            lines=[RequestLinePublic.model_validate(line) for line in group],
        )
        for item_id, group in grouped.items()
    ]
    totals.sort(key=lambda t: t.item_name.lower())
    return OrderRequestDetail(
        **base.model_dump(),
        recipes=[
            RequestRecipePublic(
                id=x.id,
                recipe_id=x.recipe_id,
                recipe_name=recipes[x.recipe_id].name,
                recipe_is_active=recipes[x.recipe_id].is_active,
                student_count=x.student_count,
            )
            for x in rrs
        ],
        items=totals,
        course_week=week,
        plan_recipe_ids=planned_recipe_ids(session, offering.course_id, week)
        if offering
        else [],
    )


def _load(
    session: SessionDep, scope: Scope, id: uuid.UUID, need: str = "view"
) -> tuple[OrderRequest, RequestCtx]:
    request = get_or_404(session, OrderRequest, id, "Request")
    try:
        ctx = request_ctx(session, request)
    except OrderError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    access = ctx_access(session, scope, ctx)
    if access is None or (need == "edit" and access != "edit"):
        raise forbidden()
    return request, ctx


def _touch(request: OrderRequest, user_id: uuid.UUID) -> None:
    request.updated_at, request.updated_by_id = datetime.now(), user_id


# --- list / open -------------------------------------------------------------------
@router.get("/", response_model=OrderRequestsPublic)
def read_order_requests(
    session: SessionDep,
    current_user: CurrentUser,
    semester_id: uuid.UUID | None = None,
    offering_id: uuid.UUID | None = None,
    program_id: uuid.UUID | None = None,
    week_no: int | None = None,
    status: RequestStatus | None = None,
    skip: int = 0,
    limit: int = 100,
) -> Any:
    """Requests for offerings the user can see (assigned, directed programs, or all)."""
    query = (
        session.query(OrderRequest)
        .join(CourseOffering, col(CourseOffering.id) == OrderRequest.offering_id)
        .join(Courses, col(Courses.course_id) == CourseOffering.course_id)
        .filter(col(OrderRequest.is_active).is_(True))
    )
    query = scope_offerings(session, current_user, query)
    if semester_id:
        query = query.filter(col(CourseOffering.semester_id) == semester_id)
    if offering_id:
        query = query.filter(col(OrderRequest.offering_id) == offering_id)
    if program_id:
        query = query.filter(col(Courses.program_id) == program_id)
    if week_no:
        query = query.filter(col(OrderRequest.week_no) == week_no)
    if status:
        query = query.filter(col(OrderRequest.status) == status)
    query = query.order_by(col(OrderRequest.week_no), col(Courses.course_name))
    rows, count = paginate(query, skip, limit)
    scope = Scope.of(session, current_user)
    return OrderRequestsPublic(data=publics(session, scope, rows), count=count)


@router.post("/", response_model=OrderRequestDetail)
def open_order_request(
    session: SessionDep, current_user: CurrentUser, body: OrderRequestOpen
) -> Any:
    """Return the offering's request for the week, creating a draft if there is none."""
    scope = Scope.of(session, current_user)
    offering = get_or_404(session, CourseOffering, body.offering_id, "Offering")
    course = get_or_404(session, Courses, offering.course_id, "Course")
    access = request_access(session, scope, offering, course)
    existing = session.exec(
        select(OrderRequest).where(
            OrderRequest.offering_id == offering.id,
            OrderRequest.week_no == body.week_no,
            col(OrderRequest.is_active).is_(True),
        )
    ).first()
    if existing:
        if access is None:
            raise forbidden()
        return _detail(session, scope, existing)
    if access != "edit":
        raise forbidden()
    if not offering.is_active:
        raise HTTPException(status_code=400, detail="The offering is inactive")
    semester = get_or_404(session, Semesters, offering.semester_id, "Semester")
    if not (offering.start_week <= body.week_no <= offering.end_week):
        raise HTTPException(
            status_code=400,
            detail=f"The course runs in weeks {offering.start_week}–{offering.end_week}",
        )
    if body.week_no > semester_weeks(semester):
        raise HTTPException(status_code=400, detail="Week is outside the semester")
    request = OrderRequest(
        offering_id=offering.id, week_no=body.week_no, created_by_id=current_user.id
    )
    session.add(request)
    session.flush()
    # Pre-fill from the course plan. If a planned recipe can't be calculated, open
    # the request empty; "Add planned recipes" then shows the error.
    try:
        with session.begin_nested():
            apply_plan(session, request, offering, current_user.id)
    except OrderError:
        pass
    commit_or_409(session)
    session.refresh(request)
    return _detail(session, scope, request)


@router.post("/{id}/apply-plan", response_model=OrderRequestDetail)
def apply_course_plan(
    session: SessionDep, current_user: CurrentUser, id: uuid.UUID
) -> Any:
    """Add the course plan's recipes for this week that the request doesn't have."""
    scope = Scope.of(session, current_user)
    request, ctx = _load(session, scope, id, "edit")
    if ctx.offering is None:
        raise HTTPException(status_code=400, detail="Events have no course plan")
    try:
        apply_plan(session, request, ctx.offering, current_user.id)
    except OrderError as exc:
        session.rollback()
        raise _bad(exc) from exc
    _touch(request, current_user.id)
    session.add(request)
    commit_or_409(session)
    return _detail(session, scope, request)


@router.get("/{id}", response_model=OrderRequestDetail)
def read_order_request(
    session: SessionDep, current_user: CurrentUser, id: uuid.UUID
) -> Any:
    scope = Scope.of(session, current_user)
    request, _ = _load(session, scope, id)
    return _detail(session, scope, request)


# --- recipes -------------------------------------------------------------------------
@router.post("/{id}/recipes", response_model=OrderRequestDetail)
def add_request_recipe(
    session: SessionDep, current_user: CurrentUser, id: uuid.UUID, body: RequestRecipeIn
) -> Any:
    scope = Scope.of(session, current_user)
    request, ctx = _load(session, scope, id, "edit")
    recipe = session.get(Recipe, body.recipe_id)
    if recipe is None or not recipe.is_active:
        raise HTTPException(status_code=400, detail="Recipe not found or inactive")
    try:
        ensure_editable(request)
        session.add(
            OrderRequestRecipe(
                request_id=request.id,
                recipe_id=recipe.id,
                student_count=body.student_count
                if body.student_count is not None
                else ctx.default_count,
                created_by_id=current_user.id,
            )
        )
        session.flush()
        recalculate(session, request, current_user.id)
    except OrderError as exc:
        session.rollback()
        raise _bad(exc) from exc
    _touch(request, current_user.id)
    session.add(request)
    commit_or_409(session)
    return _detail(session, scope, request)


def _request_recipe(
    session: SessionDep, request: OrderRequest, rr_id: uuid.UUID
) -> OrderRequestRecipe:
    rr = session.get(OrderRequestRecipe, rr_id)
    if rr is None or rr.request_id != request.id or not rr.is_active:
        raise HTTPException(status_code=404, detail="Recipe not on this request")
    return rr


@router.put("/{id}/recipes/{rr_id}", response_model=OrderRequestDetail)
def update_request_recipe(
    session: SessionDep,
    current_user: CurrentUser,
    id: uuid.UUID,
    rr_id: uuid.UUID,
    body: RequestRecipeUpdate,
) -> Any:
    scope = Scope.of(session, current_user)
    request, _ = _load(session, scope, id, "edit")
    rr = _request_recipe(session, request, rr_id)
    try:
        ensure_editable(request)
        rr.student_count = body.student_count
        rr.updated_at, rr.updated_by_id = datetime.now(), current_user.id
        session.add(rr)
        session.flush()
        recalculate(session, request, current_user.id)
    except OrderError as exc:
        session.rollback()
        raise _bad(exc) from exc
    _touch(request, current_user.id)
    session.add(request)
    commit_or_409(session)
    return _detail(session, scope, request)


@router.delete("/{id}/recipes/{rr_id}", response_model=OrderRequestDetail)
def remove_request_recipe(
    session: SessionDep, current_user: CurrentUser, id: uuid.UUID, rr_id: uuid.UUID
) -> Any:
    scope = Scope.of(session, current_user)
    request, _ = _load(session, scope, id, "edit")
    rr = _request_recipe(session, request, rr_id)
    try:
        ensure_editable(request)
        rr.is_active = False
        rr.updated_at, rr.updated_by_id = datetime.now(), current_user.id
        session.add(rr)
        session.flush()
        recalculate(session, request, current_user.id)
    except OrderError as exc:
        session.rollback()
        raise _bad(exc) from exc
    _touch(request, current_user.id)
    session.add(request)
    commit_or_409(session)
    return _detail(session, scope, request)


# --- manual lines ---------------------------------------------------------------------
@router.post("/{id}/lines", response_model=OrderRequestDetail)
def add_manual_line(
    session: SessionDep, current_user: CurrentUser, id: uuid.UUID, body: ManualLineIn
) -> Any:
    scope = Scope.of(session, current_user)
    request, ctx = _load(session, scope, id, "edit")
    try:
        ensure_editable(request)
        qty = manual_qty_base(session, body.item_id, body.qty, body.unit_id, ctx.level)
    except OrderError as exc:
        raise _bad(exc) from exc
    session.add(
        OrderRequestLine(
            request_id=request.id,
            item_id=body.item_id,
            qty=qty,
            source=LineSource.manual,
            note=(body.note or "").strip() or None,
            created_by_id=current_user.id,
        )
    )
    _touch(request, current_user.id)
    session.add(request)
    commit_or_409(session)
    return _detail(session, scope, request)


@router.delete("/{id}/lines/{line_id}", response_model=OrderRequestDetail)
def remove_manual_line(
    session: SessionDep, current_user: CurrentUser, id: uuid.UUID, line_id: uuid.UUID
) -> Any:
    scope = Scope.of(session, current_user)
    request, _ = _load(session, scope, id, "edit")
    line = session.get(OrderRequestLine, line_id)
    if line is None or line.request_id != request.id or not line.is_active:
        raise HTTPException(status_code=404, detail="Line not on this request")
    if line.source != LineSource.manual:
        raise HTTPException(
            status_code=400,
            detail="Calculated lines change with the recipes and student counts",
        )
    try:
        ensure_editable(request)
    except OrderError as exc:
        raise _bad(exc) from exc
    line.is_active = False
    line.updated_at, line.updated_by_id = datetime.now(), current_user.id
    session.add(line)
    _touch(request, current_user.id)
    session.add(request)
    commit_or_409(session)
    return _detail(session, scope, request)


# --- workflow ----------------------------------------------------------------------------
@router.post("/{id}/submit", response_model=OrderRequestDetail)
def submit_order_request(
    session: SessionDep, current_user: CurrentUser, id: uuid.UUID
) -> Any:
    scope = Scope.of(session, current_user)
    request, ctx = _load(session, scope, id, "edit")
    try:
        if ctx.event is not None:
            ensure_request_week(session, ctx.event)
        submit(session, request, current_user.id)
        if ctx.event is not None:
            refresh_status(session, ctx.event)
    except (OrderError, EventError) as exc:
        session.rollback()
        raise _bad(exc) from exc
    commit_or_409(session)
    return _detail(session, scope, request)


@router.post("/{id}/return", response_model=OrderRequestDetail)
def return_order_request(
    session: SessionDep, current_user: CurrentUser, id: uuid.UUID, body: ReturnNote
) -> Any:
    """Director sends a submitted request back (or reopens a consolidated one while
    the order is still a draft; the order is rebuilt without it)."""
    scope = Scope.of(session, current_user)
    request, ctx = _load(session, scope, id)
    if not scope.can_consolidate(ctx.program_id):
        raise forbidden()
    try:
        reopen_request(session, request, body.note, current_user.id)
        if ctx.event is not None:
            refresh_status(session, ctx.event)
    except OrderError as exc:
        session.rollback()
        raise _bad(exc) from exc
    commit_or_409(session)
    return _detail(session, scope, request)


@router.post("/{id}/deactivate", response_model=Message)
def delete_order_request(
    session: SessionDep, current_user: CurrentUser, id: uuid.UUID
) -> Any:
    """Discard a draft or returned request (soft delete)."""
    scope = Scope.of(session, current_user)
    request, ctx = _load(session, scope, id, "edit")
    try:
        ensure_editable(request)
    except OrderError as exc:
        raise _bad(exc) from exc
    request.is_active = False
    _touch(request, current_user.id)
    session.add(request)
    session.flush()
    if ctx.event is not None:
        refresh_status(session, ctx.event)
    commit_or_409(session)
    return Message(message="Request discarded")
