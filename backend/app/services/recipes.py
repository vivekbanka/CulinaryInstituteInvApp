"""Recipe quantities: per-student ingredient amounts converted to base units.

`recipe_totals` is what an order request will use (Phase 4): Σ qty_per_student ×
students over one or several recipes, in each item's base unit, merged by item.
"""

import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal

from sqlmodel import Session, col, select

from app.models import (
    InventoryItem,
    PackType,
    Recipe,
    RecipeIngredient,
    SupplierItem,
    Unit,
)
from app.services.units import UnitConversionError, describe_pack, to_base


class RecipeError(ValueError):
    pass


def active_ingredients(
    session: Session, recipe_ids: Iterable[uuid.UUID]
) -> list[RecipeIngredient]:
    ids = set(recipe_ids)
    if not ids:
        return []
    return list(
        session.exec(
            select(RecipeIngredient)
            .where(
                col(RecipeIngredient.recipe_id).in_(ids),
                col(RecipeIngredient.is_active).is_(True),
            )
            .order_by(
                col(RecipeIngredient.sort_order), col(RecipeIngredient.created_at)
            )
        ).all()
    )


def ingredient_base_qty(
    qty: Decimal, unit: Unit, item: InventoryItem, base_unit: Unit
) -> Decimal:
    """Per-student quantity in the item's base unit. Raises UnitConversionError."""
    return to_base(qty, unit, base_unit.dimension, item.density_g_per_ml)


def check_ingredient(
    session: Session, item_id: uuid.UUID, unit_id: uuid.UUID, qty: Decimal
) -> None:
    """Validate a grid row before saving: active item and unit, convertible."""
    item = session.get(InventoryItem, item_id)
    if item is None or not item.is_active:
        raise RecipeError("Ingredient item not found or inactive")
    unit = session.get(Unit, unit_id)
    if unit is None or not unit.is_active:
        raise RecipeError(f"Unit not found or inactive for {item.name}")
    base = session.get(Unit, item.base_unit_id)
    if base is None:
        raise RecipeError(f"{item.name} has no base unit")
    try:
        ingredient_base_qty(qty, unit, item, base)
    except UnitConversionError as exc:
        raise RecipeError(f"{item.name}: {exc}") from exc


@dataclass
class TotalLine:
    item: InventoryItem
    base_unit: Unit
    qty_base_per_student: Decimal  # summed over the recipe's lines for this item
    total_base: Decimal


def recipe_totals(
    session: Session, recipes: Iterable[tuple[uuid.UUID, int]]
) -> list[TotalLine]:
    """Σ qty_per_student × students per item, in base units.

    `recipes` is (recipe_id, students) pairs; a recipe may appear more than once.
    Lines whose unit can't convert raise RecipeError: the grid blocks those on
    save, so this only happens if an item's base unit changed afterwards.
    """
    pairs = [(rid, int(n)) for rid, n in recipes]
    if any(n < 0 for _, n in pairs):
        raise RecipeError("Students can't be negative")
    lines = active_ingredients(session, {rid for rid, _ in pairs})
    by_recipe: dict[uuid.UUID, list[RecipeIngredient]] = {}
    for line in lines:
        by_recipe.setdefault(line.recipe_id, []).append(line)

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

    result: dict[uuid.UUID, TotalLine] = {}
    for recipe_id, students in pairs:
        for line in by_recipe.get(recipe_id, []):
            item = items[line.item_id]
            base = units[item.base_unit_id]
            try:
                per = ingredient_base_qty(
                    line.qty_per_student, units[line.unit_id], item, base
                )
            except UnitConversionError as exc:
                raise RecipeError(f"{item.name}: {exc}") from exc
            entry = result.get(item.id)
            if entry is None:
                entry = result[item.id] = TotalLine(
                    item=item,
                    base_unit=base,
                    qty_base_per_student=Decimal(0),
                    total_base=Decimal(0),
                )
            entry.qty_base_per_student += per
            entry.total_base += per * students
    return sorted(result.values(), key=lambda t: t.item.name.lower())


def primary_packs(
    session: Session, item_ids: Iterable[uuid.UUID]
) -> dict[uuid.UUID, tuple[SupplierItem, str]]:
    """Active priority-1 supplier item per item, with its display label."""
    ids = set(item_ids)
    if not ids:
        return {}
    rows = session.exec(
        select(SupplierItem, PackType, Unit)
        .join(PackType, col(PackType.id) == SupplierItem.pack_type_id)
        .join(Unit, col(Unit.id) == SupplierItem.inner_unit_id)
        .where(
            col(SupplierItem.item_id).in_(ids),
            SupplierItem.priority == 1,
            col(SupplierItem.is_active).is_(True),
        )
    ).all()
    return {
        si.item_id: (
            si,
            si.pack_label
            or describe_pack(si.inner_count, si.inner_qty, unit.code, pack.code),
        )
        for si, pack, unit in rows
    }


def duplicate_recipe(
    session: Session,
    source: Recipe,
    owner_id: uuid.UUID,
    name: str | None,
    program_id: uuid.UUID | None,
) -> Recipe:
    """New recipe owned by `owner_id` with the source's active ingredients. Caller commits."""
    recipe = Recipe(
        name=name or f"Copy of {source.name}"[:255],
        description=source.description,
        program_id=program_id,
        owner_id=owner_id,
        copied_from_id=source.id,
        created_by_id=owner_id,
    )
    session.add(recipe)
    session.flush()
    for line in active_ingredients(session, [source.id]):
        session.add(
            RecipeIngredient(
                recipe_id=recipe.id,
                item_id=line.item_id,
                qty_per_student=line.qty_per_student,
                unit_id=line.unit_id,
                note=line.note,
                sort_order=line.sort_order,
                created_by_id=owner_id,
            )
        )
    return recipe
