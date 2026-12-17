"""Course plans: the recipes taught in each week of a course.

Plan weeks count from the offering's start week (course week 1 = start_week), so
one plan fits every offering of the course. New order requests are pre-filled
with the week's planned recipes at the offering's student count.
"""

import uuid

from sqlmodel import Session, col, select

from app.models import (
    CourseOffering,
    CoursePlanRecipe,
    Courses,
    FromPlansResult,
    OrderRequest,
    OrderRequestRecipe,
    Recipe,
)
from app.services.orders import (
    EDITABLE,
    OrderError,
    active_request_recipes,
    ensure_editable,
    recalculate,
    submit,
    week_requests,
)


def course_week(offering: CourseOffering, week_no: int) -> int:
    return week_no - offering.start_week + 1


def planned_recipe_ids(
    session: Session, course_id: uuid.UUID, week: int
) -> list[uuid.UUID]:
    """Active recipes planned for the course week, in plan order."""
    return list(
        session.exec(
            select(CoursePlanRecipe.recipe_id)
            .join(Recipe, col(Recipe.id) == CoursePlanRecipe.recipe_id)
            .where(
                CoursePlanRecipe.course_id == course_id,
                CoursePlanRecipe.week_no == week,
                col(CoursePlanRecipe.is_active).is_(True),
                col(Recipe.is_active).is_(True),
            )
            .order_by(col(CoursePlanRecipe.sort_order), col(Recipe.name))
        ).all()
    )


def apply_plan(
    session: Session,
    request: OrderRequest,
    offering: CourseOffering,
    user_id: uuid.UUID,
) -> int:
    """Add the planned recipes the request doesn't have yet; returns how many.

    Raises OrderError if the request can't be changed. Caller commits.
    """
    ensure_editable(request)
    have = {rr.recipe_id for rr in active_request_recipes(session, request.id)}
    planned = planned_recipe_ids(
        session, offering.course_id, course_week(offering, request.week_no)
    )
    added = 0
    for recipe_id in planned:
        if recipe_id in have:
            continue
        session.add(
            OrderRequestRecipe(
                request_id=request.id,
                recipe_id=recipe_id,
                student_count=offering.student_count,
                created_by_id=user_id,
            )
        )
        added += 1
    if added:
        session.flush()
        recalculate(session, request, user_id)
    return added


def requests_from_plans(
    session: Session,
    program_id: uuid.UUID,
    semester_id: uuid.UUID,
    week_no: int,
    user_id: uuid.UUID,
) -> FromPlansResult:
    """Create and submit a plan-based request for every offering of the program
    that runs that week and has no request yet. Existing requests (including
    faculty drafts) are left alone. Each offering is its own savepoint, so one
    bad recipe doesn't stop the others. Caller checks permission and commits."""
    offerings = session.exec(
        select(CourseOffering, Courses)
        .join(Courses, col(Courses.course_id) == CourseOffering.course_id)
        .where(
            Courses.program_id == program_id,
            CourseOffering.semester_id == semester_id,
            col(CourseOffering.is_active).is_(True),
            CourseOffering.start_week <= week_no,
            CourseOffering.end_week >= week_no,
        )
        .order_by(col(Courses.level), col(Courses.course_name))
    ).all()
    existing = {
        r.offering_id: r
        for r, _, _ in week_requests(session, program_id, semester_id, week_no)
    }
    result = FromPlansResult()
    for offering, course in offerings:
        name = course.course_name
        request = existing.get(offering.id)
        if request is not None:
            (
                result.drafts_left if request.status in EDITABLE else result.already
            ).append(name)
            continue
        if not planned_recipe_ids(
            session, course.course_id, course_week(offering, week_no)
        ):
            result.no_plan.append(name)
            continue
        try:
            with session.begin_nested():
                request = OrderRequest(
                    offering_id=offering.id, week_no=week_no, created_by_id=user_id
                )
                session.add(request)
                session.flush()
                apply_plan(session, request, offering, user_id)
                submit(session, request, user_id)
            result.created.append(name)
        except OrderError as exc:
            result.errors.append(f"{name}: {exc}")
    return result
