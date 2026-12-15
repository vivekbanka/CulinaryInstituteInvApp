import uuid
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import col, select

from app.api.deps import CurrentUser, SessionDep
from app.api.helpers import commit_or_409, get_or_404
from app.api.listing import apply_search, apply_sorting, paginate
from app.api.permissions import forbidden, has_permission
from app.models import (
    CourseOffering,
    Message,
    Semesters,
    SemestersCreate,
    SemestersPublic,
    SemestersPublicList,
    SemestersUpdate,
    UsageEntry,
    UsagePublic,
)

router = APIRouter(prefix="/semesters", tags=["Semester"])
WRITE = [Depends(has_permission("academic:write"))]


def _check_dates(
    session: SessionDep,
    start: datetime,
    end: datetime,
    exclude_id: uuid.UUID | None = None,
) -> None:
    if start >= end:
        raise HTTPException(
            status_code=400, detail="Start date must be before end date"
        )
    query = session.query(Semesters).filter(
        col(Semesters.is_active).is_(True),
        Semesters.start_date <= end,
        Semesters.end_date >= start,
    )
    if exclude_id:
        query = query.filter(Semesters.semester_id != exclude_id)
    if query.first():
        raise HTTPException(
            status_code=400, detail="This semester overlaps with an existing semester"
        )


def semester_usage(session: SessionDep, semester: Semesters) -> UsagePublic:
    count = len(
        session.exec(
            select(CourseOffering.id).where(
                CourseOffering.semester_id == semester.semester_id,
                col(CourseOffering.is_active).is_(True),
            )
        ).all()
    )
    entries = (
        [
            UsageEntry(
                kind="offerings", id=semester.semester_id, label=f"{count} offering(s)"
            )
        ]
        if count
        else []
    )
    return UsagePublic(in_use=bool(count), entries=entries)


@router.get("/", response_model=SemestersPublicList)
def read_semesters(
    session: SessionDep,
    _current_user: CurrentUser,
    skip: int = 0,
    limit: int = 100,
    search: str | None = None,
    include_inactive: bool = False,
    sortBy: str | None = "start_date",
    sortOrder: str = "desc",
) -> Any:
    query = session.query(Semesters)
    if not include_inactive:
        query = query.filter(col(Semesters.is_active).is_(True))
    query = apply_search(query, search, Semesters.semester_name)
    query = apply_sorting(query, Semesters, sortBy, sortOrder)
    items, total_count = paginate(query, skip, limit)
    return SemestersPublicList(data=items, count=total_count)


@router.get("/current", response_model=SemestersPublic)
def get_current_semester(session: SessionDep, _current_user: CurrentUser) -> Any:
    """The active semester that contains today."""
    now = datetime.now()
    current = (
        session.query(Semesters)
        .filter(
            Semesters.start_date <= now,
            Semesters.end_date >= now,
            col(Semesters.is_active).is_(True),
        )
        .first()
    )
    if not current:
        raise HTTPException(
            status_code=404, detail="No active semester found for the current date"
        )
    return current


@router.post("/", response_model=SemestersPublic, dependencies=WRITE)
def create_semester(
    *, session: SessionDep, current_user: CurrentUser, semester_in: SemestersCreate
) -> Any:
    _check_dates(session, semester_in.start_date, semester_in.end_date)
    semester = Semesters.model_validate(
        semester_in,
        update={"created_by_id": current_user.id, "updated_by_id": current_user.id},
    )
    session.add(semester)
    commit_or_409(session)
    session.refresh(semester)
    return semester


@router.put("/{id}", response_model=SemestersPublic, dependencies=WRITE)
def update_semester(
    *,
    session: SessionDep,
    current_user: CurrentUser,
    id: uuid.UUID,
    semester_in: SemestersUpdate,
) -> Any:
    semester = get_or_404(session, Semesters, id, "Semester")
    update_dict = semester_in.model_dump(exclude_unset=True)
    start = update_dict.get("start_date") or semester.start_date
    end = update_dict.get("end_date") or semester.end_date
    _check_dates(session, start, end, exclude_id=id)
    update_dict["updated_at"] = datetime.now()
    update_dict["updated_by_id"] = current_user.id
    semester.sqlmodel_update(update_dict)
    session.add(semester)
    commit_or_409(session)
    session.refresh(semester)
    return semester


@router.get("/{id}", response_model=SemestersPublic)
def read_semester(
    *, session: SessionDep, current_user: CurrentUser, id: uuid.UUID
) -> Any:
    semester = get_or_404(session, Semesters, id, "Semester")
    if not current_user.is_superuser and not semester.is_active:
        raise forbidden()
    return semester


@router.get("/{id}/usage", response_model=UsagePublic)
def read_semester_usage(
    session: SessionDep, _current_user: CurrentUser, id: uuid.UUID
) -> Any:
    return semester_usage(session, get_or_404(session, Semesters, id, "Semester"))


def _set_active(
    session: SessionDep, user_id: uuid.UUID, id: uuid.UUID, active: bool
) -> None:
    semester = get_or_404(session, Semesters, id, "Semester")
    if active:
        _check_dates(session, semester.start_date, semester.end_date, exclude_id=id)
    else:
        usage = semester_usage(session, semester)
        if usage.in_use:
            raise HTTPException(
                status_code=409,
                detail={
                    "message": "Semester still has active offerings",
                    "usage": usage.model_dump(mode="json"),
                },
            )
    semester.is_active = active
    semester.updated_at, semester.updated_by_id = datetime.now(), user_id
    session.add(semester)
    commit_or_409(session)


@router.post("/{id}/deactivate", response_model=Message, dependencies=WRITE)
def deactivate_semester(
    session: SessionDep, current_user: CurrentUser, id: uuid.UUID
) -> Any:
    _set_active(session, current_user.id, id, False)
    return Message(message="Semester deactivated")


@router.post("/{id}/activate", response_model=Message, dependencies=WRITE)
def activate_semester(
    session: SessionDep, current_user: CurrentUser, id: uuid.UUID
) -> Any:
    _set_active(session, current_user.id, id, True)
    return Message(message="Semester activated")


@router.delete("/{id}", dependencies=WRITE)
def delete_semester(
    session: SessionDep, current_user: CurrentUser, id: uuid.UUID
) -> Message:
    """Soft delete (same as deactivate). Kept for older clients."""
    _set_active(session, current_user.id, id, False)
    return Message(message="Semester is deleted successfully")
