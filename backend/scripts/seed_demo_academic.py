"""Demo locations (Cuisine Kitchen, Pastry Kitchen), the Spring 2027 semester, five
courses (CUL levels 1–3, PAS levels 1–2) and their offerings. The first superuser
is made faculty on every offering and Director of both programs.

Demo data, step 1 of 3 (seed_demo_academic → seed_demo_pastry_plans → seed_demo_culinary). Needs the CUL and PAS programs.
Insert-only: rows whose name already exists are skipped.
Run from backend/: `PYTHONPATH=. uv run python scripts/seed_demo_academic.py`. Uses the database in .env (POSTGRES_DB).
"""

from datetime import datetime

from sqlmodel import Session, select

from app.core.db import engine
from app.models import (
    CourseOffering,
    Courses,
    Locations,
    OfferingFaculty,
    Program,
    ProgramDirector,
    Semesters,
    User,
)

with Session(engine) as s:
    admin = s.exec(select(User).where(User.is_superuser)).first()
    progs = {p.code: p for p in s.exec(select(Program).where(Program.is_active))}

    def location(name):
        loc = s.exec(select(Locations).where(Locations.location_name == name)).first()
        if not loc:
            loc = Locations(location_name=name, created_by_id=admin.id)
            s.add(loc)
            s.flush()
        return loc

    kitchen = {"CUL": location("Cuisine Kitchen"), "PAS": location("Pastry Kitchen")}

    sem = s.exec(
        select(Semesters).where(Semesters.semester_name == "Spring 2027")
    ).first()
    if not sem:
        sem = Semesters(
            semester_name="Spring 2027",
            start_date=datetime(2027, 1, 11),
            end_date=datetime(2027, 4, 25),
            created_by_id=admin.id,
        )  # 15 weeks
        s.add(sem)
        s.flush()

    courses = [  # name, program, level, students, start_week, end_week
        ("Culinary Foundations I", "CUL", 1, 16, 1, 15),
        ("Culinary Foundations II", "CUL", 2, 14, 1, 15),
        ("Regional Cuisines", "CUL", 3, 12, 1, 8),
        ("Pastry Fundamentals", "PAS", 1, 16, 1, 15),
        ("Breads and Viennoiserie", "PAS", 2, 12, 1, 8),
    ]
    for name, code, level, students, sw, ew in courses:
        c = s.exec(select(Courses).where(Courses.course_name == name)).first()
        if not c:
            c = Courses(
                course_name=name,
                course_description=f"Demo {code} level {level} course",
                level=level,
                program_id=progs[code].id,
                created_by_id=admin.id,
            )
            s.add(c)
            s.flush()
        off = s.exec(
            select(CourseOffering).where(
                CourseOffering.semester_id == sem.semester_id,
                CourseOffering.course_id == c.course_id,
                CourseOffering.is_active,
            )
        ).first()
        if not off:
            off = CourseOffering(
                semester_id=sem.semester_id,
                course_id=c.course_id,
                location_id=kitchen[code].location_id,
                student_count=students,
                start_week=sw,
                end_week=ew,
                created_by_id=admin.id,
            )
            s.add(off)
            s.flush()
        if not s.exec(
            select(OfferingFaculty).where(
                OfferingFaculty.offering_id == off.id,
                OfferingFaculty.user_id == admin.id,
            )
        ).first():
            s.add(
                OfferingFaculty(
                    offering_id=off.id, user_id=admin.id, created_by_id=admin.id
                )
            )
    for p in progs.values():
        if not s.exec(
            select(ProgramDirector).where(
                ProgramDirector.program_id == p.id, ProgramDirector.user_id == admin.id
            )
        ).first():
            s.add(
                ProgramDirector(
                    program_id=p.id, user_id=admin.id, created_by_id=admin.id
                )
            )
    s.commit()
    print("done")
