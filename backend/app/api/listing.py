"""Shared helpers for list endpoints: safe sorting and pagination.

Usage in a route:
    query = session.query(Model).filter(Model.is_active == True)
    query = apply_search(query, search, Model.name, Model.code)
    query = apply_sorting(query, Model, sortBy, sortOrder)
    items, count = paginate(query, skip, limit)
"""

from collections.abc import Iterable
from typing import Any

from fastapi import HTTPException
from sqlalchemy import or_
from sqlalchemy.orm import Query

MAX_LIMIT = 500


def sortable_columns(model: Any) -> set[str]:
    """Real table columns of a model. Only these may be used for sorting."""
    return set(model.__table__.columns.keys())


def apply_sorting(
    query: Query,
    model: Any,
    sort_by: str | None,
    sort_order: str | None = "asc",
    allowed: Iterable[str] | None = None,
) -> Query:
    """Order by a column, rejecting anything not in `allowed` (default: the model's columns)."""
    if not sort_by:
        return query
    allowed_set = set(allowed) if allowed is not None else sortable_columns(model)
    if sort_by not in allowed_set:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid sort field '{sort_by}'. Allowed: {', '.join(sorted(allowed_set))}",
        )
    column = model.__table__.columns[sort_by]
    if (sort_order or "asc").lower() == "desc":
        return query.order_by(column.desc())
    return query.order_by(column.asc())


def apply_search(query: Query, search: str | None, *columns: Any) -> Query:
    """Case-insensitive 'contains' match on any of the given columns."""
    if not search or not columns:
        return query
    term = f"%{search}%"
    return query.filter(or_(*(column.ilike(term) for column in columns)))


def paginate(query: Query, skip: int = 0, limit: int = 100) -> tuple[list[Any], int]:
    """Return (page of rows, total count). Negative skip becomes 0; limit is capped at MAX_LIMIT."""
    skip = max(skip, 0)
    limit = min(max(limit, 0), MAX_LIMIT)
    total = query.order_by(None).count()
    return query.offset(skip).limit(limit).all(), total
