import pytest
from werkzeug.security import generate_password_hash
from app import app
from extensions import limiter
from models import db, User, Company, BlockList, GateState, GateIp, GateFail
from views.common import colleagues
from helpers import submit, unlock


@pytest.fixture(autouse=True)
def clean(database):
    with app.app_context():
        BlockList.query.delete()
        GateState.query.delete()
        GateIp.query.delete()
        GateFail.query.delete()
        db.session.commit()
        limiter.reset()


@pytest.mark.parametrize(
    "role,pin,wrong", [("admin", "11112222", "33334444"), ("company", "33334444", "11112222")]
)
def test_pin_first(role, pin, wrong):
    c = app.test_client()
    root = "/" + role
    page = c.get(root)
    assert page.status_code == 200 and "8-digit access PIN" in page.text
    assert "device.js" not in page.text and "Verify this device" not in page.text
    assert c.get(root + "/login").status_code == 302
    assert "Wrong PIN" in submit(c, root, {"password": wrong}).text
    assert "Sign in" in submit(c, root, {"password": pin}).text
    assert c.get(root + "/login").status_code == 200
    assert c.get(root + "/device").status_code == 404
    assert c.get("/admin/register").status_code in (302, 404)
    with c.session_transaction() as session:
        session["gate_" + role] = 1
    assert "8-digit access PIN" in c.get(root).text


def test_browser_lockout_is_scoped():
    c = app.test_client()
    c.get("/company")
    for _ in range(3):
        response = submit(c, "/company", {"password": "00000000"})
    assert "has been blocked" in response.text
    assert "has been blocked" in c.get("/company", follow_redirects=True).text
    assert "8-digit access PIN" in c.get("/admin").text
    assert "8-digit access PIN" in app.test_client().get("/company").text
    with app.app_context():
        assert GateIp.query.filter_by(flagged=True).count() == 1


def test_direct_registration_and_admin_provisioning():
    c = app.test_client()
    assert c.get("/company/register").status_code == 302
    unlock(c, "company")
    assert c.get("/company/register").status_code == 200
    unlock(c, "admin")
    assert c.get("/admin/register").status_code == 404


def test_manual_block_ends_a_signed_in_session():
    c = app.test_client()
    with app.app_context():
        u = User(
            name="A",
            email="a@gate.test",
            role="admin",
            verified=True,
            password=generate_password_hash("testing-only-123"),
        )
        db.session.add(u)
        db.session.commit()
    unlock(c, "admin")
    submit(c, "/admin/login", dict(email="a@gate.test", password="testing-only-123"))
    assert c.get("/dashboard").status_code == 200
    with app.app_context():
        row = GateState.query.one()
        db.session.add(BlockList(scope="admin", kind="device", value=row.value))
        db.session.commit()
    assert c.get("/dashboard").status_code == 302
    with c.session_transaction() as s:
        assert "uid" not in s


def test_names_and_domains_do_not_grant_team_access():
    with app.app_context():
        made = []
        for name, email in [("Acme", "a@acme.test"), ("acme", "b@acme.test"), ("Acme", "c@other.test")]:
            u = User(name="HR", email=email, role="company", password=generate_password_hash("x" * 12))
            db.session.add(u)
            db.session.flush()
            made.append(Company(id=u.id, name=name, status="approved"))
            db.session.add(made[-1])
        db.session.commit()
        assert sorted(colleagues(made[0])) == [made[0].id]
