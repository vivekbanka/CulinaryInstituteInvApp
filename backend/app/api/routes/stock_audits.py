"""Monthly stock audits (see services/stock_audit.py). Directors count the locations
their programs teach at (`stock:audit`); Admins see every location and approve
(`stock:audit_approve`)."""

import io
import re
import uuid
from datetime import date
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, HTTPException, Response
from openpyxl import Workbook
from openpyxl.styles import Alignment
from sqlmodel import col, func, select

from app.api.deps import CurrentUser, SessionDep
from app.api.helpers import commit_or_409
from app.api.permissions import forbidden
from app.core.config import settings
from app.models import (
    InventoryItem,
    ItemCategory,
    ItemSubCategory,
    Locations,
    StockAudit,
    StockAuditAddItem,
    StockAuditCreate,
    StockAuditDetail,
    StockAuditDue,
    StockAuditLine,
    StockAuditLinePublic,
    StockAuditLinesIn,
    StockAuditPublic,
    StockAuditReview,
    StockAuditsPublic,
    StockAuditStatus,
    Unit,
)
from app.services import stock_audit as sa_svc
from app.services.academic import people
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
from app.services.stock_audit import AuditAccess, AuditError

router = APIRouter(prefix="/stock-audits", tags=["StockAudit"])
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
UNCATEGORISED = "Uncategorised"


def _bad(exc: Exception) -> HTTPException:
    return HTTPException(status_code=409, detail=str(exc))


def _name(refs: dict[uuid.UUID, Any], user_id: uuid.UUID | None) -> str | None:
    ref = refs.get(user_id) if user_id else None
    return (ref.full_name or ref.email) if ref else None


def _publics(
    session: SessionDep, access: AuditAccess, audits: list[StockAudit]
) -> list[StockAuditPublic]:
    if not audits:
        return []
    ids = [a.id for a in audits]
    lines: dict[uuid.UUID, list[StockAuditLine]] = {i: [] for i in ids}
    for ln in session.exec(
        select(StockAuditLine).where(col(StockAuditLine.audit_id).in_(ids))
    ).all():
        lines[ln.audit_id].append(ln)
    locations = {
        loc.location_id: loc.location_name
        for loc in session.exec(select(Locations)).all()
    }
    refs = people(
        session,
        [
            u
            for a in audits
            for u in (a.started_by_id, a.submitted_by_id, a.posted_by_id)
            if u
        ],
    )
    today = date.today()
    out = []
    for a in audits:
        status = sa_svc.status_of(a)
        hidden = access.expected_hidden(a)
        values = [v for v in (sa_svc.value(ln) for ln in lines[a.id]) if v is not None]
        gains = sum((v for v in values if v > 0), start=Decimal(0))
        losses = sum((v for v in values if v < 0), start=Decimal(0))
        out.append(
            StockAuditPublic(
                id=a.id,
                location_id=a.location_id,
                location_name=locations.get(a.location_id, ""),
                period=a.period,
                status=status,
                blind=a.blind,
                note=a.note,
                review_note=a.review_note,
                lines_total=len(lines[a.id]),
                lines_done=sum(
                    1 for ln in lines[a.id] if ln.skipped or ln.counted_qty is not None
                ),
                gains_value=None if hidden else gains,
                losses_value=None if hidden else losses,
                net_value=None if hidden else gains + losses,
                overdue=sa_svc.is_overdue(status, a.period, today),
                created_at=a.created_at,
                started_at=a.started_at,
                started_by_name=_name(refs, a.started_by_id),
                submitted_at=a.submitted_at,
                submitted_by_id=a.submitted_by_id,
                submitted_by_name=_name(refs, a.submitted_by_id),
                posted_at=a.posted_at,
                posted_by_name=_name(refs, a.posted_by_id),
                can_count=access.can_count(a.location_id),
                can_approve=access.can_approve,
                expected_hidden=hidden,
            )
        )
    return out


def _line_publics(
    session: SessionDep, audit: StockAudit, hidden: bool
) -> list[StockAuditLinePublic]:
    lines = sa_svc.audit_lines(session, audit.id)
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
        s.item_subcategory_id: s.item_category_id
        for s in session.exec(select(ItemSubCategory)).all()
    }
    cats = {
        c.item_category_id: c.item_category_name
        for c in session.exec(select(ItemCategory)).all()
    }
    refs = people(session, [ln.counted_by_id for ln in lines if ln.counted_by_id])
    out = []
    for ln in lines:
        item = items[ln.item_id]
        cat_id = (
            subcats.get(item.item_subcategory_id) if item.item_subcategory_id else None
        )
        out.append(
            StockAuditLinePublic(
                id=ln.id,
                item_id=ln.item_id,
                item_code=item.code,
                item_name=item.name,
                category_name=cats.get(cat_id, UNCATEGORISED)
                if cat_id
                else UNCATEGORISED,
                unit=units.get(item.base_unit_id, ""),
                expected_qty=None if hidden else ln.expected_qty,
                counted_qty=ln.counted_qty,
                skipped=ln.skipped,
                variance=None if hidden else sa_svc.variance(ln),
                variance_pct=None if hidden else sa_svc.variance_pct(ln),
                unit_cost=ln.unit_cost,
                value=None if hidden else sa_svc.value(ln),
                needs_reason=False if hidden else sa_svc.needs_reason(ln),
                reason_code=ln.reason_code,
                note=ln.note,
                added_by_hand=ln.added_by_hand,
                counted_by_name=_name(refs, ln.counted_by_id),
                posted_qty=ln.posted_qty,
            )
        )
    out.sort(
        key=lambda r: (
            r.category_name == UNCATEGORISED,
            r.category_name.lower(),
            r.item_name.lower(),
        )
    )
    return out


def _detail(
    session: SessionDep, access: AuditAccess, audit: StockAudit
) -> StockAuditDetail:
    public = _publics(session, access, [audit])[0]
    return StockAuditDetail(
        **public.model_dump(),
        lines=_line_publics(session, audit, public.expected_hidden),
        variance_pct_limit=settings.AUDIT_VARIANCE_PCT,
        variance_value_limit=settings.AUDIT_VARIANCE_VALUE,
    )


def _load(session: SessionDep, access: AuditAccess, id: uuid.UUID) -> StockAudit:
    audit = session.get(StockAudit, id)
    if audit is None or not access.can_see(audit.location_id) or not access.any:
        raise HTTPException(status_code=404, detail="Audit not found")
    return audit


def _counter(
    session: SessionDep, current_user: CurrentUser, id: uuid.UUID
) -> tuple[AuditAccess, StockAudit]:
    access = AuditAccess.of(session, current_user)
    audit = _load(session, access, id)
    if not access.can_count(audit.location_id):
        raise forbidden()
    return access, audit


def _approver(
    session: SessionDep, current_user: CurrentUser, id: uuid.UUID
) -> tuple[AuditAccess, StockAudit]:
    access = AuditAccess.of(session, current_user)
    audit = _load(session, access, id)
    if not access.can_approve:
        raise forbidden()
    return access, audit


def _commit_detail(
    session: SessionDep, access: AuditAccess, audit: StockAudit
) -> StockAuditDetail:
    commit_or_409(session)
    session.refresh(audit)
    return _detail(session, access, audit)


@router.get("/", response_model=StockAuditsPublic)
def read_stock_audits(
    session: SessionDep,
    current_user: CurrentUser,
    location_id: uuid.UUID | None = None,
    status: StockAuditStatus | None = None,
    skip: int = 0,
    limit: int = 100,
) -> Any:
    access = AuditAccess.of(session, current_user)
    if not access.any:
        raise forbidden()
    stmt = select(StockAudit)
    if access.locations is not None:
        stmt = stmt.where(
            col(StockAudit.location_id).in_(access.locations or {uuid.uuid4()})
        )
    if location_id:
        stmt = stmt.where(StockAudit.location_id == location_id)
    if status:
        stmt = stmt.where(StockAudit.status == status)
    count = session.exec(select(func.count()).select_from(stmt.subquery())).one()
    audits = session.exec(
        stmt.order_by(col(StockAudit.period).desc(), col(StockAudit.created_at).desc())
        .offset(skip)
        .limit(min(limit, 500))
    ).all()
    return StockAuditsPublic(data=_publics(session, access, list(audits)), count=count)


@router.get("/due", response_model=list[StockAuditDue])
def read_audits_due(session: SessionDep, current_user: CurrentUser) -> Any:
    """This month's audit for every location the user can audit (or none yet)."""
    access = AuditAccess.of(session, current_user)
    if not access.any:
        return []
    today = date.today()
    period = sa_svc.month_start(today)
    audits = {
        a.location_id: a
        for a in session.exec(
            select(StockAudit).where(
                StockAudit.period == period,
                StockAudit.status != StockAuditStatus.cancelled,
            )
        ).all()
    }
    out = []
    for loc in session.exec(
        select(Locations)
        .where(col(Locations.location_is_active).is_(True))
        .order_by(col(Locations.location_name))
    ).all():
        if not access.can_see(loc.location_id):
            continue
        a = audits.get(loc.location_id)
        status = sa_svc.status_of(a) if a else None
        out.append(
            StockAuditDue(
                location_id=loc.location_id,
                location_name=loc.location_name,
                period=period,
                audit_id=a.id if a else None,
                status=status,
                overdue=sa_svc.is_overdue(status, period, today),
            )
        )
    return out


@router.post("/", response_model=StockAuditDetail)
def create_stock_audit(
    session: SessionDep, current_user: CurrentUser, audit_in: StockAuditCreate
) -> Any:
    access = AuditAccess.of(session, current_user)
    if not access.can_count(audit_in.location_id):
        raise forbidden()
    loc = session.get(Locations, audit_in.location_id)
    if loc is None or not loc.location_is_active:
        raise HTTPException(status_code=422, detail="Location not found or inactive")
    try:
        audit = sa_svc.create_audit(
            session,
            location_id=audit_in.location_id,
            period=audit_in.period,
            blind=audit_in.blind,
            note=audit_in.note,
            user_id=current_user.id,
        )
    except AuditError as exc:
        session.rollback()
        raise _bad(exc) from exc
    return _commit_detail(session, access, audit)


@router.get("/{id}", response_model=StockAuditDetail)
def read_stock_audit(
    session: SessionDep, current_user: CurrentUser, id: uuid.UUID
) -> Any:
    access = AuditAccess.of(session, current_user)
    return _detail(session, access, _load(session, access, id))


def _run(
    session: SessionDep, access: AuditAccess, audit: StockAudit, fn: Any
) -> StockAuditDetail:
    try:
        fn()
    except AuditError as exc:
        session.rollback()
        raise _bad(exc) from exc
    return _commit_detail(session, access, audit)


@router.post("/{id}/start", response_model=StockAuditDetail)
def start_stock_audit(
    session: SessionDep, current_user: CurrentUser, id: uuid.UUID
) -> Any:
    """Take the snapshot of expected stock and start counting."""
    access, audit = _counter(session, current_user, id)
    return _run(
        session,
        access,
        audit,
        lambda: sa_svc.start_counting(session, audit, current_user.id),
    )


@router.put("/{id}/lines", response_model=StockAuditDetail)
def update_stock_audit_lines(
    session: SessionDep,
    current_user: CurrentUser,
    id: uuid.UUID,
    body: StockAuditLinesIn,
) -> Any:
    """Save counts (null = not counted yet), skips, reasons and notes."""
    access, audit = _counter(session, current_user, id)
    return _run(
        session,
        access,
        audit,
        lambda: sa_svc.update_lines(session, audit, body.lines, current_user.id),
    )


@router.post("/{id}/lines", response_model=StockAuditDetail)
def add_stock_audit_item(
    session: SessionDep,
    current_user: CurrentUser,
    id: uuid.UUID,
    body: StockAuditAddItem,
) -> Any:
    access, audit = _counter(session, current_user, id)
    return _run(
        session,
        access,
        audit,
        lambda: sa_svc.add_item(session, audit, body.item_id, current_user.id),
    )


@router.post("/{id}/submit", response_model=StockAuditDetail)
def submit_stock_audit(
    session: SessionDep, current_user: CurrentUser, id: uuid.UUID
) -> Any:
    access, audit = _counter(session, current_user, id)
    return _run(
        session, access, audit, lambda: sa_svc.submit(session, audit, current_user.id)
    )


@router.post("/{id}/return", response_model=StockAuditDetail)
def return_stock_audit(
    session: SessionDep,
    current_user: CurrentUser,
    id: uuid.UUID,
    body: StockAuditReview,
) -> Any:
    """Send a submitted audit back for recounting, with a note."""
    access, audit = _approver(session, current_user, id)
    return _run(
        session,
        access,
        audit,
        lambda: sa_svc.send_back(session, audit, body.note, current_user.id),
    )


@router.post("/{id}/approve", response_model=StockAuditDetail)
def approve_stock_audit(
    session: SessionDep, current_user: CurrentUser, id: uuid.UUID
) -> Any:
    """Approve and post the differences as stock adjustments (not by the submitter)."""
    access, audit = _approver(session, current_user, id)
    return _run(
        session,
        access,
        audit,
        lambda: sa_svc.approve_and_post(session, audit, current_user.id),
    )


@router.post("/{id}/cancel", response_model=StockAuditDetail)
def cancel_stock_audit(
    session: SessionDep, current_user: CurrentUser, id: uuid.UUID
) -> Any:
    access, audit = _counter(session, current_user, id)
    return _run(
        session, access, audit, lambda: sa_svc.cancel(session, audit, current_user.id)
    )


@router.get(
    "/{id}/export", response_class=Response, responses={200: {"content": {XLSX: {}}}}
)
def export_stock_audit(
    session: SessionDep, current_user: CurrentUser, id: uuid.UUID
) -> Response:
    """Count sheet (to print and fill in) and, unless hidden, the variance report."""
    access = AuditAccess.of(session, current_user)
    audit = _load(session, access, id)
    detail = _detail(session, access, audit)
    wb = Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = "Count sheet"
    title = f"{detail.location_name}: stock audit {detail.period:%B %Y}"
    ws.cell(row=1, column=1, value=title).font = TITLE
    ws.cell(
        row=2,
        column=1,
        value="Count what is on the shelf; write the quantity in the item's unit.",
    )
    hidden = detail.expected_hidden
    heads = ["Code", "Item", "Unit"] + ([] if hidden else ["Expected"]) + ["Counted"]
    _header(ws, 4, heads)
    row, category = 4, None
    for ln in detail.lines:
        if ln.category_name != category:
            category = ln.category_name
            row += 1
            ws.cell(row=row, column=1, value=category).font = BOLD
            for c in range(1, len(heads) + 1):
                ws.cell(row=row, column=c).fill = SECTION_FILL
        row += 1
        vals: list[str | float | None] = [ln.item_code, ln.item_name, ln.unit]
        if not hidden:
            vals.append(_num(ln.expected_qty))
        vals.append(None if ln.skipped else _num(ln.counted_qty))
        for c, v in enumerate(vals, start=1):
            cell = ws.cell(row=row, column=c, value=v)
            if c > 3:
                cell.number_format = QTY_FMT
    _widths(ws, {1: 12, 2: 40, 3: 8, 4: 14, 5: 14})
    ws.freeze_panes = "C5"

    if not hidden:
        vs = wb.create_sheet("Variance")
        vs.cell(row=1, column=1, value=f"{title}: variance").font = TITLE
        vs.cell(
            row=2,
            column=1,
            value=f"Status {detail.status.value}. Net value {detail.net_value or 0:.2f} "
            f"(gains {detail.gains_value or 0:.2f}, losses {detail.losses_value or 0:.2f}).",
        )
        vheads = [
            "Code",
            "Item",
            "Category",
            "Unit",
            "Expected",
            "Counted",
            "Variance",
            "Variance %",
            "Unit cost",
            "Value",
            "Reason",
            "Note",
        ]
        _header(vs, 4, vheads)
        r = 4
        changed = [ln for ln in detail.lines if ln.variance]
        changed.sort(key=lambda ln: abs(ln.value or Decimal(0)), reverse=True)
        for ln in changed:
            r += 1
            vals2: list[str | float | None] = [
                ln.item_code,
                ln.item_name,
                ln.category_name,
                ln.unit,
                _num(ln.expected_qty),
                _num(ln.counted_qty),
                _num(ln.variance),
                _num(ln.variance_pct),
                _num(ln.unit_cost),
                _num(ln.value),
                ln.reason_code.value if ln.reason_code else None,
                ln.note,
            ]
            for c, v in enumerate(vals2, start=1):
                cell = vs.cell(row=r, column=c, value=v)
                if c in (5, 6, 7, 8, 9):
                    cell.number_format = QTY_FMT
                if c == 10:
                    cell.number_format = MONEY_FMT
        for c in range(1, len(vheads) + 1):
            vs.cell(row=4, column=c).alignment = Alignment(wrap_text=True)
        _widths(vs, {1: 12, 2: 34, 3: 18, 4: 7, 11: 16, 12: 30})
        vs.freeze_panes = "C5"

    buf = io.BytesIO()
    wb.save(buf)
    name = re.sub(
        r"[^A-Za-z0-9._-]+", "-", f"audit-{detail.location_name}-{detail.period:%Y-%m}"
    ).strip("-")
    return Response(
        content=buf.getvalue(),
        media_type=XLSX,
        headers={"Content-Disposition": f'attachment; filename="{name}.xlsx"'},
    )
