"""Recipe library (Phase 3).

Everyone with `recipes:read` sees every recipe. Authors need `recipes:write_own`
and may change only recipes they own; `recipes:write_any` (Director, Admin)
changes any recipe. Removing an ingredient or a recipe is a soft delete.
"""

import uuid
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func
from sqlmodel import col, select

from app.api.deps import CurrentUser, SessionDep
from app.api.helpers import commit_or_409, get_or_404
from app.api.listing import apply_search, apply_sorting, paginate
from app.api.permissions import (
    forbidden,
    get_user_permissions,
    has_any_permission,
    has_permission,
)
from app.models import (
    InventoryItem,
    Message,
    Program,
    Recipe,
    RecipeCopy,
    RecipeCreate,
    RecipeDetailPublic,
    RecipeIngredient,
    RecipeIngredientPublic,
    RecipeIngredientsUpdate,
    RecipePublic,
    RecipesPublic,
    RecipeTotalLine,
    RecipeTotalsPublic,
    RecipeUpdate,
    Unit,
    User,
)
from app.services.academic import people
from app.services.recipes import (
    RecipeError,
    active_ingredients,
    check_ingredient,
    duplicate_recipe,
    ingredient_base_qty,
    primary_packs,
    recipe_totals,
)
from app.services.units import UnitConversionError, packs_needed

router = APIRouter(prefix="/recipes", tags=["Recipe"])
READ = [Depends(has_permission("recipes:read"))]
AUTHOR = [Depends(has_any_permission(["recipes:write_own", "recipes:write_any"]))]
SORTABLE = ["name", "created_at", "updated_at"]


# --- helpers -------------------------------------------------------------------
def _can_edit(user: User, perms: set[str], recipe: Recipe) -> bool:
    if user.is_superuser or "recipes:write_any" in perms:
        return True
    return "recipes:write_own" in perms and recipe.owner_id == user.id


def _editable(session: SessionDep, user: User, recipe_id: uuid.UUID) -> Recipe:
    recipe = get_or_404(session, Recipe, recipe_id, "Recipe")
    if not _can_edit(user, get_user_permissions(session, user), recipe):
        raise forbidden()
    return recipe


def _check_program(session: SessionDep, program_id: uuid.UUID | None) -> None:
    if program_id is None:
        return
    program = session.get(Program, program_id)
    if program is None or not program.is_active:
        raise HTTPException(status_code=400, detail="Program not found or inactive")


def _publics(
    session: SessionDep, user: User, recipes: list[Recipe]
) -> list[RecipePublic]:
    ids = [r.id for r in recipes]
    counts: dict[uuid.UUID, int] = {}
    if ids:
        counts = dict(
            session.exec(
                select(RecipeIngredient.recipe_id, func.count())
                .where(
                    col(RecipeIngredient.recipe_id).in_(ids),
                    col(RecipeIngredient.is_active).is_(True),
                )
                .group_by(col(RecipeIngredient.recipe_id))
            ).all()
        )
    program_ids = {r.program_id for r in recipes if r.program_id}
    programs = (
        {
            p.id: p.name
            for p in session.exec(
                select(Program).where(col(Program.id).in_(program_ids))
            ).all()
        }
        if program_ids
        else {}
    )
    owners = people(session, [r.owner_id for r in recipes])
    perms = get_user_permissions(session, user)
    return [
        RecipePublic.model_validate(
            r,
            update={
                "owner": owners.get(r.owner_id),
                "program_name": programs.get(r.program_id) if r.program_id else None,
                "ingredient_count": counts.get(r.id, 0),
                "can_edit": _can_edit(user, perms, r),
            },
        )
        for r in recipes
    ]


def _detail(session: SessionDep, user: User, recipe: Recipe) -> RecipeDetailPublic:
    base = _publics(session, user, [recipe])[0]
    lines = active_ingredients(session, [recipe.id])
    units = {u.id: u for u in session.exec(select(Unit)).all()}
    item_ids = {line.item_id for line in lines}
    items = (
        {
            i.id: i
            for i in session.exec(
                select(InventoryItem).where(col(InventoryItem.id).in_(item_ids))
            ).all()
        }
        if item_ids
        else {}
    )
    out: list[RecipeIngredientPublic] = []
    for line in lines:
        item = items[line.item_id]
        base_unit = units[item.base_unit_id]
        try:
            qty_base: Any = ingredient_base_qty(
                line.qty_per_student, units[line.unit_id], item, base_unit
            )
        except UnitConversionError:
            qty_base = None
        out.append(
            RecipeIngredientPublic.model_validate(
                line,
                update={
                    "item_code": item.code,
                    "item_name": item.name,
                    "item_is_active": item.is_active,
                    "unit_code": units[line.unit_id].code,
                    "base_unit_code": base_unit.code,
                    "qty_base_per_student": qty_base,
                },
            )
        )
    return RecipeDetailPublic.model_validate(
        base.model_dump(), update={"ingredients": out}
    )


def _touch(recipe: Recipe, user: User) -> None:
    recipe.updated_at, recipe.updated_by_id = datetime.now(), user.id


# --- recipes ---------------------------------------------------------------------
@router.get("/", response_model=RecipesPublic, dependencies=READ)
def read_recipes(
    session: SessionDep,
    current_user: CurrentUser,
    skip: int = 0,
    limit: int = 100,
    search: str | None = None,
    program_id: uuid.UUID | None = None,
    mine: bool = False,
    include_inactive: bool = False,
    sortBy: str | None = "name",
    sortOrder: str = "asc",
) -> Any:
    query = session.query(Recipe)
    if not include_inactive:
        query = query.filter(col(Recipe.is_active).is_(True))
    if program_id:
        query = query.filter(col(Recipe.program_id) == program_id)
    if mine:
        query = query.filter(col(Recipe.owner_id) == current_user.id)
    query = apply_search(query, search, Recipe.name, Recipe.description)
    query = apply_sorting(query, Recipe, sortBy, sortOrder, allowed=SORTABLE)
    rows, count = paginate(query, skip, limit)
    return RecipesPublic(data=_publics(session, current_user, rows), count=count)


@router.get("/{id}", response_model=RecipeDetailPublic, dependencies=READ)
def read_recipe(session: SessionDep, current_user: CurrentUser, id: uuid.UUID) -> Any:
    return _detail(session, current_user, get_or_404(session, Recipe, id, "Recipe"))


@router.post("/", response_model=RecipeDetailPublic, dependencies=AUTHOR)
def create_recipe(
    session: SessionDep, current_user: CurrentUser, recipe_in: RecipeCreate
) -> Any:
    _check_program(session, recipe_in.program_id)
    recipe = Recipe.model_validate(
        recipe_in,
        update={"owner_id": current_user.id, "created_by_id": current_user.id},
    )
    session.add(recipe)
    commit_or_409(session)
    session.refresh(recipe)
    return _detail(session, current_user, recipe)


@router.put("/{id}", response_model=RecipeDetailPublic)
def update_recipe(
    session: SessionDep,
    current_user: CurrentUser,
    id: uuid.UUID,
    recipe_in: RecipeUpdate,
) -> Any:
    recipe = _editable(session, current_user, id)
    data = recipe_in.model_dump(exclude_unset=True)
    if data.get("program_id"):
        _check_program(session, data["program_id"])
    recipe.sqlmodel_update(data)
    _touch(recipe, current_user)
    session.add(recipe)
    commit_or_409(session)
    session.refresh(recipe)
    return _detail(session, current_user, recipe)


@router.post("/{id}/copy", response_model=RecipeDetailPublic, dependencies=AUTHOR)
def copy_recipe(
    session: SessionDep, current_user: CurrentUser, id: uuid.UUID, body: RecipeCopy
) -> Any:
    """Anyone who can author recipes may copy any recipe; the copy is theirs."""
    source = get_or_404(session, Recipe, id, "Recipe")
    # Program left out: keep the source's. Sent as null: no program.
    program_id = (
        body.program_id if "program_id" in body.model_fields_set else source.program_id
    )
    if program_id != source.program_id:
        _check_program(session, program_id)
    recipe = duplicate_recipe(session, source, current_user.id, body.name, program_id)
    commit_or_409(session)
    session.refresh(recipe)
    return _detail(session, current_user, recipe)


@router.post("/{id}/deactivate", response_model=Message)
def deactivate_recipe(
    session: SessionDep, current_user: CurrentUser, id: uuid.UUID
) -> Any:
    recipe = _editable(session, current_user, id)
    recipe.is_active = False
    _touch(recipe, current_user)
    session.add(recipe)
    commit_or_409(session)
    return Message(message="Recipe deactivated")


@router.post("/{id}/activate", response_model=Message)
def activate_recipe(
    session: SessionDep, current_user: CurrentUser, id: uuid.UUID
) -> Any:
    recipe = _editable(session, current_user, id)
    recipe.is_active = True
    _touch(recipe, current_user)
    session.add(recipe)
    commit_or_409(session)
    return Message(message="Recipe activated")


# --- ingredients -----------------------------------------------------------------
@router.put("/{id}/ingredients", response_model=RecipeDetailPublic)
def replace_ingredients(
    session: SessionDep,
    current_user: CurrentUser,
    id: uuid.UUID,
    body: RecipeIngredientsUpdate,
) -> Any:
    """Save the whole ingredient grid in one transaction.

    Rows with an `id` update that line, rows without one are added, and active
    lines missing from the list are deactivated (kept for history). Row order
    becomes `sort_order`.
    """
    recipe = _editable(session, current_user, id)
    if not recipe.is_active:
        raise HTTPException(status_code=400, detail="Activate the recipe first")
    existing = {line.id: line for line in active_ingredients(session, [recipe.id])}
    seen: set[uuid.UUID] = set()
    now = datetime.now()
    for index, row in enumerate(body.ingredients):
        try:
            check_ingredient(session, row.item_id, row.unit_id, row.qty_per_student)
        except RecipeError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        fields = {
            "item_id": row.item_id,
            "qty_per_student": row.qty_per_student,
            "unit_id": row.unit_id,
            "note": (row.note or "").strip() or None,
            "sort_order": index,
        }
        if row.id is None:
            session.add(
                RecipeIngredient(
                    recipe_id=recipe.id, created_by_id=current_user.id, **fields
                )
            )
            continue
        line = existing.get(row.id)
        if line is None or row.id in seen:
            raise HTTPException(
                status_code=400, detail="Ingredient line not found in this recipe"
            )
        seen.add(row.id)
        if any(getattr(line, k) != v for k, v in fields.items()):
            line.sqlmodel_update(fields)
            line.updated_at, line.updated_by_id = now, current_user.id
            session.add(line)
    for line_id, line in existing.items():
        if line_id not in seen:
            line.is_active = False
            line.updated_at, line.updated_by_id = now, current_user.id
            session.add(line)
    _touch(recipe, current_user)
    session.add(recipe)
    commit_or_409(session)
    session.refresh(recipe)
    return _detail(session, current_user, recipe)


@router.get("/{id}/totals", response_model=RecipeTotalsPublic, dependencies=READ)
def read_recipe_totals(
    session: SessionDep,
    _current_user: CurrentUser,
    id: uuid.UUID,
    students: int = Query(default=1, ge=0, le=10000),
) -> Any:
    """What the recipe needs for N students, per item in base units, with the
    priority-1 pack and packs to order (no stock or prices: a preview only)."""
    recipe = get_or_404(session, Recipe, id, "Recipe")
    try:
        totals = recipe_totals(session, [(recipe.id, students)])
    except RecipeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    packs = primary_packs(session, [t.item.id for t in totals])
    lines = []
    for t in totals:
        si, label = packs.get(t.item.id, (None, None))
        lines.append(
            RecipeTotalLine(
                item_id=t.item.id,
                item_code=t.item.code,
                item_name=t.item.name,
                item_is_active=t.item.is_active,
                base_unit_code=t.base_unit.code,
                qty_base_per_student=t.qty_base_per_student,
                total_base=t.total_base,
                pack_label=label,
                pack_qty_base=si.pack_qty_base if si else None,
                packs=packs_needed(
                    t.total_base,
                    si.pack_qty_base,
                    si.min_order_packs,
                    si.order_increment,
                )
                if si
                else None,
            )
        )
    return RecipeTotalsPublic(recipe_id=recipe.id, students=students, lines=lines)
