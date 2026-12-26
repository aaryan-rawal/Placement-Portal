import re
from app import app
from models import User
from conftest import sent

password = "testing-only-123"


def submit(c, path, data=None):
    page = c.get("/login", follow_redirects=True)
    token = re.search('name="csrf_token" value="([^"]+)"', page.text)[1]
    return c.post(path, data={"csrf_token": token, **(data or {})}, follow_redirects=True)


def link(kind, to):
    """The newest emailed link of a kind, as a local path."""
    for address, _, body in reversed(sent):
        found = re.search(rf"(/{kind}/[\w.\-]+)", body)
        if address == to.lower() and found:
            return found[1]
    raise AssertionError(f"No {kind} link sent to {to}")


def unlock(c, role):
    c.get("/" + role)
    submit(c, "/" + role, {"password": "11112222" if role == "admin" else "33334444"})


def login(email, pwd=password):
    c = app.test_client()
    with app.app_context():
        u = User.query.filter_by(email=email.lower()).first()
        role = u.role if u else "student"
    path = "/login"
    if role != "student":
        unlock(c, role)
        path = f"/{role}/login"
    submit(c, path, dict(email=email, password=pwd))
    return c
