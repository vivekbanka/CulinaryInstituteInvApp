"""Academic scope and item level rules (Phase 2).

Scope (docs/brain/roles.md):
- `academic:all` (Admin) or superuser: every program and offering.
- Directors: programs they direct (`program_directors`) and their offerings.
- Faculty: offerings they're assigned to (`offering_faculty`).
Routes must filter with these helpers, not just hide things in the UI.
"""

import uuid
from collections.abc import Iterable
from datetime import datetime

from sqlalchemy import or_
from sqlalchemy.orm import Query
from sqlmodel import Session, col, select

from app.api.permissions import user_has_permissions
from app.models import (
    CourseOffering,
    Courses,
    ItemLevelRule,
    OfferingFaculty,
    PersonRef,
    ProgramDirector,
    Roles,
    User,
    UserRole,
)

ALL_SCOPE = "academic:all"


def sees_all_programs(session: Session, user: User) -> bool:
    return user_has_permissions(session, user, [ALL_SCOPE])


def directed_program_ids(session: Session, user: User) -> set[uuid.UUID]:
    return set(
        session.exec(
            select(ProgramDirector.program_id).where(
                ProgramDirector.user_id == user.id,
                col(ProgramDirector.is_active).is_(True),
            )
        ).all()
    )


def can_manage_program(
    session: Session, user: User, program_id: uuid.UUID | None
) -> bool:
    """Write access to courses/offerings of a program (caller checks `academic:write`)."""
    if sees_all_programs(session, user):
        return True
    return program_id is not None and program_id in directed_program_ids(session, user)


def scope_offerings(session: Session, user: User, query: Query) -> Query:
    """Limit a query on CourseOffering (already joined to Courses) to what the user may see."""
    if sees_all_programs(session, user):
        return query
    programs = directed_program_ids(session, user)
    assigned = select(OfferingFaculty.offering_id).where(
        OfferingFaculty.user_id == user.id, col(OfferingFaculty.is_active).is_(True)
    )
    conditions = [col(CourseOffering.id).in_(assigned)]
    if programs:
        conditions.append(col(Courses.program_id).in_(programs))
    return query.filter(or_(*conditions))


def users_with_role(session: Session, role_name: str) -> list[PersonRef]:
    rows = session.exec(
        select(User)
        .join(UserRole, col(UserRole.user_id) == User.id)
        .join(Roles, col(Roles.role_id) == UserRole.role_id)
        .where(
            Roles.role_name == role_name,
            col(Roles.role_is_active).is_(True),
            col(UserRole.is_active).is_(True),
            col(User.is_active).is_(True),
        )
        .distinct()
        .order_by(User.full_name, User.email)
    ).all()
    return [PersonRef(user_id=u.id, full_name=u.full_name, email=u.email) for u in rows]


def user_has_role(session: Session, user_id: uuid.UUID, role_name: str) -> bool:
    return any(p.user_id == user_id for p in users_with_role(session, role_name))


def people(
    session: Session, user_ids: Iterable[uuid.UUID]
) -> dict[uuid.UUID, PersonRef]:
    ids = set(user_ids)
    if not ids:
        return {}
    rows = session.exec(select(User).where(col(User.id).in_(ids))).all()
    return {
        u.id: PersonRef(user_id=u.id, full_name=u.full_name, email=u.email)
        for u in rows
    }


# --- Item level rules ---------------------------------------------------------------
def item_levels(
    session: Session, item_ids: Iterable[uuid.UUID]
) -> dict[uuid.UUID, list[int]]:
    ids = set(item_ids)
    result: dict[uuid.UUID, list[int]] = {i: [] for i in ids}
    if not ids:
        return result
    rows = session.exec(
        select(ItemLevelRule.item_id, ItemLevelRule.level)
        .where(
            col(ItemLevelRule.item_id).in_(ids), col(ItemLevelRule.is_active).is_(True)
        )
        .order_by(ItemLevelRule.level)
    ).all()
    for item_id, level in rows:
        result[item_id].append(level)
    return result


def item_allowed_for_level(
    session: Session, item_id: uuid.UUID, level: int | None
) -> bool:
    """No active rules = allowed at every level. A course without a level passes."""
    levels = item_levels(session, [item_id])[item_id]
    return not levels or level is None or level in levels


def set_item_levels(
    session: Session, item_id: uuid.UUID, levels: list[int], user_id: uuid.UUID
) -> None:
    """Replace the item's allowed levels. Rows are deactivated, never deleted. Caller commits."""
    wanted = set(levels)
    existing = {
        r.level: r
        for r in session.exec(
            select(ItemLevelRule).where(ItemLevelRule.item_id == item_id)
        )
    }
    now = datetime.now()
    for level, rule in existing.items():
        active = level in wanted
        if rule.is_active != active:
            rule.is_active, rule.updated_at, rule.updated_by_id = active, now, user_id
            session.add(rule)
    for level in wanted - existing.keys():
        session.add(ItemLevelRule(item_id=item_id, level=level, created_by_id=user_id))
