import math
import uuid
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import col, select

from app.api.deps import CurrentUser, SessionDep
from app.api.helpers import commit_or_409
from app.api.listing import apply_search, apply_sorting, paginate
from app.api.permissions import forbidden, has_permission
from app.models import (
    CourseOffering,
    CourseOfferingCreate,
    CourseOfferingPublic,
    CourseOfferingsPublic,
    CourseOfferingUpdate,
    Courses,
    Locations,
    Message,
    OfferingFaculty,
    PersonAssign,
    PersonRef,
    Program,
    Semesters,
    User,
)
from app.services.academic import (
    can_manage_program,
    people,
    scope_offerings,
    user_has_role,
    users_with_role,
)

router = APIRouter(prefix="/offerings", tags=["Offering"])
WRITE = [Depends(has_permission("academic:write"))]
FACULTY_ROLE = "Faculty"
SORTABLE = {"start_week", "end_week", "student_count", "created_at", "course_name"}


def semester_weeks(semester: Semesters) -> int:
    return max(1, math.ceil(((semester.end_date - semester.start_date).days + 1) / 7))


def _to_public(
    session: SessionDep, offerings: list[CourseOffering]
) -> list[CourseOfferingPublic]:
    if not offerings:
        return []
    courses = {
        c.course_id: c
        for c in session.exec(
            select(Courses).where(
                col(Courses.course_id).in_({o.course_id for o in offerings})
            )
        )
    }
    semesters = {
        s.semester_id: s
        for s in session.exec(
            select(Semesters).where(
                col(Semesters.semester_id).in_({o.semester_id for o in offerings})
            )
        )
    }
    locations = {
        loc.location_id: loc
        for loc in session.exec(
            select(Locations).where(
                col(Locations.location_id).in_({o.location_id for o in offerings})
            )
        )
    }
    program_ids = {c.program_id for c in courses.values() if c.program_id}
    programs = (
        {
            p.id: p
            for p in session.exec(
                select(Program).where(col(Program.id).in_(program_ids))
            )
        }
        if program_ids
        else {}
    )
    links = session.exec(
        select(OfferingFaculty).where(
            col(OfferingFaculty.offering_id).in_([o.id for o in offerings]),
            col(OfferingFaculty.is_active).is_(True),
        )
    ).all()
    refs = people(session, [link.user_id for link in links])
    faculty: dict[uuid.UUID, list[PersonRef]] = {o.id: [] for o in offerings}
    for link in links:
        if link.user_id in refs:
            faculty[link.offering_id].append(refs[link.user_id])

    result = []
    for o in offerings:
        course = courses[o.course_id]
        program = programs.get(course.program_id) if course.program_id else None
        result.append(
            CourseOfferingPublic.model_validate(
                o,
                update={
                    "semester_name": semesters[o.semester_id].semester_name,
                    "course_name": course.course_name,
                    "course_level": course.level,
                    "program_id": course.program_id,
                    "program_name": program.name if program else None,
                    "location_name": locations[o.location_id].location_name,
                    "faculty": faculty[o.id],
                },
            )
        )
    return result


def _get_visible(session: SessionDep, user: User, id: uuid.UUID) -> CourseOffering:
    """404 unless the offering exists and is in the user's scope (hides others' offerings)."""
    query = (
        session.query(CourseOffering)
        .join(Courses, col(Courses.course_id) == CourseOffering.course_id)
        .filter(CourseOffering.id == id)
    )
    offering = scope_offerings(session, user, query).first()
    if offering is None:
        raise HTTPException(status_code=404, detail="Offering not found")
    return offering


def _check_manage(session: SessionDep, user: User, course: Courses) -> None:
    if not can_manage_program(session, user, course.program_id):
        raise forbidden()


def _validate(
    session: SessionDep,
    semester_id: uuid.UUID,
    course_id: uuid.UUID,
    location_id: uuid.UUID,
    start_week: int,
    end_week: int,
) -> tuple[Semesters, Courses]:
    semester = session.get(Semesters, semester_id)
    if not semester or not semester.is_active:
        raise HTTPException(status_code=400, detail="Semester not found or inactive")
    course = session.get(Courses, course_id)
    if not course or not course.is_active:
        raise HTTPException(status_code=400, detail="Course not found or inactive")
    location = session.get(Locations, location_id)
    if not location or not location.location_is_active:
        raise HTTPException(status_code=400, detail="Location not found or inactive")
    if end_week < start_week:
        raise HTTPException(
            status_code=400, detail="End week must be on or after start week"
        )
    weeks = semester_weeks(semester)
    if end_week > weeks:
        raise HTTPException(
            status_code=400,
            detail=f"The semester has {weeks} weeks; end week is {end_week}",
        )
    return semester, course


@router.get("/", response_model=CourseOfferingsPublic)
def read_offerings(
    session: SessionDep,
    current_user: CurrentUser,
    skip: int = 0,
    limit: int = 100,
    search: str | None = None,
    semester_id: uuid.UUID | None = None,
    program_id: uuid.UUID | None = None,
    course_id: uuid.UUID | None = None,
    location_id: uuid.UUID | None = None,
    mine: bool = False,
    include_inactive: bool = False,
    sortBy: str | None = "course_name",
    sortOrder: str = "asc",
) -> Any:
    """Offerings the user may see: Admin all, Directors their programs, Faculty their own.
    `mine=true` keeps only offerings the user teaches."""
    query = session.query(CourseOffering).join(
        Courses, col(Courses.course_id) == CourseOffering.course_id
    )
    query = scope_offerings(session, current_user, query)
    if not include_inactive:
        query = query.filter(col(CourseOffering.is_active).is_(True))
    if semester_id:
        query = query.filter(CourseOffering.semester_id == semester_id)
    if program_id:
        query = query.filter(Courses.program_id == program_id)
    if course_id:
        query = query.filter(CourseOffering.course_id == course_id)
    if location_id:
        query = query.filter(CourseOffering.location_id == location_id)
    if mine:
        query = query.filter(
            col(CourseOffering.id).in_(
                select(OfferingFaculty.offering_id).where(
                    OfferingFaculty.user_id == current_user.id,
                    col(OfferingFaculty.is_active).is_(True),
                )
            )
        )
    query = apply_search(query, search, Courses.course_name)
    if sortBy == "course_name":
        name = col(Courses.course_name)
        query = query.order_by(
            name.desc() if sortOrder.lower() == "desc" else name.asc()
        )
    else:
        query = apply_sorting(
            query, CourseOffering, sortBy, sortOrder, allowed=SORTABLE
        )
    items, count = paginate(query, skip, limit)
    return CourseOfferingsPublic(data=_to_public(session, items), count=count)


@router.get("/faculty-options", response_model=list[PersonRef], dependencies=WRITE)
def read_faculty_options(session: SessionDep) -> Any:
    """Active users holding the Faculty role, for the assign picker."""
    return users_with_role(session, FACULTY_ROLE)


@router.get("/{id}", response_model=CourseOfferingPublic)
def read_offering(session: SessionDep, current_user: CurrentUser, id: uuid.UUID) -> Any:
    return _to_public(session, [_get_visible(session, current_user, id)])[0]


@router.post("/", response_model=CourseOfferingPublic, dependencies=WRITE)
def create_offering(
    session: SessionDep, current_user: CurrentUser, offering_in: CourseOfferingCreate
) -> Any:
    _, course = _validate(
        session,
        offering_in.semester_id,
        offering_in.course_id,
        offering_in.location_id,
        offering_in.start_week,
        offering_in.end_week,
    )
    _check_manage(session, current_user, course)
    offering = CourseOffering.model_validate(
        offering_in, update={"created_by_id": current_user.id}
    )
    session.add(offering)
    commit_or_409(session)
    session.refresh(offering)
    return _to_public(session, [offering])[0]


@router.put("/{id}", response_model=CourseOfferingPublic, dependencies=WRITE)
def update_offering(
    session: SessionDep,
    current_user: CurrentUser,
    id: uuid.UUID,
    offering_in: CourseOfferingUpdate,
) -> Any:
    offering = _get_visible(session, current_user, id)
    changes = offering_in.model_dump(exclude_unset=True)
    _, course = _validate(
        session,
        offering.semester_id,
        offering.course_id,
        changes.get("location_id") or offering.location_id,
        changes.get("start_week") or offering.start_week,
        changes.get("end_week") or offering.end_week,
    )
    _check_manage(session, current_user, course)
    offering.sqlmodel_update(
        changes, update={"updated_at": datetime.now(), "updated_by_id": current_user.id}
    )
    session.add(offering)
    commit_or_409(session)
    session.refresh(offering)
    return _to_public(session, [offering])[0]


def _set_active(
    session: SessionDep, user: User, id: uuid.UUID, active: bool
) -> CourseOffering:
    offering = _get_visible(session, user, id)
    course = session.get(Courses, offering.course_id)
    assert course is not None
    _check_manage(session, user, course)
    offering.is_active = active
    offering.updated_at, offering.updated_by_id = datetime.now(), user.id
    session.add(offering)
    commit_or_409(session)
    return offering


@router.post("/{id}/deactivate", response_model=Message, dependencies=WRITE)
def deactivate_offering(
    session: SessionDep, current_user: CurrentUser, id: uuid.UUID
) -> Any:
    _set_active(session, current_user, id, False)
    return Message(message="Offering deactivated")


@router.post("/{id}/activate", response_model=Message, dependencies=WRITE)
def activate_offering(
    session: SessionDep, current_user: CurrentUser, id: uuid.UUID
) -> Any:
    _set_active(session, current_user, id, True)
    return Message(message="Offering activated")


# --- Faculty assignment -----------------------------------------------------------
@router.post("/{id}/faculty", response_model=CourseOfferingPublic, dependencies=WRITE)
def assign_faculty(
    session: SessionDep, current_user: CurrentUser, id: uuid.UUID, body: PersonAssign
) -> Any:
    offering = _get_visible(session, current_user, id)
    course = session.get(Courses, offering.course_id)
    assert course is not None
    _check_manage(session, current_user, course)
    if not user_has_role(session, body.user_id, FACULTY_ROLE):
        raise HTTPException(
            status_code=400, detail="The user doesn't hold the Faculty role"
        )
    link = session.exec(
        select(OfferingFaculty).where(
            OfferingFaculty.offering_id == id, OfferingFaculty.user_id == body.user_id
        )
    ).first()
    if link is None:
        link = OfferingFaculty(
            offering_id=id, user_id=body.user_id, created_by_id=current_user.id
        )
    elif not link.is_active:
        link.is_active = True
        link.updated_at, link.updated_by_id = datetime.now(), current_user.id
    session.add(link)
    commit_or_409(session)
    return _to_public(session, [offering])[0]


@router.delete(
    "/{id}/faculty/{user_id}", response_model=CourseOfferingPublic, dependencies=WRITE
)
def remove_faculty(
    session: SessionDep, current_user: CurrentUser, id: uuid.UUID, user_id: uuid.UUID
) -> Any:
    """Soft delete: the link is deactivated, so the history stays."""
    offering = _get_visible(session, current_user, id)
    course = session.get(Courses, offering.course_id)
    assert course is not None
    _check_manage(session, current_user, course)
    link = session.exec(
        select(OfferingFaculty).where(
            OfferingFaculty.offering_id == id,
            OfferingFaculty.user_id == user_id,
            col(OfferingFaculty.is_active).is_(True),
        )
    ).first()
    if link is None:
        raise HTTPException(
            status_code=404, detail="The user isn't assigned to this offering"
        )
    link.is_active = False
    link.updated_at, link.updated_by_id = datetime.now(), current_user.id
    session.add(link)
    commit_or_409(session)
    return _to_public(session, [offering])[0]
