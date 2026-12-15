import uuid
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import col, select

from app.api.deps import CurrentUser, SessionDep
from app.api.helpers import commit_or_409, get_or_404
from app.api.listing import apply_search, apply_sorting, paginate
from app.api.permissions import has_permission
from app.models import (
    Courses,
    Message,
    PersonAssign,
    PersonRef,
    Program,
    ProgramCreate,
    ProgramDirector,
    ProgramPublic,
    ProgramsPublic,
    ProgramUpdate,
    UsageEntry,
    UsagePublic,
)
from app.services.academic import ALL_SCOPE, people, user_has_role, users_with_role

router = APIRouter(prefix="/programs", tags=["Program"])
# Programs and their Directors are managed by Admin (academic:all).
WRITE = [Depends(has_permission(ALL_SCOPE))]
DIRECTOR_ROLE = "Director"


def _directors(
    session: SessionDep, program_ids: list[uuid.UUID]
) -> dict[uuid.UUID, list[PersonRef]]:
    links = session.exec(
        select(ProgramDirector).where(
            col(ProgramDirector.program_id).in_(program_ids),
            col(ProgramDirector.is_active).is_(True),
        )
    ).all()
    refs = people(session, [link.user_id for link in links])
    result: dict[uuid.UUID, list[PersonRef]] = {pid: [] for pid in program_ids}
    for link in links:
        if link.user_id in refs:
            result[link.program_id].append(refs[link.user_id])
    return result


def _public(session: SessionDep, program: Program) -> ProgramPublic:
    return ProgramPublic.model_validate(
        program, update={"directors": _directors(session, [program.id])[program.id]}
    )


def program_usage(session: SessionDep, program: Program) -> UsagePublic:
    courses = session.exec(
        select(Courses).where(
            Courses.program_id == program.id, col(Courses.is_active).is_(True)
        )
    ).all()
    return UsagePublic(
        in_use=bool(courses),
        entries=[
            UsageEntry(kind="course", id=c.course_id, label=c.course_name)
            for c in courses
        ],
    )


@router.get("/", response_model=ProgramsPublic)
def read_programs(
    session: SessionDep,
    _current_user: CurrentUser,
    skip: int = 0,
    limit: int = 100,
    search: str | None = None,
    include_inactive: bool = False,
    sortBy: str | None = "name",
    sortOrder: str = "asc",
) -> Any:
    query = session.query(Program)
    if not include_inactive:
        query = query.filter(col(Program.is_active).is_(True))
    query = apply_search(query, search, Program.code, Program.name)
    query = apply_sorting(query, Program, sortBy, sortOrder)
    items, count = paginate(query, skip, limit)
    directors = _directors(session, [p.id for p in items])
    data = [
        ProgramPublic.model_validate(p, update={"directors": directors[p.id]})
        for p in items
    ]
    return ProgramsPublic(data=data, count=count)


@router.get("/director-options", response_model=list[PersonRef], dependencies=WRITE)
def read_director_options(session: SessionDep) -> Any:
    """Active users holding the Director role, for the assign picker."""
    return users_with_role(session, DIRECTOR_ROLE)


@router.get("/{id}", response_model=ProgramPublic)
def read_program(session: SessionDep, _current_user: CurrentUser, id: uuid.UUID) -> Any:
    return _public(session, get_or_404(session, Program, id, "Program"))


@router.post("/", response_model=ProgramPublic, dependencies=WRITE)
def create_program(
    session: SessionDep, current_user: CurrentUser, program_in: ProgramCreate
) -> Any:
    program = Program.model_validate(
        program_in, update={"created_by_id": current_user.id}
    )
    session.add(program)
    commit_or_409(session)
    session.refresh(program)
    return _public(session, program)


@router.put("/{id}", response_model=ProgramPublic, dependencies=WRITE)
def update_program(
    session: SessionDep,
    current_user: CurrentUser,
    id: uuid.UUID,
    program_in: ProgramUpdate,
) -> Any:
    program = get_or_404(session, Program, id, "Program")
    program.sqlmodel_update(
        program_in.model_dump(exclude_unset=True),
        update={"updated_at": datetime.now(), "updated_by_id": current_user.id},
    )
    session.add(program)
    commit_or_409(session)
    session.refresh(program)
    return _public(session, program)


@router.get("/{id}/usage", response_model=UsagePublic)
def read_program_usage(
    session: SessionDep, _current_user: CurrentUser, id: uuid.UUID
) -> Any:
    return program_usage(session, get_or_404(session, Program, id, "Program"))


@router.post("/{id}/deactivate", response_model=Message, dependencies=WRITE)
def deactivate_program(
    session: SessionDep, current_user: CurrentUser, id: uuid.UUID
) -> Any:
    program = get_or_404(session, Program, id, "Program")
    usage = program_usage(session, program)
    if usage.in_use:
        raise HTTPException(
            status_code=409,
            detail={
                "message": "Program still has active courses",
                "usage": usage.model_dump(mode="json"),
            },
        )
    program.is_active = False
    program.updated_at, program.updated_by_id = datetime.now(), current_user.id
    session.add(program)
    commit_or_409(session)
    return Message(message="Program deactivated")


@router.post("/{id}/activate", response_model=Message, dependencies=WRITE)
def activate_program(
    session: SessionDep, current_user: CurrentUser, id: uuid.UUID
) -> Any:
    program = get_or_404(session, Program, id, "Program")
    program.is_active = True
    program.updated_at, program.updated_by_id = datetime.now(), current_user.id
    session.add(program)
    commit_or_409(session)
    return Message(message="Program activated")


# --- Directors ---------------------------------------------------------------------
@router.post("/{id}/directors", response_model=ProgramPublic, dependencies=WRITE)
def assign_director(
    session: SessionDep, current_user: CurrentUser, id: uuid.UUID, body: PersonAssign
) -> Any:
    program = get_or_404(session, Program, id, "Program")
    if not user_has_role(session, body.user_id, DIRECTOR_ROLE):
        raise HTTPException(
            status_code=400, detail="The user doesn't hold the Director role"
        )
    link = session.exec(
        select(ProgramDirector).where(
            ProgramDirector.program_id == id, ProgramDirector.user_id == body.user_id
        )
    ).first()
    if link is None:
        link = ProgramDirector(
            program_id=id, user_id=body.user_id, created_by_id=current_user.id
        )
    elif not link.is_active:
        link.is_active = True
        link.updated_at, link.updated_by_id = datetime.now(), current_user.id
    session.add(link)
    commit_or_409(session)
    return _public(session, program)


@router.delete(
    "/{id}/directors/{user_id}", response_model=ProgramPublic, dependencies=WRITE
)
def remove_director(
    session: SessionDep, current_user: CurrentUser, id: uuid.UUID, user_id: uuid.UUID
) -> Any:
    """Soft delete: the link is deactivated, so the history stays."""
    program = get_or_404(session, Program, id, "Program")
    link = session.exec(
        select(ProgramDirector).where(
            ProgramDirector.program_id == id,
            ProgramDirector.user_id == user_id,
            col(ProgramDirector.is_active).is_(True),
        )
    ).first()
    if link is None:
        raise HTTPException(
            status_code=404, detail="The user isn't a Director of this program"
        )
    link.is_active = False
    link.updated_at, link.updated_by_id = datetime.now(), current_user.id
    session.add(link)
    commit_or_409(session)
    return _public(session, program)
