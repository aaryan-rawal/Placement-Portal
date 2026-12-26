"""In-app notifications plus email. Email is released only after the database commit."""

from flask import current_app, g, url_for
from rq import Retry
from models import db, Notification, User
from services import mailer


def absolute(endpoint, **values):
    base = current_app.config["BASE_URL"]
    if base:
        return base + url_for(endpoint, **values)
    return url_for(endpoint, _external=True, **values)


def mail(to, subject, body):
    if "outbox" not in g:
        g.outbox = []
    g.outbox.append((to, subject, body))


def notify(userId, message, link):
    user = db.session.get(User, userId)
    if not user or not user.active:
        return
    message = message[:300]
    db.session.add(Notification(userId=userId, message=message, link=link))
    base = current_app.config["BASE_URL"]
    mail(user.email, "Placement Portal: " + message, message + ("\n\n" + base + link if base else ""))


def deliver(to, subject, body):
    queue = current_app.extensions.get("mailQueue")
    try:
        if queue:
            queue.enqueue(
                "services.mailer.send",
                to,
                subject,
                body,
                description="Deliver portal email",
                retry=Retry(max=3, interval=[10, 60, 300]),
                result_ttl=0,
                failure_ttl=86400,
            )
        else:
            mailer.send(to, subject, body)
    except Exception:
        # The action is already saved; a mail or Redis fault must not turn it into an error page.
        current_app.logger.error("Email could not be queued or sent")


def flush():
    for item in g.pop("outbox", []):
        deliver(*item)
