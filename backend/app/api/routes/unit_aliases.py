import uuid
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import col

from app.api.deps import CurrentUser, SessionDep
from app.api.helpers import commit_or_409, get_or_404
from app.api.listing import apply_search, apply_sorting, paginate
from app.api.permissions import has_permission
from app.models import (
    AliasResolution,
    Message,
    PackType,
    Unit,
    UnitAlias,
    UnitAliasCreate,
    UnitAliasesPublic,
    UnitAliasPublic,
    UnitAliasUpdate,
)
from app.services.unit_parser import resolve

router = APIRouter(prefix="/unit-aliases", tags=["UnitAlias"])
WRITE = [Depends(has_permission("master_data:write"))]


def _check_target(
    session: SessionDep, unit_id: uuid.UUID | None, pack_type_id: uuid.UUID | None
) -> None:
    if (unit_id is None) == (pack_type_id is None):
        raise HTTPException(
            status_code=422,
            detail="An alias must point to exactly one unit or one pack type",
        )
    if unit_id and not session.get(Unit, unit_id):
        raise HTTPException(status_code=422, detail="Unit not found")
    if pack_type_id and not session.get(PackType, pack_type_id):
        raise HTTPException(status_code=422, detail="Pack type not found")


@router.get("/", response_model=UnitAliasesPublic)
def read_unit_aliases(
    session: SessionDep,
    _current_user: CurrentUser,
    skip: int = 0,
    limit: int = 100,
    search: str | None = None,
    include_inactive: bool = False,
    sortBy: str | None = "alias",
    sortOrder: str = "asc",
) -> Any:
    query = session.query(UnitAlias)
    if not include_inactive:
        query = query.filter(col(UnitAlias.is_active).is_(True))
    query = apply_search(query, search, UnitAlias.alias)
    query = apply_sorting(query, UnitAlias, sortBy, sortOrder)
    items, count = paginate(query, skip, limit)
    return UnitAliasesPublic(data=items, count=count)


@router.get("/resolve", response_model=AliasResolution)
def resolve_text(session: SessionDep, _current_user: CurrentUser, text: str) -> Any:
    """Test how a spreadsheet unit string would be read."""
    return resolve(session, text)


@router.get("/{id}", response_model=UnitAliasPublic)
def read_unit_alias(
    session: SessionDep, _current_user: CurrentUser, id: uuid.UUID
) -> Any:
    return get_or_404(session, UnitAlias, id, "Alias")


@router.post("/", response_model=UnitAliasPublic, dependencies=WRITE)
def create_unit_alias(
    session: SessionDep, current_user: CurrentUser, alias_in: UnitAliasCreate
) -> Any:
    _check_target(session, alias_in.unit_id, alias_in.pack_type_id)
    alias = UnitAlias.model_validate(
        alias_in, update={"created_by_id": current_user.id}
    )
    session.add(alias)
    commit_or_409(session)
    session.refresh(alias)
    return alias


@router.put("/{id}", response_model=UnitAliasPublic, dependencies=WRITE)
def update_unit_alias(
    session: SessionDep,
    current_user: CurrentUser,
    id: uuid.UUID,
    alias_in: UnitAliasUpdate,
) -> Any:
    alias = get_or_404(session, UnitAlias, id, "Alias")
    data = alias_in.model_dump(exclude_unset=True)
    if "unit_id" in data or "pack_type_id" in data:
        unit_id = data.get(
            "unit_id", alias.unit_id if "pack_type_id" not in data else None
        )
        pack_type_id = data.get(
            "pack_type_id", alias.pack_type_id if "unit_id" not in data else None
        )
        _check_target(session, unit_id, pack_type_id)
        data["unit_id"], data["pack_type_id"] = unit_id, pack_type_id
    alias.sqlmodel_update(
        data, update={"updated_at": datetime.now(), "updated_by_id": current_user.id}
    )
    session.add(alias)
    commit_or_409(session)
    session.refresh(alias)
    return alias


@router.post("/{id}/deactivate", response_model=Message, dependencies=WRITE)
def deactivate_unit_alias(
    session: SessionDep, current_user: CurrentUser, id: uuid.UUID
) -> Any:
    alias = get_or_404(session, UnitAlias, id, "Alias")
    alias.is_active = False
    alias.updated_at, alias.updated_by_id = datetime.now(), current_user.id
    session.add(alias)
    commit_or_409(session)
    return Message(message="Alias deactivated")


@router.post("/{id}/activate", response_model=Message, dependencies=WRITE)
def activate_unit_alias(
    session: SessionDep, current_user: CurrentUser, id: uuid.UUID
) -> Any:
    alias = get_or_404(session, UnitAlias, id, "Alias")
    alias.is_active = True
    alias.updated_at, alias.updated_by_id = datetime.now(), current_user.id
    session.add(alias)
    commit_or_409(session)
    return Message(message="Alias activated")
