from PIL import Image
from models import Document, Education, required_levels
import io
import pytest
from werkzeug.security import generate_password_hash
from datetime import timedelta
from pypdf import PdfWriter

from app import app
from models import db, User, Student, Company, Drive, Application, Audit, today
from helpers import submit, link, unlock


@pytest.fixture(scope="module", autouse=True)
def office(database):
    with app.app_context():
        db.session.add(
            User(
                name="Office",
                email="office@example.org",
                role="admin",
                password=generate_password_hash("testing-only-123"),
                verified=True,
            )
        )
        db.session.commit()


def account(role, name):
    c = app.test_client()
    form = dict(
        company_name=name,
        name=name + " HR" if role == "company" else name,
        email=name + "@example.org",
        password="testing-only-123",
    )
    form["confirm"] = form["password"]
    if role != "student":
        unlock(c, role)
    if role != "admin":
        register = "/register/student" if role == "student" else "/company/register"
        assert "Account created" in submit(c, register, form).text
        path = link("verify", form["email"])
        assert "Email confirmed" in submit(c, path, form).text
    if role != "student":
        unlock(c, role)
    response = submit(c, "/login" if role == "student" else f"/{role}/login", form)
    assert ("My profile" if role == "company" else "Hello,") in response.text
    return c


def test_public():
    c = app.test_client()
    for url in ["/", "/login", "/register/student", "/admin", "/company", "/health"]:
        assert c.get(url).status_code == 200
    assert c.get("/register/admin").status_code == 404
    assert c.get("/register/company").status_code == 404
    assert c.get("/missing").status_code == 404
    assert c.post("/login").status_code == 400
    assert c.get("/dashboard").status_code == 302


def test_flow():
    a = account("admin", "office")
    s = account("student", "Simran")
    c = account("company", "Aster")
    other = account("company", "Other")
    assert c.get("/drive/new").status_code == 403
    assert s.get("/activity").status_code == 403
    assert s.get("/people?role=student").status_code == 403
    assert "Applicants" not in c.get("/dashboard").text
    assert "Create drive" not in c.get("/dashboard").text
    assert c.get("/people").status_code == 403
    assert c.get("/drives").status_code == 403
    assert c.get("/history").status_code == 403
    assert a.get("/history").status_code == 403
    assert submit(a, "/people/3/approved").status_code == 409
    for client, name in [(c, "Aster"), (other, "Other")]:
        b = io.BytesIO()
        Image.new("RGB", (32, 32), "red").save(b, "PNG")
        b.seek(0)
        company = dict(
            name=name,
            hr_name=name + " HR",
            website="https://example.org",
            industry="Technology",
            headquarters="Delhi",
            description="Hiring",
            Address="Delhi",
            Founded="2020",
            Telephone="9876543210",
        )
        company.update(
            {
                "Official email": "contact@example.org",
                "Branch address": "Delhi",
                "HR contact": "Careers desk",
            }
        )
        assert submit(client, "/profile", company).status_code == 400
        assert submit(client, "/profile", {**company, "image": (b, "logo.png")}).status_code == 200
    for i in [3, 4]:
        assert a.get(f"/company/{i}").status_code == 200
        assert submit(a, f"/people/{i}/approved").status_code == 200
    assert c.get("/company/4").status_code == 403
    assert c.get("/files/4/image").status_code == 403
    assert "Careers desk" in s.get("/people").text
    assert "Aster HR" not in s.get("/people").text
    assert "Aster HR" in a.get("/people").text
    assert c.get("/drive/new").status_code == 200
    d = dict(
        title="Software engineer",
        kind="Internship",
        description="Build apps",
        location="Delhi",
        cgpa="7",
        year="2028",
        branches="IT, CSE",
        deadline=(today() + timedelta(days=7)).isoformat(),
    )
    assert "submitted" in submit(c, "/drive/new", d).text
    assert s.get("/drive/1").status_code == 404
    assert submit(a, "/drive/1/approved").status_code == 200
    assert other.get("/drive/1/edit").status_code == 404
    assert "Complete your profile" in submit(s, "/drive/1/apply").text
    profile = dict(name="Simran", degree="BTech", college="GLA", branch="CS", year="2028", cgpa="7.24")
    profile.update({"Permanent address": "India", "Current address": "Delhi", "skills": "SQL"})
    assert "10th" in s.get("/profile").text
    assert s.get("/profile?edit=1").status_code == 200
    for level in required_levels:
        assert submit(s, "/education", dict(level=level, institute="College")).status_code == 200
    assert "Keep at least" in submit(s, "/education", dict(id=1, remove=1)).text
    assert submit(s, "/profile", profile).status_code == 200
    assert "profile photo" in s.get("/profile").text
    assert "Complete your profile" in submit(s, "/drive/1/apply").text
    photo = io.BytesIO()
    Image.new("RGB", (20, 20), "blue").save(photo, "PNG")
    photo.seek(0)
    assert submit(s, "/profile", {**profile, "image": (photo, "pic.png")}).status_code == 200
    assert "Branch outside" in submit(s, "/drive/1/apply").text
    assert "Software engineer" not in s.get("/drives?status=eligible").text
    writer = PdfWriter()
    writer.add_blank_page(width=300, height=400)
    b = io.BytesIO()
    writer.write(b)
    b.seek(0)
    profile.update(branch="CSE")
    assert submit(s, "/profile", {**profile, "resume": (io.BytesIO(b"bad"), "r.pdf")}).status_code == 400
    assert submit(s, "/profile", {**profile, "resume": (b, "resume.pdf")}).status_code == 200
    assert "Software engineer" in s.get("/drives?status=eligible").text
    assert c.get("/files/2/resume").status_code == 403
    assert "Application submitted" in submit(s, "/drive/1/apply").text
    assert "Software engineer" in s.get("/history").text
    assert "Applied" in s.get("/history").text
    assert "Permanent address" in a.get("/students/2").text
    assert "Permanent address" not in c.get("/students/2").text
    assert c.get("/students/2").status_code == 200
    assert other.get("/students/2").status_code == 403
    assert s.get("/students/2").status_code == 403
    assert other.get("/applications?drive=1").status_code == 403
    assert submit(s, "/drive/1/apply").status_code == 409
    assert c.get("/files/2/resume").data.startswith(b"%PDF")
    assert other.get("/files/2/resume").status_code == 403
    assert submit(other, "/applications/1", {"status": "selected"}).status_code == 404
    assert submit(c, "/applications/1", {"status": "selected"}).status_code == 200
    assert "Software engineer" in s.get("/applications?status=selected").text
    assert "CSE" in c.get("/analytics").text
    assert "CSE" not in other.get("/analytics").text
    for path in [
        "/people?role=student",
        "/people",
        "/activity",
        "/analytics",
        "/drives?q=Delhi",
        "/applications?q=Simran",
    ]:
        assert a.get(path).status_code == 200
    assert c.get("/drive/1/edit").status_code == 409
    assert submit(c, "/drive/1/edit", d).status_code == 409
    assert submit(c, "/drive/1/close").status_code == 200
    assert submit(c, "/drive/1/close").status_code == 409
    assert "Software engineer" not in s.get("/drives").text
    assert "Software engineer" in s.get("/history").text
    assert "submitted" in submit(c, "/drive/new", {**d, "title": "Second opening"}).text
    assert submit(a, "/drive/2/approved").status_code == 200
    assert "Application submitted" in submit(s, "/drive/2/apply").text
    with app.app_context():
        second_id = Application.query.filter_by(drive_id=2, student_id=2).one().id
    assert submit(c, f"/applications/{second_id}", {"status": "selected"}).status_code == 200
    with app.app_context():
        from views import metrics

        assert metrics()["Selected students"] == 1
        assert metrics()["Placement rate"] == "0.0%"
    assert submit(a, "/people/3/rejected",{"reason":"Correction needed"}).status_code == 200
    assert c.get("/applications").status_code == 403
    assert c.get("/analytics").status_code == 403
    assert c.get("/files/2/resume").status_code == 403
    assert "Aster" not in s.get("/people").text
    assert submit(a, "/people/3/approved").status_code == 200
    assert "Second opening" not in s.get("/drives").text
    assert "Second opening" in s.get("/history").text
    assert submit(c, "/drive/1/delete").status_code == 409
    assert submit(a, "/people/2/block").status_code == 200
    assert "Simran" in a.get("/blacklist").text
    assert s.get("/dashboard").status_code == 302
    assert submit(a, "/people/2/restore").status_code == 200
    assert s.get("/dashboard").status_code == 302
    with app.app_context():
        assert Application.query.count() == 2
        assert Audit.query.count() >= 6


def test_rules():
    d = Drive(
        status="approved",
        deadline=today(),
        branches="CSE",
        year=2028,
        cgpa=7,
        company=Company(status="approved", user=User(active=True)),
    )
    s = Student(college="GLA", degree="BTech", year=2028, cgpa=7, branch="CSE")
    s.details = {"Permanent address": "Delhi", "Current address": "Delhi"}
    s.skills = "SQL"
    s.uploads = [Document(kind="image")]
    s.education = [Education(level=l) for l in required_levels]
    assert d.reason(s) == ""
    s.cgpa = 6
    assert "CGPA" in d.reason(s)
    s.cgpa = 8
    s.year = 2027
    assert "year" in d.reason(s)
    d.deadline = today() - timedelta(days=1)
    assert "closed" in d.reason(s)


def test_limits():
    c = app.test_client()
    for i in range(11):
        r = submit(c, "/login", dict(email="nobody@example.org", password="none"))
        if r.status_code == 429:
            break
    assert r.status_code == 429
    assert c.get("/").status_code == 200


def test_admin_provisioning():
    cli = app.test_cli_runner()
    assert (
        cli.invoke(args=["create-admin", "--email", "second@example.org", "--password", "short"]).exit_code
        != 0
    )
    reply = cli.invoke(
        args=["create-admin", "--email", "second@example.org", "--password", "local-test-password"]
    )
    assert reply.exit_code == 0, reply.output
    with app.app_context():
        user = User.query.filter_by(email="second@example.org").one()
        assert user.role == "admin" and user.password != "local-test-password"
        assert cli.invoke(args=["demo"]).exit_code != 0


@pytest.mark.parametrize(
    "url",
    [
        "/dashboard",
        "/profile",
        "/history",
        "/files/2/resume",
        "/students/2",
        "/applications",
        "/drives",
        "/company/3",
        "/people",
        "/blacklist",
        "/activity",
        "/analytics",
    ],
)
def test_private_pages_redirect_guests(url):
    response = app.test_client().get(url)
    assert response.status_code == 302 and response.location == "/login"


def test_education_requirement():
    s = Student(
        college="Institute",
        degree="BTech",
        year=2028,
        branch="CSE",
        cgpa=8,
        skills="SQL",
        details={"Permanent address": "Home", "Current address": "Campus"},
    )
    s.uploads = [Document(kind="image")]
    s.education = [Education(level=l) for l in ("10th", "12th", "Diploma")]
    assert s.missing == ["Undergrad"]
    s.education.append(Education(level="Undergrad"))
    assert s.complete
    s.uploads = []
    assert not s.complete


def test_dates_in_india():
    from datetime import datetime, timezone

    instant = datetime(2026, 12, 25, 19, 0, tzinfo=timezone.utc)
    assert str(app.jinja_env.filters["india_date"](instant)) == "2026-12-26"


def test_rejected_form_keeps_input():
    form = dict(name="Kept Name", email="kept@example.org", password="short")
    r = submit(app.test_client(), "/register/student", form)
    assert r.status_code == 400
    assert 'value="Kept Name"' in r.text and "Use 12 to 128 characters." in r.text
    assert 'value="short"' not in r.text
    with app.app_context():
        assert not User.query.filter_by(email="kept@example.org").first()


def test_large_profile_upload_keeps_input():
    from app import limiter

    limiter.reset()  # test_limits uses up the login allowance
    c = account("student", "Bigfile")
    form = dict(name="Bigfile", college="Kept College", degree="BTech", branch="CSE", year="2028")
    form.update(cgpa="8", skills="SQL", resume=(io.BytesIO(b"x" * (5 * 1024 * 1024)), "big.pdf"))
    r = submit(c, "/profile", form)
    assert r.status_code == 413
    assert 'value="Kept College"' in r.text and "2 MB or smaller" in r.text
