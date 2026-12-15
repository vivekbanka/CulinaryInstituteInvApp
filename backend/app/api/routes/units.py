import uuid
from datetime import datetime
from decimal import Decimal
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
    PackPreviewEntry,
    Recipe,
    RecipeIngredient,
    SupplierItem,
    Unit,
    UnitAlias,
    UnitCreate,
    UnitPublic,
    UnitsPublic,
    UnitUpdate,
    UsageEntry,
    UsagePublic,
)
from app.services.packs import recompute_for_unit

router = APIRouter(prefix="/units", tags=["Unit"])
WRITE = [Depends(has_permission("master_data:write"))]


def unit_usage(session: SessionDep, unit: Unit) -> UsagePublic:
    entries: list[UsageEntry] = []
    for item in session.exec(
        select(InventoryItem).where(
            InventoryItem.base_unit_id == unit.id,
            col(InventoryItem.is_active).is_(True),
        )
    ):
        entries.append(
            UsageEntry(
                kind="item", id=item.id, label=f"{item.code} {item.name} (base unit)"
            )
        )
    rows = session.exec(
        select(SupplierItem, InventoryItem)
        .join(InventoryItem, InventoryItem.id == SupplierItem.item_id)
        .where(
            SupplierItem.inner_unit_id == unit.id, col(SupplierItem.is_active).is_(True)
        )
    ).all()
    for si, item in rows:
        entries.append(
            UsageEntry(
                kind="supplier_item", id=si.id, label=f"{item.code} {item.name} (pack)"
            )
        )
    recipes = session.exec(
        select(Recipe)
        .join(RecipeIngredient, col(RecipeIngredient.recipe_id) == Recipe.id)
        .where(
            RecipeIngredient.unit_id == unit.id,
            col(RecipeIngredient.is_active).is_(True),
            col(Recipe.is_active).is_(True),
        )
        .distinct()
    ).all()
    for recipe in recipes:
        entries.append(
            UsageEntry(kind="recipe", id=recipe.id, label=f"{recipe.name} (recipe)")
        )
    aliases = session.exec(
        select(func.count())
        .select_from(UnitAlias)
        .where(UnitAlias.unit_id == unit.id, col(UnitAlias.is_active).is_(True))
    ).one()
    if aliases:
        entries.append(
            UsageEntry(kind="aliases", id=unit.id, label=f"{aliases} alias(es)")
        )
    return UsagePublic(in_use=bool(entries), entries=entries)


def _editable(unit: Unit) -> None:
    if unit.is_system:
        raise HTTPException(
            status_code=409, detail="System base units (g, ml, piece) can't be changed"
        )


@router.get("/", response_model=UnitsPublic)
def read_units(
    session: SessionDep,
    _current_user: CurrentUser,
    skip: int = 0,
    limit: int = 100,
    search: str | None = None,
    dimension: str | None = None,
    include_inactive: bool = False,
    sortBy: str | None = "code",
    sortOrder: str = "asc",
) -> Any:
    query = session.query(Unit)
    if not include_inactive:
        query = query.filter(col(Unit.is_active).is_(True))
    if dimension:
        query = query.filter(Unit.dimension == dimension)
    query = apply_search(query, search, Unit.code, Unit.name)
    query = apply_sorting(query, Unit, sortBy, sortOrder)
    items, count = paginate(query, skip, limit)
    return UnitsPublic(data=items, count=count)


@router.get("/{id}", response_model=UnitPublic)
def read_unit(session: SessionDep, _current_user: CurrentUser, id: uuid.UUID) -> Any:
    return get_or_404(session, Unit, id, "Unit")


@router.post("/", response_model=UnitPublic, dependencies=WRITE)
def create_unit(
    session: SessionDep, current_user: CurrentUser, unit_in: UnitCreate
) -> Any:
    unit = Unit.model_validate(
        unit_in, update={"created_by_id": current_user.id, "is_system": False}
    )
    session.add(unit)
    commit_or_409(session)
    session.refresh(unit)
    return unit


@router.post("/{id}/preview", response_model=list[PackPreviewEntry], dependencies=WRITE)
def preview_unit_change(
    session: SessionDep, _current_user: CurrentUser, id: uuid.UUID, unit_in: UnitUpdate
) -> Any:
    """Supplier items whose pack contents would change if the factor changed."""
    unit = get_or_404(session, Unit, id, "Unit")
    return recompute_for_unit(session, unit, unit_in.factor_to_base, apply=False)


@router.put("/{id}", response_model=UnitPublic, dependencies=WRITE)
def update_unit(
    session: SessionDep, current_user: CurrentUser, id: uuid.UUID, unit_in: UnitUpdate
) -> Any:
    unit = get_or_404(session, Unit, id, "Unit")
    _editable(unit)
    data = unit_in.model_dump(exclude_unset=True)
    new_factor: Decimal | None = data.get("factor_to_base")
    unit.sqlmodel_update(
        data, update={"updated_at": datetime.now(), "updated_by_id": current_user.id}
    )
    session.add(unit)
    if new_factor is not None:
        # Same transaction: packs and the unit change together or not at all.
        recompute_for_unit(session, unit, apply=True)
    commit_or_409(session)
    session.refresh(unit)
    return unit


@router.get("/{id}/usage", response_model=UsagePublic)
def read_unit_usage(
    session: SessionDep, _current_user: CurrentUser, id: uuid.UUID
) -> Any:
    return unit_usage(session, get_or_404(session, Unit, id, "Unit"))


@router.post("/{id}/deactivate", response_model=Message, dependencies=WRITE)
def deactivate_unit(
    session: SessionDep, current_user: CurrentUser, id: uuid.UUID
) -> Any:
    unit = get_or_404(session, Unit, id, "Unit")
    _editable(unit)
    usage = unit_usage(session, unit)
    if usage.in_use:
        raise HTTPException(
            status_code=409,
            detail={
                "message": "Unit is in use",
                "usage": usage.model_dump(mode="json"),
            },
        )
    unit.is_active = False
    unit.updated_at, unit.updated_by_id = datetime.now(), current_user.id
    session.add(unit)
    commit_or_409(session)
    return Message(message="Unit deactivated")


@router.post("/{id}/activate", response_model=Message, dependencies=WRITE)
def activate_unit(session: SessionDep, current_user: CurrentUser, id: uuid.UUID) -> Any:
    unit = get_or_404(session, Unit, id, "Unit")
    unit.is_active = True
    unit.updated_at, unit.updated_by_id = datetime.now(), current_user.id
    session.add(unit)
    commit_or_409(session)
    return Message(message="Unit activated")
