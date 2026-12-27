from datetime import timedelta
import io
import pytest
from app import app
from models import db, Application, Offer, User, Slot, Round, GateState, now, today
from helpers import login, submit
from test_features import world as world, person, add
from extensions import limiter
from views.common import metrics


@pytest.fixture
def clients(world):
    with app.app_context():
        limiter.reset()
    return [login(n + "@example.org") for n in ("asha", "acme", "boss", "bolt")]


def test_offer_and_policy(world, clients):
    s, c, admin, other = clients
    with app.app_context():
        i = Application.query.filter_by(student_id=world["asha"], drive_id=world["d1"]).one().id
    assert submit(c, f"/applications/{i}", dict(status="selected")).status_code == 200
    assert "Issue an offer" in c.get(f"/track/{i}").text
    data = dict(
        category="Full-time",
        amount="1200000",
        terms="Hybrid",
        deadline=today().isoformat(),
        start=(today() + timedelta(days=2)).isoformat(),
    )
    assert submit(other, f"/issue/{i}", data).status_code == 404
    assert submit(c, f"/issue/{i}", data).status_code == 200
    assert "Hybrid" in s.get(f"/track/{i}").text
    with app.app_context():
        assert metrics()["Full-time placements"] == 0
    assert submit(s, f"/decide/{i}", dict(decision="accepted")).status_code == 200
    assert submit(s, f"/decide/{i}", dict(decision="declined")).status_code == 409
    with app.app_context():
        assert metrics()["Full-time placements"] == 1
    assert (
        submit(admin, "/office", dict(action="policy", maximum="1", open="0", stop="on")).status_code == 200
    )
    assert "1200000" in admin.get("/analytics?branch=CSE").text
    assert "1200000" not in other.get("/analytics").text


def test_batch_save_withdraw(world, clients):
    s, c, admin, other = clients
    with app.app_context():
        i = Application.query.filter_by(student_id=world["ravi"], drive_id=world["d1"]).one().id
    assert "Engineer" in submit(s, f"/save/{world['d1']}").text
    assert "Engineer" not in s.get("/drives?saved=1&location=Delhi").text
    assert submit(c, "/batch", dict(action="compare", ids=str(i))).status_code == 200
    assert submit(other, "/batch", dict(action="waitlisted", ids=str(i))).status_code == 403
    assert submit(c, "/batch", dict(action="waitlisted", ids=str(i))).status_code == 200
    assert submit(s, f"/withdraw/{i}").status_code == 404
    assert submit(login("ravi@example.org"), f"/withdraw/{i}").status_code == 200
    assert submit(c, f"/applications/{i}", dict(status="shortlisted")).status_code == 409


def test_invitation_and_interviews(world, clients):
    s, c, admin, other = clients
    with app.app_context():
        uid = person("Panel", "company")
        a = Application.query.filter_by(student_id=world["asha"], drive_id=world["d2"]).one()
        first = add(Round(name="Technical", driveId=a.drive_id))
        last = add(Round(name="Final", driveId=a.drive_id))

        def slot(r, n):
            return add(
                Slot(
                    roundId=r.id,
                    startsAt=now() + timedelta(days=n),
                    endsAt=now() + timedelta(days=n, hours=1),
                    venue="A",
                    interviewer=uid,
                )
            ).id

        i, j = slot(first, 1), slot(last, 2)
        db.session.commit()
    panel = login("panel@example.org")
    assert (
        submit(
            other, "/team", dict(action="invite", email="panel@example.org", role="interviewer")
        ).status_code
        == 200
    )
    assert submit(panel, "/team", dict(action="accept")).status_code == 200
    assert panel.get("/applications").status_code == 403
    assert panel.get("/drive/new").status_code == 403
    assert "Technical" in panel.get("/panel").text
    assert "preceding" in submit(s, f"/slots/{j}/book").text
    assert "booked" in submit(s, f"/slots/{i}/book").text
    assert "Technical" in s.get("/calendar.ics").text
    assert submit(s, f"/reschedule/{i}", dict(reason="Exam")).status_code == 200
    assert submit(other, f"/reschedule/{i}", dict(decision="deny")).status_code == 200
    with app.app_context():
        db.session.get(Slot, i).startsAt = now() - timedelta(minutes=5)
        db.session.commit()
    assert (
        submit(panel, f"/evaluate/{i}", dict(outcome="pass", score="9", notes="Great")).status_code == 200
    )
    assert "booked" in submit(s, f"/slots/{j}/book").text


def test_csv_recovery(world, clients):
    s, c, admin, other = clients
    data = b"name,email,year,branch\nNew,new@example.org,2028,CSE"
    assert submit(admin, "/import-students", {"csv": (io.BytesIO(data), "data.csv")}).status_code == 400
    assert submit(admin, "/import-students", {"csv": data.decode()}).status_code == 200
    with app.app_context():
        assert not User.query.filter_by(email="new@example.org").one().verified
        row = add(GateState(scope="company", kind="device", value="testcredential", approved=True))
        i = row.id
        db.session.commit()
    for action in ["revoke", "recover"]:
        assert (
            submit(admin, "/office", dict(action=action, id=str(i), reason="Staff request")).status_code
            == 200
        )


def test_live_academics_and_resume(world, clients):
    from pypdf import PdfWriter

    s, c, admin, other = clients
    for score in ["7.25", "8.32"]:
        writer = PdfWriter()
        writer.add_blank_page(width=100, height=100)
        writer.add_metadata({"/Title": score})
        buf = io.BytesIO()
        writer.write(buf)
        data = buf.getvalue()
        profile = {
            "name": "Asha",
            "branch": "CSE",
            "degree": "BTech",
            "college": "New College",
            "year": "2028",
            "cgpa": score,
            "Permanent address": "P",
            "Current address": "C",
            "skills": "Python",
            "resume": (io.BytesIO(data), "resume.pdf"),
        }
        assert submit(s, "/profile", profile).status_code == 200
        assert c.get(f"/files/{world['asha']}/resume").data == data
        assert score in c.get("/applications").text


def test_live_saved_versions(world, clients):
    from pypdf import PdfWriter
    from models import ResumeChoice

    s, c, admin, other = clients
    writer = PdfWriter()
    writer.add_blank_page(width=120, height=90)
    output = io.BytesIO()
    writer.write(output)
    data = output.getvalue()
    assert (
        submit(
            s, "/resumes", dict(action="save", label="Backend", resume=(io.BytesIO(data), "backend.pdf"))
        ).status_code
        == 200
    )
    with app.app_context():
        i = ResumeChoice.query.filter_by(label="Backend").one().id
    assert (
        submit(login("ravi@example.org"), "/resumes", dict(action="activate", id=str(i))).status_code == 404
    )
    assert submit(s, "/resumes", dict(action="activate", id=str(i))).status_code == 200
    assert c.get(f"/files/{world['asha']}/resume").data == data


def test_approved_profile_change_keeps_drive_live(world, clients):
    from models import Company, Revision
    from PIL import Image

    s, c, admin, other = clients
    image = io.BytesIO()
    Image.new("RGB", (10, 10)).save(image, "PNG")
    image.seek(0)
    data = {
        "name": "Acme New",
        "hr_name": "HR",
        "industry": "IT",
        "headquarters": "Delhi",
        "website": "https://example.org",
        "Address": "A",
        "Branch address": "B",
        "Telephone": "123",
        "Official email": "hr@example.org",
        "Founded": "2010",
        "image": (image, "img.png"),
    }
    assert submit(c, "/profile", data).status_code == 200
    with app.app_context():
        assert db.session.get(Company, world["acme"]).name != "Acme New"
        assert db.session.get(Revision, world["acme"]).fields["name"] == "Acme New"
    assert c.get("/applications").status_code == 200
    assert "Acme New" in admin.get("/office").text
    assert submit(admin, "/office", dict(action="publish", id=str(world["acme"]))).status_code == 200
    with app.app_context():
        assert db.session.get(Company, world["acme"]).name == "Acme New"


def test_offer_expiry_and_decline(world, clients):
    s, c, admin, other = clients
    with app.app_context():
        applicant = person("Deadline")
        a = add(Application(student_id=applicant, drive_id=world["d2"], status="selected"))
        add(
            Offer(
                application_id=a.id,
                amount=50000,
                category="Internship",
                terms="Campus",
                issuer="Bolt",
                recipient="Deadline",
                deadline=today() - timedelta(days=1),
                start=today(),
            )
        )
        i = a.id
        db.session.commit()
    student = login("deadline@example.org")
    assert "expired" in student.get(f"/track/{i}").text
    assert submit(student, f"/decide/{i}", dict(decision="accepted")).status_code == 409
    with app.app_context():
        Offer.query.filter_by(application_id=i).one().deadline = today()
        db.session.commit()
    assert submit(student, f"/decide/{i}", dict(decision="declined")).status_code == 200


def test_recruiter_scope(world, clients):
    s, c, admin, other = clients
    with app.app_context():
        person("Staff", "company")
        db.session.commit()
    hr = login("staff@example.org")
    assert (
        submit(c, "/team", dict(action="invite", email="staff@example.org", role="recruiter")).status_code
        == 200
    )
    assert submit(hr, "/team", dict(action="accept")).status_code == 200
    assert hr.get(f"/drive/{world['d1']}").status_code == 200
    assert hr.get(f"/drive/{world['d2']}").status_code == 403
    assert hr.get("/drive/new").status_code == 200
    assert (
        submit(hr, "/team", dict(action="invite", email="boss@example.org", role="interviewer")).status_code
        == 403
    )


def test_upload_types(world, clients):
    from PIL import Image
    from views.common import attach
    from werkzeug.exceptions import BadRequest
    s = clients[0]
    for name in ("fake.doc", "fake.docx", "fake.exe", "fake.pdf", "fake.png"):
        assert submit(s, "/resumes", dict(action="save", label="Test", resume=(io.BytesIO(b"invalid"), name))).status_code == 400
    for ext, fmt in (("jpg", "JPEG"), ("JPEG", "JPEG"), ("png", "PNG"), ("gif", "GIF"), ("jpg", "PNG")):
        buf = io.BytesIO()
        Image.new("RGB", (10, 10)).save(buf, fmt)
        with app.test_request_context("/profile", method="POST", data={"image": (io.BytesIO(buf.getvalue()), "photo." + ext)}):
            from flask import g
            g.user = db.session.get(User, world["asha"])
            if fmt == "GIF" or (ext == "jpg" and fmt == "PNG"):
                with pytest.raises(BadRequest):
                    attach("image", store=False)
            else:
                assert attach("image", store=False).content.startswith(b"\xff\xd8")


@pytest.mark.parametrize("name", ["asha", "acme", "boss"])
def test_shared_password_setup(world, name):
    from helpers import link
    email = name + "@example.org"
    with app.app_context():
        user = User.query.filter_by(email=email).one()
        user.password = "!pending-password-setup"
        user.verified = False
        db.session.commit()
    client = app.test_client()
    submit(client, "/forgot", dict(email=email))
    path = link("reset", email)
    password = "new-test-password"
    assert "Password changed" in submit(client, path, dict(password=password)).text
    assert login(email, password).get("/dashboard").status_code == 200
