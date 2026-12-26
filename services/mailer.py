"""Sends one email. Kept free of Flask imports so the RQ worker can load it alone."""

import os, smtplib, ssl, tempfile
from rq import get_current_job
from email.message import EmailMessage


def send(to, subject, body):
    try:
        _deliver(to, subject, body)
    except Exception as exc:
        raise RuntimeError(f"Mail delivery failed ({type(exc).__name__})") from None
def _deliver(to, subject, body):
    host = os.getenv("SMTP_HOST")
    if not host:
        if os.getenv("PORTAL_ENV") == "production" or os.getenv("RENDER"):
            raise RuntimeError("SMTP required")
        if get_current_job() is None:
            print(f"\n--- Email to {to} | {subject} ---\n{body}\n---", flush=True)
            return
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", prefix="portal-mail-", suffix=".txt", delete=False) as draft:
            draft.write(f"{to}\n{subject}\n{body}")
        print(f"Development email saved privately in {draft.name}", flush=True)
        return
    message = EmailMessage()
    message["From"] = os.getenv("MAIL_FROM", "placement@localhost")
    message["To"] = to
    message["Subject"] = " ".join(subject.split())
    message.set_content(body)
    with smtplib.SMTP(host, int(os.getenv("SMTP_PORT", "587")), timeout=10) as server:
        if os.getenv("SMTP_TLS", "on") != "off":
            server.starttls(context=ssl.create_default_context())
        if os.getenv("SMTP_USER"):
            server.login(os.getenv("SMTP_USER"), os.getenv("SMTP_PASSWORD", ""))
        server.send_message(message)
