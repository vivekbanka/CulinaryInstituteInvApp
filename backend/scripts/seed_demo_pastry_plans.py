"""Weekly plans for the two Pastry demo courses, from the imported Pastry recipes.
Then dry-runs every planned week (builds the request and rolls it back).

Demo data, step 2 of 3 (seed_demo_academic → seed_demo_pastry_plans → seed_demo_culinary). Needs the imported recipe library.
Insert-only: plan rows that already exist are skipped.
Run from backend/: `PYTHONPATH=. uv run python scripts/seed_demo_pastry_plans.py`. Uses the database in .env (POSTGRES_DB).
"""

from sqlmodel import Session, col, select

from app.core.db import engine
from app.models import (
    CourseOffering,
    CoursePlanRecipe,
    Courses,
    OrderRequest,
    Recipe,
    User,
)
from app.services.course_plans import apply_plan
from app.services.orders import OrderError, active_request_lines

PLANS = {
    "Pastry Fundamentals": [
        ["Pie Dough", "Apple Tart"],
        ["Sweet Dough", "Almond Cream"],
        ["Pastry Cream", "Chou Paste"],
        ["Chantilly Cream", "Paris Brest Cream"],
        ["French Meringue", "Italian Meringue"],
        ["Genoise", "Butter Cream"],
        ["Vanilla Sauce", "Floating Island"],
        ["Vanilla Cream Brulee", "Panna Cotta"],
        ["Chocolate Chips Cookies", "Oatmeal Cookies"],
        ["Madeleine", "Financier"],
        ["Muffins + Crumble", "Banana Bread"],
        ["Chocolate Mousse", "Chocolate Ganache"],
        ["Puff Pastry", "Apple Turnovers"],
        ["Lemon Cream", "Pecan Pie"],
        ["Carrot Cake", "Cream Cheese Frosting"],
    ],
    "Breads and Viennoiserie": [
        ["Bread Dough Hand Mix", "Bread Low Mix"],
        ["Natural Starter", "Bread On Natural Starter"],
        ["Ciabatta", "Viennese Baguette"],
        ["Pain De Mie", "Honey Whole Wheat Bread"],
        ["Brioche Dough", "Boule De Berlin"],
        ["Croissant Dough + Chocolate Bar", "Almond Croissant"],
        ["Danish Dough", "Fresh Fruit Feuillete (Danish (2))"],
        ["Country Bread + Walnut Country Bread", "Rye Bread On Natural Starter"],
    ],
}
with Session(engine) as s:
    admin = s.exec(select(User).where(User.is_superuser)).first()
    for course_name, weeks in PLANS.items():
        course = s.exec(select(Courses).where(Courses.course_name == course_name)).one()
        for week, names in enumerate(weeks, start=1):
            for order, name in enumerate(names):
                recipe = s.exec(
                    select(Recipe).where(
                        Recipe.name == name, col(Recipe.is_active).is_(True)
                    )
                ).one()
                exists = s.exec(
                    select(CoursePlanRecipe).where(
                        CoursePlanRecipe.course_id == course.course_id,
                        CoursePlanRecipe.week_no == week,
                        CoursePlanRecipe.recipe_id == recipe.id,
                        col(CoursePlanRecipe.is_active).is_(True),
                    )
                ).first()
                if not exists:
                    s.add(
                        CoursePlanRecipe(
                            course_id=course.course_id,
                            week_no=week,
                            recipe_id=recipe.id,
                            sort_order=order,
                            created_by_id=admin.id,
                        )
                    )
    s.commit()
    print("plans saved")
    # Dry run: open each planned week's request in a transaction that is rolled back.
    for course_name, weeks in PLANS.items():
        course = s.exec(select(Courses).where(Courses.course_name == course_name)).one()
        off = s.exec(
            select(CourseOffering).where(
                CourseOffering.course_id == course.course_id,
                col(CourseOffering.is_active).is_(True),
            )
        ).one()
        for week in range(1, len(weeks) + 1):
            for old in s.exec(
                select(OrderRequest).where(
                    OrderRequest.offering_id == off.id,
                    OrderRequest.week_no == off.start_week + week - 1,
                    col(OrderRequest.is_active).is_(True),
                )
            ):
                old.is_active = False
                s.add(old)
            s.flush()
            req = OrderRequest(
                offering_id=off.id,
                week_no=off.start_week + week - 1,
                created_by_id=admin.id,
            )
            s.add(req)
            s.flush()
            try:
                n = apply_plan(s, req, off, admin.id)
                print(
                    f"{course_name} wk{week}: {n} recipes, {len(active_request_lines(s, [req.id]))} lines"
                )
            except OrderError as e:
                print(f"{course_name} wk{week}: ERROR {e}")
            s.rollback()
