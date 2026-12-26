import os, tempfile
from pathlib import Path
import pytest

tmp = tempfile.TemporaryDirectory()
os.environ.update(
    DATABASE_URL=os.getenv("PORTAL_TEST_DB", "sqlite:///" + (Path(tmp.name) / "test.db").as_posix()),
    REDIS_URL=os.getenv("PORTAL_TEST_REDIS", ""),
    PORTAL_ENV="testing",
    SECRET_KEY="test" * 10,
    ADMIN_GATE_PIN="11112222",
    COMPANY_GATE_PIN="33334444",
    TRUSTED_PROXY_HOPS="0",
)
for name in ("RENDER", "SMTP_HOST", "CLAMD_HOST", "BASE_URL", "BACKUP_KEY", "ADMIN_TOTP_REQUIRED"):
    os.environ.pop(name, None)

from flask_migrate import upgrade, downgrade
from app import app
from extensions import limiter
from models import db
import services.notify

sent = []


@pytest.fixture(autouse=True)
def outbox(monkeypatch):
    """Capture emails instead of delivering them."""
    sent.clear()
    monkeypatch.setattr(
        services.notify, "deliver", lambda to, subject, body: sent.append((to, subject, body))
    )
    return sent


@pytest.fixture(scope="module", autouse=True)
def database():
    """Each test module starts from an empty, freshly migrated database."""
    app.config["TESTING"] = True
    with app.app_context():
        downgrade(revision="base")
        upgrade()
        limiter.reset()
    yield
    with app.app_context():
        db.session.remove()
        db.engine.dispose()
