import uuid
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import col, func, select

from app.api.deps import CurrentUser, SessionDep
from app.api.helpers import commit_or_409, get_or_404
from app.api.listing import apply_search, apply_sorting, paginate
from app.api.permissions import has_permission
from app.models import (
    InventoryItem,
    Message,
    PackType,
    PackTypeCreate,
    PackTypePublic,
    PackTypesPublic,
    PackTypeUpdate,
    SupplierItem,
    UnitAlias,
    UsageEntry,
    UsagePublic,
)

router = APIRouter(prefix="/pack-types", tags=["PackType"])
WRITE = [Depends(has_permission("master_data:write"))]


def pack_type_usage(session: SessionDep, pack_type: PackType) -> UsagePublic:
    rows = session.exec(
        select(SupplierItem, InventoryItem)
        .join(InventoryItem, InventoryItem.id == SupplierItem.item_id)
        .where(
            SupplierItem.pack_type_id == pack_type.id,
            col(SupplierItem.is_active).is_(True),
        )
    ).all()
    entries = [
        UsageEntry(kind="supplier_item", id=si.id, label=f"{item.code} {item.name}")
        for si, item in rows
    ]
    aliases = session.exec(
        select(func.count())
        .select_from(UnitAlias)
        .where(
            UnitAlias.pack_type_id == pack_type.id, col(UnitAlias.is_active).is_(True)
        )
    ).one()
    if aliases:
        entries.append(
            UsageEntry(kind="aliases", id=pack_type.id, label=f"{aliases} alias(es)")
        )
    return UsagePublic(in_use=bool(entries), entries=entries)


@router.get("/", response_model=PackTypesPublic)
def read_pack_types(
    session: SessionDep,
    _current_user: CurrentUser,
    skip: int = 0,
    limit: int = 100,
    search: str | None = None,
    include_inactive: bool = False,
    sortBy: str | None = "code",
    sortOrder: str = "asc",
) -> Any:
    query = session.query(PackType)
    if not include_inactive:
        query = query.filter(col(PackType.is_active).is_(True))
    query = apply_search(query, search, PackType.code, PackType.name)
    query = apply_sorting(query, PackType, sortBy, sortOrder)
    items, count = paginate(query, skip, limit)
    return PackTypesPublic(data=items, count=count)


@router.get("/{id}", response_model=PackTypePublic)
def read_pack_type(
    session: SessionDep, _current_user: CurrentUser, id: uuid.UUID
) -> Any:
    return get_or_404(session, PackType, id, "Pack type")


@router.post("/", response_model=PackTypePublic, dependencies=WRITE)
def create_pack_type(
    session: SessionDep, current_user: CurrentUser, pack_in: PackTypeCreate
) -> Any:
    pack_type = PackType.model_validate(
        pack_in, update={"created_by_id": current_user.id}
    )
    session.add(pack_type)
    commit_or_409(session)
    session.refresh(pack_type)
    return pack_type


@router.put("/{id}", response_model=PackTypePublic, dependencies=WRITE)
def update_pack_type(
    session: SessionDep,
    current_user: CurrentUser,
    id: uuid.UUID,
    pack_in: PackTypeUpdate,
) -> Any:
    pack_type = get_or_404(session, PackType, id, "Pack type")
    pack_type.sqlmodel_update(
        pack_in.model_dump(exclude_unset=True),
        update={"updated_at": datetime.now(), "updated_by_id": current_user.id},
    )
    session.add(pack_type)
    commit_or_409(session)
    session.refresh(pack_type)
    return pack_type


@router.get("/{id}/usage", response_model=UsagePublic)
def read_pack_type_usage(
    session: SessionDep, _current_user: CurrentUser, id: uuid.UUID
) -> Any:
    return pack_type_usage(session, get_or_404(session, PackType, id, "Pack type"))


@router.post("/{id}/deactivate", response_model=Message, dependencies=WRITE)
def deactivate_pack_type(
    session: SessionDep, current_user: CurrentUser, id: uuid.UUID
) -> Any:
    pack_type = get_or_404(session, PackType, id, "Pack type")
    usage = pack_type_usage(session, pack_type)
    if usage.in_use:
        raise HTTPException(
            status_code=409,
            detail={
                "message": "Pack type is in use",
                "usage": usage.model_dump(mode="json"),
            },
        )
    pack_type.is_active = False
    pack_type.updated_at, pack_type.updated_by_id = datetime.now(), current_user.id
    session.add(pack_type)
    commit_or_409(session)
    return Message(message="Pack type deactivated")


@router.post("/{id}/activate", response_model=Message, dependencies=WRITE)
def activate_pack_type(
    session: SessionDep, current_user: CurrentUser, id: uuid.UUID
) -> Any:
    pack_type = get_or_404(session, PackType, id, "Pack type")
    pack_type.is_active = True
    pack_type.updated_at, pack_type.updated_by_id = datetime.now(), current_user.id
    session.add(pack_type)
    commit_or_409(session)
    return Message(message="Pack type activated")
