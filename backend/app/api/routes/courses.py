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
    Courses,
    CoursesCreate,
    CoursesPublic,
    CoursesPublicList,
    CoursesUpdate,
    Message,
    Program,
    UsageEntry,
    UsagePublic,
    User,
)
from app.services.academic import can_manage_program

router = APIRouter(prefix="/courses", tags=["Course"])
WRITE = [Depends(has_permission("academic:write"))]


def _check_program(
    session: SessionDep, user: User, program_id: uuid.UUID | None
) -> None:
    """Directors may only put courses in programs they direct; Admin anywhere."""
    if program_id is not None:
        program = session.get(Program, program_id)
        if not program or not program.is_active:
            raise HTTPException(status_code=400, detail="Program not found or inactive")
    if not can_manage_program(session, user, program_id):
        raise forbidden()


def course_usage(session: SessionDep, course: Courses) -> UsagePublic:
    count = len(
        session.exec(
            select(CourseOffering.id).where(
                CourseOffering.course_id == course.course_id,
                col(CourseOffering.is_active).is_(True),
            )
        ).all()
    )
    entries = (
        [
            UsageEntry(
                kind="offerings", id=course.course_id, label=f"{count} offering(s)"
            )
        ]
        if count
        else []
    )
    return UsagePublic(in_use=bool(count), entries=entries)


@router.get("/", response_model=CoursesPublicList)
def read_courses(
    session: SessionDep,
    _current_user: CurrentUser,
    skip: int = 0,
    limit: int = 100,
    search: str | None = None,
    program_id: uuid.UUID | None = None,
    level: int | None = None,
    include_inactive: bool = False,
    sortBy: str | None = "course_name",
    sortOrder: str = "asc",
) -> Any:
    """Courses are catalog data: every logged-in user can read them."""
    query = session.query(Courses)
    if not include_inactive:
        query = query.filter(col(Courses.is_active).is_(True))
    if program_id:
        query = query.filter(Courses.program_id == program_id)
    if level:
        query = query.filter(Courses.level == level)
    query = apply_search(query, search, Courses.course_name, Courses.course_description)
    query = apply_sorting(query, Courses, sortBy, sortOrder)
    items, total_count = paginate(query, skip, limit)
    return CoursesPublicList(data=items, count=total_count)


@router.post("/", response_model=CoursesPublic, dependencies=WRITE)
def create_course(
    *, session: SessionDep, current_user: CurrentUser, course_in: CoursesCreate
) -> Any:
    _check_program(session, current_user, course_in.program_id)
    course = Courses.model_validate(
        course_in,
        update={"created_by_id": current_user.id, "updated_by_id": current_user.id},
    )
    session.add(course)
    commit_or_409(session)
    session.refresh(course)
    return course


@router.put("/{id}", response_model=CoursesPublic, dependencies=WRITE)
def update_course(
    *,
    session: SessionDep,
    current_user: CurrentUser,
    id: uuid.UUID,
    course_in: CoursesUpdate,
) -> Any:
    course = get_or_404(session, Courses, id, "Course")
    if not can_manage_program(session, current_user, course.program_id):
        raise forbidden()
    update_dict = course_in.model_dump(exclude_unset=True)
    if "program_id" in update_dict and update_dict["program_id"] != course.program_id:
        _check_program(session, current_user, update_dict["program_id"])
    update_dict["updated_at"] = datetime.now()
    update_dict["updated_by_id"] = current_user.id
    course.sqlmodel_update(update_dict)
    session.add(course)
    commit_or_409(session)
    session.refresh(course)
    return course


@router.get("/{id}", response_model=CoursesPublic)
def read_course(
    *, session: SessionDep, current_user: CurrentUser, id: uuid.UUID
) -> Any:
    course = get_or_404(session, Courses, id, "Course")
    if not current_user.is_superuser and not course.is_active:
        raise forbidden()
    return course


@router.get("/{id}/usage", response_model=UsagePublic)
def read_course_usage(
    session: SessionDep, _current_user: CurrentUser, id: uuid.UUID
) -> Any:
    return course_usage(session, get_or_404(session, Courses, id, "Course"))


def _set_active(session: SessionDep, user: User, id: uuid.UUID, active: bool) -> None:
    course = get_or_404(session, Courses, id, "Course")
    if not can_manage_program(session, user, course.program_id):
        raise forbidden()
    if not active:
        usage = course_usage(session, course)
        if usage.in_use:
            raise HTTPException(
                status_code=409,
                detail={
                    "message": "Course still has active offerings",
                    "usage": usage.model_dump(mode="json"),
                },
            )
    course.is_active = active
    course.updated_at, course.updated_by_id = datetime.now(), user.id
    session.add(course)
    commit_or_409(session)


@router.post("/{id}/deactivate", response_model=Message, dependencies=WRITE)
def deactivate_course(
    session: SessionDep, current_user: CurrentUser, id: uuid.UUID
) -> Any:
    _set_active(session, current_user, id, False)
    return Message(message="Course deactivated")


@router.post("/{id}/activate", response_model=Message, dependencies=WRITE)
def activate_course(
    session: SessionDep, current_user: CurrentUser, id: uuid.UUID
) -> Any:
    _set_active(session, current_user, id, True)
    return Message(message="Course activated")


@router.delete("/{id}", dependencies=WRITE)
def delete_course(
    session: SessionDep, current_user: CurrentUser, id: uuid.UUID
) -> Message:
    """Soft delete (same as deactivate). Kept for older clients."""
    _set_active(session, current_user, id, False)
    return Message(message="Course is deleted successfully")
