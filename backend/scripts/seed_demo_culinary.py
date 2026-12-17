"""36 demo Culinary recipes (quantity per student in each item's stock unit) and
weekly plans for the three Culinary demo courses. Checks every ingredient against
the course level rules, then dry-runs every planned week (rolled back).

Quantities are illustrative, not from the Cuisine workbook. Dairy, eggs, flour,
salt, sugar, garlic, rice and semolina use the gram-based Pastry catalog items,
because the Culinary ones are stocked by the case.

Demo data, step 3 of 3 (seed_demo_academic → seed_demo_pastry_plans → seed_demo_culinary). Needs the imported item catalog.
Insert-only: recipes and plan rows that already exist are skipped.
Run from backend/: `PYTHONPATH=. uv run python scripts/seed_demo_culinary.py`. Uses the database in .env (POSTGRES_DB). Add `--check` to only
check item codes and level rules, without saving.
"""

import sys
from decimal import Decimal

from sqlmodel import Session, col, select

from app.core.db import engine
from app.models import (
    CourseOffering,
    CoursePlanRecipe,
    Courses,
    InventoryItem,
    OrderRequest,
    Program,
    Recipe,
    RecipeIngredient,
    User,
)
from app.services.academic import item_allowed_for_level
from app.services.course_plans import apply_plan
from app.services.orders import OrderError, active_request_lines

BUTTER, FLOUR, MILK, CREAM, EGGS, SALT, SUGAR = (
    "PAS-0001",
    "PAS-0033",
    "PAS-0004",
    "PAS-0002",
    "PAS-0003",
    "PAS-0297",
    "PAS-0022",
)
GARLIC, RICE, SEMOLINA = "PAS-0062", "PAS-0208", "PAS-0119"
CARROT, ONION, CELERY, BAY, PEPPERCORN, PARSLEY = (
    "CUL-0110",
    "CUL-0183",
    "CUL-0115",
    "CUL-0094",
    "CUL-0401",
    "CUL-0188",
)
OLIVE_OIL, VEG_OIL, LEMON, SHALLOT, TOMATO_CAN, TOMATO_PASTE = (
    "CUL-0271",
    "CUL-0272",
    "CUL-0164",
    "CUL-0216",
    "CUL-0279",
    "CUL-0278",
)

R = {  # name: [(item code, qty per student, note)]
    # --- Culinary Foundations I ---
    "Knife Skills: Mirepoix and Brunoise": [
        (CARROT, 300, None),
        (ONION, 300, None),
        (CELERY, "0.1", "head"),
        ("CUL-0244", 200, "zucchini"),
        ("CUL-0202", 150, "red bell pepper"),
        ("CUL-0212", 300, "russet potatoes"),
    ],
    "Brown Veal Stock": [
        ("CUL-0023", 1000, "veal bones"),
        (CARROT, 100, None),
        (ONION, 150, None),
        (CELERY, "0.05", None),
        (TOMATO_PASTE, "0.02", None),
        (BAY, 1, None),
        (PEPPERCORN, "0.01", None),
    ],
    "Vegetable Stock": [
        (CARROT, 150, None),
        (ONION, 150, None),
        (CELERY, "0.05", None),
        ("CUL-0189", 100, "parsnips"),
        (BAY, 1, None),
        (PEPPERCORN, "0.01", None),
        (PARSLEY, "0.05", "stems"),
    ],
    "Béchamel and Velouté": [
        (BUTTER, 60, None),
        (FLOUR, 60, None),
        (MILK, 500, None),
        (ONION, 50, "onion piqué"),
        ("CUL-0394", "0.01", "nutmeg"),
        (SALT, 5, None),
    ],
    "Hollandaise and Béarnaise": [
        (EGGS, 3, "yolks"),
        (BUTTER, 200, "clarified"),
        (LEMON, 50, None),
        (SHALLOT, 1, None),
        ("CUL-0225", 5, "tarragon"),
        (PEPPERCORN, "0.01", None),
    ],
    "Tomato Sauce": [
        (TOMATO_CAN, "0.3", None),
        (ONION, 100, None),
        (GARLIC, 15, None),
        (OLIVE_OIL, 30, None),
        ("CUL-0092", 5, "basil"),
        (SALT, 5, None),
    ],
    "Eggs: Omelette and Poached": [
        (EGGS, 6, None),
        (BUTTER, 30, None),
        (CREAM, 50, None),
        ("CUL-0116", 3, "chervil"),
        (SALT, 3, None),
    ],
    "Potato Preparations": [
        ("CUL-0155", 600, "Idaho potatoes"),
        (BUTTER, 80, None),
        (MILK, 150, None),
        (ONION, 100, None),
        (SALT, 5, None),
    ],
    "Glazed and Blanched Vegetables": [
        (CARROT, 200, None),
        ("CUL-0100", 200, "broccoli"),
        ("CUL-0103", 150, "Brussels sprouts"),
        (BUTTER, 40, None),
        (SUGAR, 10, None),
        (SALT, 5, None),
    ],
    "Cream of Broccoli Soup": [
        ("CUL-0100", 300, None),
        (ONION, 100, None),
        (BUTTER, 40, None),
        (FLOUR, 30, None),
        (CREAM, 100, None),
        (SALT, 5, None),
    ],
    "French Onion Soup": [
        (ONION, 500, None),
        (BUTTER, 40, None),
        ("CUL-0250", 60, "Gruyère"),
        (BAY, 1, None),
        (SALT, 5, None),
    ],
    "Rice Pilaf and Risotto": [
        (RICE, 150, None),
        (ONION, 60, None),
        (BUTTER, 30, None),
        ("CUL-0254", "0.02", "Parmesan"),
        (SALT, 3, None),
    ],
    "Roast Turkey and Pan Gravy": [
        ("CUL-0050", 600, "turkey"),
        (CARROT, 100, None),
        (ONION, 100, None),
        (CELERY, "0.05", None),
        (BUTTER, 40, None),
        (FLOUR, 20, None),
        ("CUL-0211", 3, "rosemary"),
        (SALT, 5, None),
    ],
    "Trout Meunière": [
        ("CUL-0072", 400, "trout"),
        (FLOUR, 30, None),
        (BUTTER, 60, None),
        (LEMON, 50, None),
        (PARSLEY, "0.05", None),
        (SALT, 3, None),
    ],
    "Practical: Braised Pork Belly": [
        ("CUL-0028", 400, "pork belly"),
        (CARROT, 150, None),
        (ONION, 100, None),
        (BAY, 1, None),
        (PEPPERCORN, "0.01", None),
        (SALT, 5, None),
    ],
    # --- Culinary Foundations II ---
    "NY Strip au Poivre": [
        ("CUL-0005", 300, "NY strip"),
        (PEPPERCORN, "0.02", "cracked"),
        (SHALLOT, 1, None),
        (CREAM, 80, None),
        (BUTTER, 30, None),
        (SALT, 4, None),
    ],
    "Braised Short Ribs": [
        ("CUL-0001", 400, "short ribs, off the bone"),
        (CARROT, 150, None),
        (ONION, 150, None),
        (CELERY, "0.05", None),
        (TOMATO_PASTE, "0.02", None),
        (BAY, 1, None),
        ("CUL-0211", 3, None),
    ],
    "Braised Brisket": [
        ("CUL-0006", 450, "brisket"),
        (ONION, 150, None),
        (GARLIC, 15, None),
        ("CUL-0418", "0.01", "chili powder"),
        (SALT, 6, None),
    ],
    "Veal Blanquette": [
        ("CUL-0019", 350, "veal shoulder"),
        (CARROT, 100, None),
        (ONION, 80, None),
        (CREAM, 100, None),
        (BUTTER, 30, None),
        (FLOUR, 30, None),
        (LEMON, 20, None),
    ],
    "Chicken Liver Pâté": [
        ("CUL-0044", 250, "chicken livers"),
        (BUTTER, 100, None),
        (SHALLOT, 1, None),
        (CREAM, 50, None),
        (BAY, 1, None),
        (SALT, 4, None),
    ],
    "Poached Salmon": [
        ("CUL-0052", 600, "whole salmon, to fabricate"),
        (LEMON, 50, None),
        ("CUL-0124", 5, "dill"),
        (CARROT, 50, "court bouillon"),
        (ONION, 50, "court bouillon"),
        (BAY, 1, None),
    ],
    "Sea Bass with Beurre Blanc": [
        ("CUL-0069", 300, "sea bass fillet"),
        (SHALLOT, 1, None),
        (BUTTER, 150, None),
        (CREAM, 30, None),
        (LEMON, 30, None),
    ],
    "Crab Cakes": [
        ("CUL-0054", 200, "crab meat"),
        (EGGS, 1, None),
        ("CUL-0267", "0.05", "panko"),
        ("CUL-0202", 50, None),
        ("CUL-0148", 20, "green onions"),
        (LEMON, 20, None),
    ],
    "Duck Breast à l'Orange": [
        ("CUL-0040", "0.5", "one breast per two students"),
        ("CUL-0186", 150, "oranges"),
        (SUGAR, 20, None),
        (BUTTER, 20, None),
        (SALT, 3, None),
    ],
    "Fresh Pasta": [
        (FLOUR, 200, None),
        (EGGS, 2, None),
        (SEMOLINA, 50, None),
        (OLIVE_OIL, 10, None),
        ("CUL-0092", 3, None),
        (SALT, 3, None),
    ],
    "Roast Leg of Lamb": [
        ("CUL-0026", "0.15", "leg of lamb"),
        ("CUL-0211", 5, None),
        (GARLIC, 15, None),
        ("CUL-0134", 200, "fingerling potatoes"),
        (SALT, 5, None),
    ],
    "Country Pâté": [
        ("CUL-0028", 300, None),
        ("CUL-0032", 100, "fat back"),
        ("CUL-0044", 100, None),
        (EGGS, 1, None),
        (CREAM, 30, None),
        (SALT, 6, None),
        (PEPPERCORN, "0.01", None),
        ("CUL-0394", "0.005", None),
    ],
    "Practical: Beef Tenderloin with Pommes Fondant": [
        ("CUL-0018", 300, "beef tenderloin (PSMO)"),
        ("CUL-0089", 200, "baby Yukon Gold"),
        (SHALLOT, 1, None),
        (BUTTER, 40, None),
        ("CUL-0081", 150, "jumbo asparagus"),
    ],
    # --- Regional Cuisines (level 3) ---
    "Provence: Ratatouille": [
        ("CUL-0127", 200, "eggplant"),
        ("CUL-0244", 200, None),
        ("CUL-0202", 150, None),
        ("CUL-0243", 100, "yellow bell pepper"),
        ("CUL-0232", 200, "Roma tomatoes"),
        (ONION, 100, None),
        (GARLIC, 10, None),
        (OLIVE_OIL, 40, None),
        ("CUL-0092", 5, None),
    ],
    "Spain: Seafood Paella": [
        (RICE, 120, None),
        ("CUL-0399", "0.01", "saffron"),
        ("CUL-0393", "0.02", "paella spice mix"),
        ("CUL-0076", 100, "octopus"),
        ("CUL-0202", 80, None),
        (ONION, 60, None),
        (GARLIC, 10, None),
        (OLIVE_OIL, 30, None),
        ("CUL-0232", 80, None),
    ],
    "Italy: Eggplant Parmigiana": [
        ("CUL-0127", 300, None),
        (TOMATO_CAN, "0.3", None),
        ("CUL-0252", "0.05", "mozzarella"),
        ("CUL-0254", "0.02", None),
        ("CUL-0092", 5, None),
        (FLOUR, 30, None),
        (EGGS, 1, None),
        (OLIVE_OIL, 40, None),
    ],
    "Burgundy: Braised Oxtail Bourguignon": [
        ("CUL-0014", 500, "oxtail"),
        ("CUL-0036", 50, "bacon lardons"),
        (CARROT, 100, None),
        (ONION, 100, None),
        (TOMATO_PASTE, "0.02", None),
        (BAY, 1, None),
    ],
    "Greece: Moussaka": [
        ("CUL-0007", 200, "ground beef"),
        ("CUL-0127", 250, None),
        (TOMATO_CAN, "0.2", None),
        (ONION, 80, None),
        ("CUL-0406", "0.01", "cinnamon"),
        (MILK, 150, None),
        (BUTTER, 20, None),
        (FLOUR, 20, None),
        ("CUL-0250", 30, None),
    ],
    "North Africa: Lamb Tagine with Couscous": [
        ("CUL-0027", 300, "lamb shanks"),
        ("CUL-0258", "0.05", "couscous"),
        ("CUL-0244", 100, None),
        (CARROT, 100, None),
        ("CUL-0237", 100, "turnips"),
        ("CUL-0395", "0.01", "cumin"),
        ("CUL-0412", "0.01", "turmeric"),
    ],
    "Southeast Asia: Caramelized Pork Belly": [
        ("CUL-0028", 300, None),
        ("CUL-0163", "0.2", "lemongrass"),
        ("CUL-0139", 15, "ginger"),
        (GARLIC, 10, None),
        ("CUL-0098", "0.3", "bok choy"),
        ("CUL-0170", "0.5", "limes"),
        (SUGAR, 20, None),
        (VEG_OIL, 15, None),
    ],
    "Mexico: Fish Tacos": [
        ("CUL-0070", 200, "red snapper"),
        ("CUL-0265", "0.1", "corn tortillas"),
        ("CUL-0083", "0.5", "avocado"),
        ("CUL-0119", "0.05", "cilantro"),
        ("CUL-0170", "0.5", None),
        ("CUL-0206", "0.05", "red cabbage"),
        ("CUL-0418", "0.01", None),
    ],
}
FI = [
    "Knife Skills: Mirepoix and Brunoise",
    "Brown Veal Stock",
    "Vegetable Stock",
    "Béchamel and Velouté",
    "Hollandaise and Béarnaise",
    "Tomato Sauce",
    "Eggs: Omelette and Poached",
    "Potato Preparations",
    "Glazed and Blanched Vegetables",
    "Cream of Broccoli Soup",
    "French Onion Soup",
    "Rice Pilaf and Risotto",
    "Roast Turkey and Pan Gravy",
    "Trout Meunière",
    "Practical: Braised Pork Belly",
]
FII = [
    "Brown Veal Stock",
    "NY Strip au Poivre",
    "Braised Short Ribs",
    "Braised Brisket",
    "Veal Blanquette",
    "Chicken Liver Pâté",
    "Poached Salmon",
    "Sea Bass with Beurre Blanc",
    "Crab Cakes",
    "Duck Breast à l'Orange",
    "Fresh Pasta",
    "Rice Pilaf and Risotto",
    "Roast Leg of Lamb",
    "Country Pâté",
    "Practical: Beef Tenderloin with Pommes Fondant",
]
REG = [
    n
    for n in R
    if n.split(":")[0]
    in {
        "Provence",
        "Spain",
        "Italy",
        "Burgundy",
        "Greece",
        "North Africa",
        "Southeast Asia",
        "Mexico",
    }
]
PLANS = {
    "Culinary Foundations I": FI,
    "Culinary Foundations II": FII,
    "Regional Cuisines": REG,
}

with Session(engine) as s:
    admin = s.exec(select(User).where(User.is_superuser)).first()
    cul = s.exec(select(Program).where(Program.code == "CUL")).one()
    items = {
        i.code: i
        for i in s.exec(
            select(InventoryItem).where(col(InventoryItem.is_active).is_(True))
        )
    }
    missing = {c for lines in R.values() for c, _, _ in lines if c not in items}
    assert not missing, missing
    # level rules for each course's recipes
    for course_name, names in PLANS.items():
        level = (
            s.exec(select(Courses).where(Courses.course_name == course_name))
            .one()
            .level
        )
        for n in names:
            for c, _, _ in R[n]:
                if not item_allowed_for_level(s, items[c].id, level):
                    print(
                        f"LEVEL WARNING {course_name} L{level}: {n} uses {items[c].name}"
                    )
    if "--check" in sys.argv:
        print("check done")
        sys.exit(0)
    ids = {}
    for name, lines in R.items():
        recipe = s.exec(
            select(Recipe).where(Recipe.name == name, col(Recipe.is_active).is_(True))
        ).first()
        if not recipe:
            recipe = Recipe(
                name=name,
                program_id=cul.id,
                owner_id=admin.id,
                created_by_id=admin.id,
                description="Demo Culinary recipe. Quantities are per student, in each item's stock unit.",
            )
            s.add(recipe)
            s.flush()
            for order, (code, qty, note) in enumerate(lines):
                it = items[code]
                s.add(
                    RecipeIngredient(
                        recipe_id=recipe.id,
                        item_id=it.id,
                        qty_per_student=Decimal(str(qty)),
                        unit_id=it.base_unit_id,
                        note=note,
                        sort_order=order,
                        created_by_id=admin.id,
                    )
                )
        ids[name] = recipe.id
    for course_name, names in PLANS.items():
        course = s.exec(select(Courses).where(Courses.course_name == course_name)).one()
        for week, name in enumerate(names, start=1):
            if not s.exec(
                select(CoursePlanRecipe).where(
                    CoursePlanRecipe.course_id == course.course_id,
                    CoursePlanRecipe.week_no == week,
                    CoursePlanRecipe.recipe_id == ids[name],
                    col(CoursePlanRecipe.is_active).is_(True),
                )
            ).first():
                s.add(
                    CoursePlanRecipe(
                        course_id=course.course_id,
                        week_no=week,
                        recipe_id=ids[name],
                        sort_order=0,
                        created_by_id=admin.id,
                    )
                )
    s.commit()
    print(
        f"saved {len(R)} recipes; plans: "
        + ", ".join(f"{k} {len(v)} wks" for k, v in PLANS.items())
    )
    # Dry run every planned week (rolled back)
    for course_name, names in PLANS.items():
        course = s.exec(select(Courses).where(Courses.course_name == course_name)).one()
        off = s.exec(
            select(CourseOffering).where(
                CourseOffering.course_id == course.course_id,
                col(CourseOffering.is_active).is_(True),
            )
        ).one()
        for week in range(1, len(names) + 1):
            wk = off.start_week + week - 1
            for old in s.exec(
                select(OrderRequest).where(
                    OrderRequest.offering_id == off.id,
                    OrderRequest.week_no == wk,
                    col(OrderRequest.is_active).is_(True),
                )
            ):
                old.is_active = False
                s.add(old)
            s.flush()
            req = OrderRequest(offering_id=off.id, week_no=wk, created_by_id=admin.id)
            s.add(req)
            s.flush()
            try:
                n = apply_plan(s, req, off, admin.id)
                lines = len(active_request_lines(s, [req.id]))
                ok = n == 1 and lines == len(R[names[week - 1]])
                print(
                    f"{'ok ' if ok else 'CHECK'} {course_name} wk{week}: {n} recipe, {lines} lines"
                )
            except OrderError as e:
                print(f"ERROR {course_name} wk{week}: {e}")
            s.rollback()
