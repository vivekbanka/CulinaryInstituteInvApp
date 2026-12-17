"""Course plans (templates): which recipes each week of a course uses.

Everyone can read a plan; Directors edit plans of courses in their programs,
Admin any (same rule as editing the course).
"""

import uuid
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func
from sqlmodel import col, select

from app.api.deps import CurrentUser, SessionDep
from app.api.helpers import commit_or_409, get_or_404
from app.api.permissions import forbidden, has_permission, user_has_permissions
from app.models import (
    CourseOffering,
    CoursePlanPublic,
    CoursePlanRecipe,
    CoursePlanRecipePublic,
    CoursePlanWeekIn,
    Courses,
    Program,
    Recipe,
    User,
)
from app.services.academic import can_manage_program

router = APIRouter(prefix="/courses", tags=["CoursePlan"])
WRITE = [Depends(has_permission("academic:write"))]
MAX_WEEK = 52


def _can_edit(session: SessionDep, user: User, course: Courses) -> bool:
    return user_has_permissions(
        session, user, ["academic:write"]
    ) and can_manage_program(session, user, course.program_id)


def _plan(session: SessionDep, user: User, course: Courses) -> CoursePlanPublic:
    rows = session.exec(
        select(CoursePlanRecipe, Recipe)
        .join(Recipe, col(Recipe.id) == CoursePlanRecipe.recipe_id)
        .where(
            CoursePlanRecipe.course_id == course.course_id,
            col(CoursePlanRecipe.is_active).is_(True),
        )
        .order_by(
            col(CoursePlanRecipe.week_no),
            col(CoursePlanRecipe.sort_order),
            col(Recipe.name),
        )
    ).all()
    longest: int | None = session.exec(
        select(func.max(CourseOffering.end_week - CourseOffering.start_week + 1)).where(
            CourseOffering.course_id == course.course_id,
            col(CourseOffering.is_active).is_(True),
        )
    ).one()
    program = session.get(Program, course.program_id) if course.program_id else None
    return CoursePlanPublic(
        course_id=course.course_id,
        course_name=course.course_name,
        level=course.level,
        program_id=course.program_id,
        program_name=program.name if program else None,
        weeks=max([1, longest or 0, *(p.week_no for p, _ in rows)]),
        can_edit=_can_edit(session, user, course),
        recipes=[
            CoursePlanRecipePublic(
                id=p.id,
                week_no=p.week_no,
                recipe_id=r.id,
                recipe_name=r.name,
                recipe_is_active=r.is_active,
                sort_order=p.sort_order,
            )
            for p, r in rows
        ],
    )


@router.get("/{id}/plan", response_model=CoursePlanPublic)
def read_course_plan(
    session: SessionDep, current_user: CurrentUser, id: uuid.UUID
) -> Any:
    course = get_or_404(session, Courses, id, "Course")
    return _plan(session, current_user, course)


@router.put("/{id}/plan/{week_no}", response_model=CoursePlanPublic, dependencies=WRITE)
def set_course_plan_week(
    session: SessionDep,
    current_user: CurrentUser,
    id: uuid.UUID,
    week_no: int,
    body: CoursePlanWeekIn,
) -> Any:
    """Replace the recipes planned for one course week (in the given order)."""
    course = get_or_404(session, Courses, id, "Course")
    if not can_manage_program(session, current_user, course.program_id):
        raise forbidden()
    if not 1 <= week_no <= MAX_WEEK:
        raise HTTPException(status_code=400, detail=f"Week must be 1–{MAX_WEEK}")
    wanted = list(dict.fromkeys(body.recipe_ids))  # dedupe, keep order
    if wanted:
        found = set(
            session.exec(
                select(Recipe.id).where(
                    col(Recipe.id).in_(wanted), col(Recipe.is_active).is_(True)
                )
            ).all()
        )
        if len(found) != len(wanted):
            raise HTTPException(status_code=400, detail="Recipe not found or inactive")
    now = datetime.now()
    existing = {
        p.recipe_id: p
        for p in session.exec(
            select(CoursePlanRecipe).where(
                CoursePlanRecipe.course_id == course.course_id,
                CoursePlanRecipe.week_no == week_no,
                col(CoursePlanRecipe.is_active).is_(True),
            )
        ).all()
    }
    for recipe_id, row in existing.items():
        if recipe_id not in wanted:
            row.is_active = False
            row.updated_at, row.updated_by_id = now, current_user.id
            session.add(row)
    session.flush()  # free the unique index before re-adding
    for order, recipe_id in enumerate(wanted):
        kept = existing.get(recipe_id)
        if kept is None:
            session.add(
                CoursePlanRecipe(
                    course_id=course.course_id,
                    week_no=week_no,
                    recipe_id=recipe_id,
                    sort_order=order,
                    created_by_id=current_user.id,
                )
            )
        elif kept.sort_order != order:
            kept.sort_order = order
            kept.updated_at, kept.updated_by_id = now, current_user.id
            session.add(kept)
    commit_or_409(session)
    return _plan(session, current_user, course)
