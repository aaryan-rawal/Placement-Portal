from unittest.mock import Mock
import pytest
from app import app
from services import mailer
from services.notify import deliver
def test_queue_description(monkeypatch):
    queue = Mock()
    monkeypatch.setitem(app.extensions, "mailQueue", queue)
    with app.app_context():
        deliver("test@example.org", "Confirm", "verification-token")
    assert queue.enqueue.call_args.kwargs["description"] == "Deliver portal email"
def test_provider_error(monkeypatch):
    monkeypatch.setenv("SMTP_HOST", "localhost")
    monkeypatch.setattr(mailer.smtplib, "SMTP", Mock(side_effect=OSError("private-address")))
    with pytest.raises(RuntimeError, match=r"^Mail delivery failed \(OSError\)$"):
        mailer.send("test@example.org", "Subject", "verification-token")
def test_worker_preview(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("SMTP_HOST", raising=False)
    monkeypatch.setattr(mailer, "get_current_job", lambda: object())
    monkeypatch.setattr(mailer.tempfile, "tempdir", str(tmp_path))
    mailer.send("test@example.org", "Subject", "verification-token")
    output = capsys.readouterr().out
    assert "test@example.org" not in output and "verification-token" not in output
    assert "verification-token" in next(tmp_path.glob("portal-mail-*.txt")).read_text()
