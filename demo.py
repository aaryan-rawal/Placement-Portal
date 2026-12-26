import click, io
from PIL import Image
from models import Education, Document, Round, Slot, required_levels
from datetime import timedelta, datetime, time, timezone
from werkzeug.security import generate_password_hash
from models import db, User, Student, Company, Drive, Application, today


def seed(password):
    import os

    if (
        os.getenv("PORTAL_ENV") not in ("demo", "benchmark")
        or db.engine.dialect.name != "sqlite"
    ):
        raise click.ClickException("Sample data requires the isolated local launcher.")
    if User.query.first():
        raise click.ClickException("Demo requires an empty database.")
    hashed = generate_password_hash(password)

    def add(row):
        db.session.add(row)
        db.session.flush()
        return row

    def user(name, email, role):
        return add(
            User(
                name=name,
                email=email + "@example.org",
                role=role,
                password=hashed,
                verified=True,
            )
        )

    user("Placement Office", "office", "admin")
    s = user("Ananya Sharma", "student", "student")
    add(
        Student(
            id=s.id,
            college="Sample Institute",
            degree="B.Tech",
            year=2028,
            branch="CSE",
            cgpa=8.2,
            details={
                "Permanent address": "Example campus",
                "Current address": "Example campus",
            },
            skills="Java, Python, SQL",
        )
    )
    for level in required_levels:
        add(Education(student_id=s.id, level=level, institute="Sample Institute"))

    def avatar(uid, color):
        b = io.BytesIO()
        Image.new("RGB", (48, 48), color).save(b, "JPEG")
        add(Document(user_id=uid, kind="image", content=b.getvalue()))

    avatar(s.id, "#aa6d39")
    for i, (name, role, city, skills) in enumerate(
        [
            (
                "Tandem Labs",
                "Backend Engineering Intern",
                "Bengaluru",
                "Python, SQL, Docker",
            ),
            ("Northline", "Product Analyst", "Pune", "SQL, Excel, Statistics"),
            ("Cedar Systems", "Software Developer", "Hyderabad", "Java, SQL, Git"),
            ("Meridian Works", "Data Engineer", "Noida", "Python, SQL, Airflow"),
            ("Orbit Studio", "Frontend Intern", "Chennai", "JavaScript, React, CSS"),
            ("Atlas Research", "Graduate Engineer", "Mumbai", "Python, Linux"),
        ]
    ):
        company = user(
            "Recruiter " + str(i + 1),
            "company" if i == 0 else "team" + str(i),
            "company",
        )
        add(
            Company(
                id=company.id,
                name=name,
                status="pending" if i == 5 else "approved",
                industry="Technology",
                headquarters=city,
                website="https://example.org",
                details={
                    "Address": city,
                    "Branch address": city,
                    "Telephone": "0000000000",
                    "Official email": company.email,
                    "Founded": "2015",
                    "HR contact": "Careers desk",
                },
                description="Fictional employer for local demonstrations.",
            )
        )
        avatar(company.id, "#185d55")
        if i == 5:
            continue
        d = add(
            Drive(
                company_id=company.id,
                title=role,
                skills=skills,
                kind="Internship" if "Intern" in role else "Full-time",
                description="Work with the product team to build, test and ship customer-facing tools. This is a synthetic example.",
                location=city,
                salary="Negotiable",
                year=2028,
                branches="CSE,IT",
                cgpa=7 + i / 4,
                deadline=today() + timedelta(days=4 + i * 3),
                status="approved" if i < 4 else "pending",
            )
        )
        if i < 3:
            add(
                Application(
                    student_id=s.id,
                    drive_id=d.id,
                    status=["shortlisted", "applied", "selected"][i],
                )
            )
        if i == 0:
            r = add(Round(driveId=d.id, name="Technical 1"))
            start = datetime.combine(
                today() + timedelta(days=2), time(4, 30), tzinfo=timezone.utc
            )
            for n in range(4):
                begin = start + timedelta(minutes=30 * n)
                add(
                    Slot(
                        roundId=r.id,
                        startsAt=begin,
                        endsAt=begin + timedelta(minutes=30),
                        venue="Room 204",
                    )
                )
    db.session.commit()
