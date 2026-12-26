import csv, io, os, socket, struct, threading, time
from datetime import timedelta
import pytest
from flask_migrate import upgrade, downgrade
from PIL import Image
from werkzeug.security import generate_password_hash
from app import app
from models import (
    db,
    User,
    Student,
    Company,
    Drive,
    Application,
    Document,
    Education,
    Notification,
    Audit,
    Round,
    Slot,
    now,
    today,
    required_levels,
)
from services import totp, match, csvsafe, ops
from services.booking import book, Refused
from extensions import limiter
from helpers import submit, link, login, password
from conftest import sent


def add(row):
    db.session.add(row)
    db.session.flush()
    return row


def person(name, role="student", **extra):
    values = dict(name=name, email=f"{name.lower()}@example.org", role=role, verified=True)
    values.update(extra)
    u = add(User(password=generate_password_hash(password), **values))
    if role == "student":
        add(
            Student(
                id=u.id,
                college="C",
                degree="BTech",
                branch="CSE",
                cgpa=8,
                year=today().year + 1,
                skills="Python, SQL",
                details={"Permanent address": "x", "Current address": "x"},
            )
        )
    if role == "company":
        add(Company(id=u.id, name=name + " Ltd", status="approved", details={}))
    return u.id


def drive(company, title="Engineer"):
    return add(
        Drive(
            company_id=company,
            title=title,
            kind="Job",
            location="Pune",
            description="Build backend services with queues and testing",
            skills="Python, SQL, Docker",
            cgpa=6,
            deadline=today() + timedelta(days=9),
            status="approved",
            branches="",
        )
    ).id


@pytest.fixture(scope="module")
def world(database):
    with app.app_context():
        ids = dict(
            admin=person("Boss", "admin"),
            acme=person("Acme", "company"),
            bolt=person("Bolt", "company"),
            asha=person("Asha"),
            ravi=person("Ravi"),
        )
        ids["d1"], ids["d2"] = drive(ids["acme"]), drive(ids["bolt"], "Analyst")
        for student in ("asha", "ravi"):
            for d in ("d1", "d2"):
                add(Application(student_id=ids[student], drive_id=ids[d], status="shortlisted"))
        db.session.commit()
    return ids


@pytest.fixture(autouse=True)
def freshLimits():
    with app.app_context():
        limiter.reset()


def test_verification_blocks_login_and_needs_the_password():
    c = app.test_client()
    form = dict(name="Neha", email="neha@example.org", password=password)
    assert "Account created" in submit(c, "/register/student", form).text
    assert "Confirm your email first" in submit(c, "/login", form).text
    path = link("verify", form["email"])
    assert "not accepted" in submit(c, path, dict(password="someone-elses-guess")).text
    assert "Email confirmed" in submit(c, path, form).text
    assert "Hello," in submit(c, "/login", form).text


def test_signup_and_forgot_do_not_reveal_accounts(world):
    c = app.test_client()
    form = dict(name="X", email="asha@example.org", password=password)
    assert "Account created or already registered" in submit(c, "/register/student", form).text
    assert "already has an account" in sent[-1][2]
    sent.clear()
    known = submit(c, "/forgot", dict(email="asha@example.org")).text
    unknown = submit(c, "/forgot", dict(email="nobody@example.org")).text
    assert "reset link is on its way" in known and "reset link is on its way" in unknown
    assert [m[0] for m in sent] == ["asha@example.org"]


def test_reset_is_single_use_expires_and_signs_out(world):
    with app.app_context():
        person("Reset")
        db.session.commit()
    old = login("reset@example.org")
    assert old.get("/dashboard").status_code == 200
    c = app.test_client()
    submit(c, "/forgot", dict(email="reset@example.org"))
    path = link("reset", "reset@example.org")
    assert submit(c, path, dict(password="short")).status_code == 400
    assert "Password changed" in submit(c, path, dict(password="a-brand-new-password")).text
    assert old.get("/dashboard").status_code == 302
    assert "invalid or expired" in c.get(path, follow_redirects=True).text
    assert login("reset@example.org").get("/dashboard").status_code == 302
    assert login("reset@example.org", "a-brand-new-password").get("/dashboard").status_code == 200


def test_reset_link_expires(world, monkeypatch):
    c = app.test_client()
    submit(c, "/forgot", dict(email="asha@example.org"))
    path = link("reset", "asha@example.org")
    real = time.time
    monkeypatch.setattr(time, "time", lambda: real() + 1801)
    assert "invalid or expired" in app.test_client().get(path, follow_redirects=True).text


def test_totp_matches_rfc_vector():
    assert totp.code("GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ", 59 // 30, 8) == "94287082"


@pytest.fixture
def otp_step(monkeypatch):
    from types import SimpleNamespace
    step = 60000000
    monkeypatch.setattr(totp, "time", SimpleNamespace(time=lambda: step * 30 + 15))
    return step
def test_totp_rollover():
    secret = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"
    step = 60000000
    previous = totp.code(secret, step - 1)
    assert totp.match(secret, previous, at=step * 30 + 29) == step - 1
    assert totp.match(secret, previous, at=step * 30 + 30) is None
    assert totp.match(secret, totp.code(secret, step), at=step * 30 + 30) == step
def test_admin_two_factor(world, otp_step):
    c = login("boss@example.org")
    page = c.get("/security").text
    secret = page.split("Manual key: <code>")[1].split("</code>")[0]
    step = otp_step
    enabled = submit(
        c, "/security", dict(action="enable", password=password, code=totp.code(secret, step - 1))
    )
    assert "Save these recovery codes now" in enabled.text
    recovery = enabled.text.split('<pre class="text-center">')[1].split("</pre>")[0].split()
    assert len(recovery) == 8
    with app.app_context():
        stored = db.session.get(User, world["admin"])
        assert secret not in stored.totpSecret and recovery[0] not in stored.recovery
    fresh = login("boss@example.org")
    assert fresh.get("/dashboard").status_code == 302
    assert "not accepted" in submit(fresh, "/login/verify", dict(code=totp.code(secret, step - 1))).text
    assert "Hello," in submit(fresh, "/login/verify", dict(code=totp.code(secret, step))).text
    second = login("boss@example.org")
    assert "not accepted" in submit(second, "/login/verify", dict(code=totp.code(secret, step))).text
    assert "Hello," in submit(second, "/login/verify", dict(code=recovery[0])).text
    third = login("boss@example.org")
    assert "not accepted" in submit(third, "/login/verify", dict(code=recovery[0])).text
    assert app.test_cli_runner().invoke(args=["reset-totp", "--email", "boss@example.org"]).exit_code == 0
    assert "Hello," in login("boss@example.org").get("/dashboard").text


def test_required_two_factor_forces_setup(world, monkeypatch):
    monkeypatch.setitem(app.config, "ADMIN_TOTP_REQUIRED", True)
    c = login("boss@example.org")
    for path in ("/dashboard", "/people", "/activity"):
        assert c.get(path).location == "/security"


@pytest.mark.parametrize("value", ["=1+1", "+1", "-2", "@cmd", "  =x", "\tx", "\r=x", "＝1"])
def test_formula_cells_are_neutralised(value):
    assert csvsafe.safe(value) == "'" + value


def test_csv_export(world):
    with app.app_context():
        db.session.get(User, world["asha"]).name = '=HYPERLINK("http://bad","x")'
        db.session.commit()
    assert submit(login("acme@example.org"), "/export/students").status_code == 403
    response = submit(login("boss@example.org"), "/export/students")
    assert response.mimetype == "text/csv" and "attachment" in response.headers["Content-Disposition"]
    rows = list(csv.reader(io.StringIO(response.data.decode("utf-8-sig"))))
    assert any(row[1].startswith("'=HYPERLINK") for row in rows)
    assert submit(login("boss@example.org"), "/export/applications").status_code == 200
    with app.app_context():
        db.session.get(User, world["asha"]).name = "Asha"
        db.session.commit()


def make_round(company, drive_id, name, start, venue, count=2):
    c = login(company)
    submit(c, f"/drive/{drive_id}/rounds", dict(name=name))
    with app.app_context():
        rid = Round.query.filter_by(driveId=drive_id, name=name).one().id
    reply = submit(
        c,
        f"/rounds/{rid}/slots",
        dict(start=start.strftime("%Y-%m-%dT%H:%M"), minutes="30", count=str(count), venue=venue),
    )
    with app.app_context():
        return rid, reply.text, [s.id for s in Slot.query.filter_by(roundId=rid).order_by(Slot.startsAt)]


def test_interview_booking_rules(world):
    start = (now() + timedelta(days=3)).replace(hour=10, minute=0)
    r1, _, first = make_round("acme@example.org", world["d1"], "Tech", start, "Room 1")
    assert "already has a slot" in make_round("acme@example.org", world["d1"], "HR", start, "room  1")[1]
    _, _, second = make_round("bolt@example.org", world["d2"], "Tech", start, "Room 9")
    assert (
        submit(login("bolt@example.org"), f"/drive/{world['d1']}/rounds", dict(name="z")).status_code == 403
    )
    asha, ravi = login("asha@example.org"), login("ravi@example.org")
    assert "Room 1" in asha.get("/interviews").text
    assert "Interview slot booked" in submit(asha, f"/slots/{first[0]}/book").text
    assert "Someone else" in submit(ravi, f"/slots/{first[0]}/book").text
    assert "already hold a slot" in submit(asha, f"/slots/{first[1]}/book").text
    assert "overlaps another" in submit(asha, f"/slots/{second[0]}/book").text
    assert "Interview slot booked" in submit(asha, f"/slots/{second[1]}/book").text
    assert submit(ravi, f"/slots/{first[0]}/release").status_code == 404
    assert "Asha" in login("acme@example.org").get(f"/drive/{world['d1']}/interviews").text
    assert "Interview booked" in asha.get("/notifications").text
    assert "Slot released" in submit(asha, f"/slots/{first[0]}/release").text
    assert "Interview slot booked" in submit(asha, f"/slots/{first[0]}/book").text
    with app.app_context():
        aid = Application.query.filter_by(student_id=world["asha"], drive_id=world["d1"]).one().id
    submit(login("acme@example.org"), f"/applications/{aid}", dict(status="rejected"))
    with app.app_context():
        assert db.session.get(Slot, first[0]).applicationId is None
        assert Notification.query.filter(Notification.message.contains("cancelled")).count() == 1
    assert "Only shortlisted" in submit(asha, f"/slots/{first[0]}/book").text
    with app.app_context():
        db.session.get(Application, aid).status = "shortlisted"
        db.session.commit()


@pytest.mark.parametrize("who", ["ravi", "acme"])
def test_blocking_frees_interview_slots(world, who):
    with app.app_context():
        r = Round.query.filter_by(driveId=world["d1"], name="Tech").one()
        start = now() + timedelta(days=20)
        sid = add(
            Slot(roundId=r.id, startsAt=start, endsAt=start + timedelta(minutes=30), venue="B " + who)
        ).id
        db.session.commit()
        book(world["ravi"], sid)
        db.session.commit()
    boss = login("boss@example.org")
    assert submit(boss, f"/people/{world[who]}/block").status_code == 200
    with app.app_context():
        assert db.session.get(Slot, sid).studentId is None
    submit(boss, f"/people/{world[who]}/restore")


def race(jobs):
    """Run bookings at the same moment in separate threads and database connections."""
    barrier, results = threading.Barrier(len(jobs)), []

    def work(student, slot):
        with app.app_context():
            barrier.wait()
            try:
                book(student, slot)
                db.session.commit()
                results.append("ok")
            except Refused:
                db.session.rollback()
                results.append("refused")
            except Exception as error:
                db.session.rollback()
                results.append(type(error).__name__)

    threads = [threading.Thread(target=work, args=job) for job in jobs]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return sorted(results)


@pytest.mark.parametrize("attempt", range(5))
def test_concurrent_booking_never_double_books(world, attempt):
    with app.app_context():
        db.session.execute(db.delete(Slot))
        start = now() + timedelta(days=5)
        slots = []
        for d in ("d1", "d2"):
            r = Round.query.filter_by(driveId=world[d], name="Tech").one()
            slots.append(
                add(Slot(roundId=r.id, startsAt=start, endsAt=start + timedelta(minutes=30), venue=d)).id
            )
        db.session.commit()
    # two students want one slot
    assert race([(world["asha"], slots[0]), (world["ravi"], slots[0])]) == ["ok", "refused"]
    with app.app_context():
        db.session.execute(db.update(Slot).values(applicationId=None, studentId=None))
        db.session.commit()
    # one student books two overlapping slots at once
    assert race([(world["asha"], slots[0]), (world["asha"], slots[1])]) == ["ok", "refused"]


def test_match_is_explained():
    weigh = match.weights(["backend queues testing"])
    result = match.score(
        "Python, SQL, Docker, C",
        "backend queues testing",
        "python postgres",
        "Wrote SQL and testing. Grade C.",
        weigh,
    )
    assert 37 < result["score"] < 70
    assert "Not found: Docker, C" in result["reasons"]
    assert match.has("postgresql", "used postgres daily") and not match.has("java", "javascript")
    assert match.score("Python", "x", "", "", weigh) is None


def test_match_shown_to_student_only(world):
    with app.app_context():
        for level in required_levels:
            add(Education(student_id=world["asha"], level=level, institute="C"))
        add(Document(user_id=world["asha"], kind="image", content=b"x"))
        db.session.commit()
    assert login("asha@example.org").get("/drives?status=eligible&sort=match").status_code == 200
    asha = login("asha@example.org")
    assert "Profile match" in asha.get(f"/drive/{world['d1']}").text
    assert "Match " in asha.get("/drives?status=eligible").text
    assert "Profile match" not in login("acme@example.org").get(f"/drive/{world['d1']}").text


def fake_clamd():
    server = socket.create_server(("127.0.0.1", 0))

    def serve():
        while True:
            try:
                conn, _ = server.accept()
            except OSError:
                return
            with conn, conn.makefile("rb") as stream:
                stream.read(10)
                data = b""
                while size := struct.unpack("!I", stream.read(4))[0]:
                    data += stream.read(size)
                conn.sendall(b"stream: Test FOUND\0" if b"EVIL" in data else b"stream: OK\0")

    threading.Thread(target=serve, daemon=True).start()
    return server


def test_upload_scanning(world, monkeypatch):
    server = fake_clamd()
    monkeypatch.setitem(app.config, "CLAMD_HOST", "127.0.0.1")
    monkeypatch.setitem(app.config, "CLAMD_PORT", server.getsockname()[1])
    form = dict(
        name="Asha",
        degree="BTech",
        college="C",
        branch="CSE",
        year=str(today().year + 1),
        cgpa="8",
        skills="Python",
    )
    form.update({"Permanent address": "x", "Current address": "x"})
    c = login("asha@example.org")
    with app.app_context():
        Document.query.filter_by(user_id=world["asha"]).delete()
        db.session.commit()

    def upload(extra):
        image = io.BytesIO()
        Image.new("RGB", (8, 8)).save(image, "PNG")
        return submit(c, "/profile", {**form, "image": (io.BytesIO(image.getvalue() + extra), "a.png")})

    bad = upload(b"EVIL")
    assert bad.status_code == 400 and "malware scan" in bad.text
    with app.app_context():
        assert not Document.query.filter_by(user_id=world["asha"]).first()
        assert Audit.query.filter_by(action="Rejected infected upload").count() == 1
    assert upload(b"").status_code == 200
    server.close()
    monkeypatch.setitem(app.config, "CLAMD_PORT", 1)
    assert upload(b"").status_code == 503


def test_retention(world, monkeypatch):
    with app.app_context():
        person("Stale", verified=False, created=now() - timedelta(days=8))
        person("Recent", verified=False)
        gone = person("Grad")
        db.session.get(Student, gone).year = today().year - 2
        add(Document(user_id=gone, kind="resume", content=b"%PDF-", text="secret"))
        db.session.commit()
        preview = ops.retention(False)
        assert preview["unverified accounts"] == 1 and preview["graduates' résumés and photos"] == 1
        assert User.query.filter_by(name="Stale").count() == 1
        ops.retention(True)
        assert User.query.filter_by(name="Stale").count() == 0
        assert User.query.filter_by(name="Recent").count() == 1
        assert not Document.query.filter_by(user_id=gone).first()


@pytest.mark.parametrize("encrypted", [False, True])
def test_backup_restores(world, tmp_path, monkeypatch, encrypted):
    with app.app_context():
        postgres = db.engine.url.get_backend_name() == "postgresql"
        scratch = os.getenv("PORTAL_TEST_SCRATCH", "")
        if postgres and not scratch:
            pytest.skip("set PORTAL_TEST_SCRATCH to an empty PostgreSQL database")
        if encrypted:
            from cryptography.fernet import Fernet

            monkeypatch.setenv("BACKUP_KEY", Fernet.generate_key().decode())
        db.session.commit()
        path = ops.backup(tmp_path, 30)
        rows = ops.verify(path, scratch)
        assert rows["users"] == User.query.count() and rows["drive"] == 2
        assert (b"example.org" not in path.read_bytes()) or not encrypted
        path.write_bytes(path.read_bytes()[:-7])
        with pytest.raises(Exception, match="Checksum"):
            ops.verify(path, scratch)


def test_upgrade_from_the_first_release(world):
    with app.app_context():
        db.session.remove()
        downgrade(revision="81707aace879")
        db.session.execute(
            db.text(
                "insert into users (name,email,password,role,active,version,created) "
                "values ('Old','old@example.org','x','student',true,1,'2026-01-01')"
            )
        )
        db.session.commit()
        upgrade()
        assert User.query.filter_by(email="old@example.org").one().verified is True


def test_company_two_factor_is_optional(world, monkeypatch, otp_step):
    monkeypatch.setitem(app.config, "ADMIN_TOTP_REQUIRED", True)
    with app.app_context():
        person("Corp", "company")
        db.session.commit()
    c = login("corp@example.org")
    assert c.get("/dashboard").status_code == 200
    secret = c.get("/security").text.split("Manual key: <code>")[1].split("</code>")[0]
    step = otp_step
    enabled = submit(
        c, "/security", dict(action="enable", password=password, code=totp.code(secret, step - 1))
    )
    assert "Save these recovery codes now" in enabled.text
    recovery = enabled.text.split('<pre class="text-center">')[1].split("</pre>")[0].split()
    fresh = login("corp@example.org")
    assert fresh.get("/dashboard").status_code == 302
    assert "Hello," in submit(fresh, "/login/verify", dict(code=totp.code(secret, step))).text
    off = submit(fresh, "/security", dict(action="disable", password=password, code=recovery[0]))
    assert "Two-factor login is off" in off.text
    assert login("asha@example.org").get("/security").status_code == 403


def test_eligible_students_hear_about_a_new_drive_once(world):
    with app.app_context():
        for name, cgpa in (("Fit", 9), ("Low", 5)):
            uid = person(name)
            db.session.get(Student, uid).cgpa = cgpa
            add(Document(user_id=uid, kind="image", content=b"x"))
            for level in required_levels:
                add(Education(student_id=uid, level=level, institute="C"))
        did = drive(world["acme"], "Fresh role")
        db.session.get(Drive, did).status = "pending"
        db.session.commit()
    boss = login("boss@example.org")

    def told():
        with app.app_context():
            rows = Notification.query.filter(Notification.message.startswith("New drive: Fresh role"))
            return [db.session.get(User, n.userId).name for n in rows]

    sent.clear()
    submit(boss, f"/drive/{did}/approved")
    assert "Fit" in told() and "Low" not in told()
    assert any(to == "fit@example.org" for to, _, _ in sent)
    before = told()
    with app.app_context():
        db.session.get(Drive, did).status = "pending"
        db.session.commit()
    submit(boss, f"/drive/{did}/approved")
    assert told() == before


def test_rescan_removes_only_infected_files(world, monkeypatch):
    server = fake_clamd()
    monkeypatch.setitem(app.config, "CLAMD_HOST", "127.0.0.1")
    monkeypatch.setitem(app.config, "CLAMD_PORT", server.getsockname()[1])
    with app.app_context():
        Document.query.delete()
        add(Document(user_id=world["asha"], kind="resume", content=b"%PDF EVIL"))
        add(Document(user_id=world["asha"], kind="image", content=b"fine"))
        db.session.commit()
        assert ops.rescan(False) == (2, [(world["asha"], "résumé")])
        assert Document.query.count() == 2
        sent.clear()
        ops.rescan(True)
        assert [d.kind for d in Document.query] == ["image"]
        assert sent and "malware scan" in sent[-1][2]
        server.close()
        monkeypatch.setitem(app.config, "CLAMD_PORT", 1)
        with pytest.raises(Exception, match="Stopped after 0 files"):
            ops.rescan(True)
        assert Document.query.count() == 1


def test_rejected_slot_form_keeps_input(world):
    with app.app_context():
        rid = add(Round(driveId=world["d1"], name="Form check")).id
        db.session.commit()
        before = Slot.query.count()
    form = dict(start="2030-01-01T10:00", minutes="1", count="2", venue="Kept Room")
    reply = submit(login("acme@example.org"), f"/rounds/{rid}/slots", form)
    assert reply.status_code == 400
    assert 'value="Kept Room"' in reply.text and "from 5 to 480" in reply.text
    with app.app_context():
        assert Slot.query.count() == before
