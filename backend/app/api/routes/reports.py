"""On-demand reports. Program report: quantities, packs, price and cost of what one
program ordered in a semester over a range of weeks, on screen or as .xlsx. Same
price visibility as the dashboard: Directors their programs, Admin all."""

import re
import uuid
from typing import Any

from fastapi import APIRouter, HTTPException, Response

from app.api.deps import CurrentUser, SessionDep
from app.api.permissions import forbidden
from app.api.routes.dashboard import PRICE_VIEWERS
from app.models import Program, ProgramReport, Semesters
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
