"""On-demand reports. Distribution report: a received delivery split by location and
course level (.xlsx or PDF, no prices). Program report: quantities, packs, price and cost of what one
program ordered in a semester over a range of weeks, on screen or as .xlsx. Same
price visibility as the dashboard: Directors their programs, Admin all."""

import re
import uuid
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Response
from sqlmodel import select

from app.api.deps import CurrentUser, SessionDep
from app.api.permissions import forbidden
from app.api.routes.dashboard import PRICE_VIEWERS
from app.models import (
    DistributionReport,
    Program,
    ProgramReport,
    PurchaseOrder,
    Semesters,
)
from app.services.distribution import build_distribution
from app.services.distribution_export import (
    build_distribution_pdf,
    build_distribution_workbook,
)
from app.services.orders import Scope
from app.services.reports import build_program_report, build_program_report_workbook

router = APIRouter(prefix="/reports", tags=["Reports"])
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _report(
    session: SessionDep,
    current_user: CurrentUser,
    program_id: uuid.UUID,
    semester_id: uuid.UUID,
    week_from: int,
    week_to: int | None,
) -> ProgramReport:
    scope = Scope.of(session, current_user)
    if not any(scope.has(p) for p in PRICE_VIEWERS) or not scope.can_view_program(
        program_id
    ):
        raise forbidden()
    program = session.get(Program, program_id)
    semester = session.get(Semesters, semester_id)
    if program is None or semester is None:
        raise HTTPException(status_code=404, detail="Program or semester not found")
    week_to = week_to if week_to is not None else 52
    if week_from < 1 or week_to < week_from or week_to > 52:
        raise HTTPException(
            status_code=400, detail="Choose weeks between 1 and 52, from ≤ to"
        )
    return build_program_report(session, program, semester, week_from, week_to)


@router.get("/program", response_model=ProgramReport)
def read_program_report(
    session: SessionDep,
    current_user: CurrentUser,
    program_id: uuid.UUID,
    semester_id: uuid.UUID,
    week_from: int = 1,
    week_to: int | None = None,
) -> Any:
    """Per item, grouped by category: quantity needed, on hand used, to order,
    packs, average price per pack and cost, for every order that isn't cancelled."""
    return _report(session, current_user, program_id, semester_id, week_from, week_to)


@router.get(
    "/program/export",
    response_class=Response,
    responses={200: {"content": {XLSX: {}}}},
)
def export_program_report(
    session: SessionDep,
    current_user: CurrentUser,
    program_id: uuid.UUID,
    semester_id: uuid.UUID,
    week_from: int = 1,
    week_to: int | None = None,
) -> Response:
    """The program report as .xlsx."""
    report = _report(session, current_user, program_id, semester_id, week_from, week_to)
    program = session.get(Program, program_id)
    name = re.sub(
        r"[^A-Za-z0-9._-]+",
        "-",
        f"{program.code if program else 'program'}-{report.semester_name}"
        f"-weeks{report.week_from}-{report.week_to}-report",
    ).strip("-")
    return Response(
        content=build_program_report_workbook(report),
        media_type=XLSX,
        headers={"Content-Disposition": f'attachment; filename="{name}.xlsx"'},
    )


Level = Literal["1", "2", "3", "4", "5", "none", "event"]


def _distribution(
    session: SessionDep,
    current_user: CurrentUser,
    semester_id: uuid.UUID | None,
    week_no: int | None,
    program_id: uuid.UUID | None,
    purchase_order_id: uuid.UUID | None,
    location_id: uuid.UUID | None,
    level: str | None,
) -> DistributionReport:
    scope = Scope.of(session, current_user)
    programs = {
        i for i in session.exec(select(Program.id)).all() if scope.can_view_program(i)
    }
    if not programs or (program_id is not None and program_id not in programs):
        raise forbidden()
    po = None
    if purchase_order_id is not None:
        # Purchase orders cover every program: same readers as the purchase order page.
        if not (scope.has("orders:approve_purchasing") or scope.has("stock:receive")):
            raise forbidden()
        po = session.get(PurchaseOrder, purchase_order_id)
        if po is None:
            raise HTTPException(status_code=404, detail="Purchase order not found")
        semester_id, week_no = po.semester_id, po.week_no
    if semester_id is None or week_no is None:
        raise HTTPException(
            status_code=400, detail="Choose a semester and week, or a purchase order"
        )
    semester = session.get(Semesters, semester_id)
    if semester is None:
        raise HTTPException(status_code=404, detail="Semester not found")
    return build_distribution(
        session,
        semester,
        week_no,
        {program_id} if program_id else programs,
        purchase_order=po,
        location_id=location_id,
        level=level,
    )


@router.get("/distribution", response_model=DistributionReport)
def read_distribution_report(
    session: SessionDep,
    current_user: CurrentUser,
    semester_id: uuid.UUID | None = None,
    week_no: int | None = None,
    program_id: uuid.UUID | None = None,
    purchase_order_id: uuid.UUID | None = None,
    location_id: uuid.UUID | None = None,
    level: Level | None = None,
) -> Any:
    """What a week's deliveries (or one purchase order's) hold for each location and
    course level: needed, from stock, from the delivery, short, and what's left over.
    Only orders that received something are included."""
    return _distribution(
        session,
        current_user,
        semester_id,
        week_no,
        program_id,
        purchase_order_id,
        location_id,
        level,
    )


@router.get(
    "/distribution/export",
    response_class=Response,
    responses={200: {"content": {XLSX: {}, "application/pdf": {}}}},
)
def export_distribution_report(
    session: SessionDep,
    current_user: CurrentUser,
    format: Literal["xlsx", "pdf"] = "xlsx",
    semester_id: uuid.UUID | None = None,
    week_no: int | None = None,
    program_id: uuid.UUID | None = None,
    purchase_order_id: uuid.UUID | None = None,
    location_id: uuid.UUID | None = None,
    level: Level | None = None,
) -> Response:
    """The distribution report as .xlsx or a printable PDF."""
    report = _distribution(
        session,
        current_user,
        semester_id,
        week_no,
        program_id,
        purchase_order_id,
        location_id,
        level,
    )
    po = report.purchase_order_number
    name = re.sub(
        r"[^A-Za-z0-9._-]+",
        "-",
        f"distribution-{report.semester_name}-week{report.week_no}"
        + (f"-PO-{po}" if po else ""),
    ).strip("-")
    pdf = format == "pdf"
    return Response(
        content=build_distribution_pdf(report)
        if pdf
        else build_distribution_workbook(report),
        media_type="application/pdf" if pdf else XLSX,
        headers={"Content-Disposition": f'attachment; filename="{name}.{format}"'},
    )
