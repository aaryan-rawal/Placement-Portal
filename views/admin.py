import io
from flask import current_app, Blueprint, abort, render_template, g, send_file
from sqlalchemy import select
from extensions import limiter
from models import db, User, Student, Company, Drive, Application, Audit, Notification, today
from services.booking import when, releaseAll
from services.csvsafe import build
from services.notify import notify
from views.common import field, access, audit, finish, gaps, listing

bp = Blueprint("admin", __name__)


@bp.get("/blacklist")
@access("admin")
def blacklist():
    page = listing(User.query.filter_by(active=False).order_by(User.role, User.name, User.id))
    ids = [u.id for u in page.items]
    profiles = {
        p.id: p for model in (Company, Student) for p in model.query.filter(model.id.in_(ids)).all()
    }
    return render_template("blocked.html", page=page, profiles=profiles)


@bp.post("/people/<int:i>/<action>")
@access("admin")
def manage(i, action):
    u = User.query.filter_by(id=i).with_for_update(of=User).first_or_404()
    if u.role == "admin":
        abort(403)
    if action in ("block", "restore"):
        u.active = action == "restore"
        u.version += 1
    elif action == "delete":
        if u.active or field("confirm") != "DELETE":
            abort(409)
        db.session.delete(u)
    elif action in ("approved", "rejected") and u.role == "company":
        c = db.get_or_404(Company, i)
        if action == "approved" and (not u.active or gaps(c)):
            abort(409)
        c.correction = field("reason", 300) if action == "rejected" else None
        c.status = action
        if c.correction:
            audit(("Rejected · " + c.correction)[:100], c)
        notify(i, f"Your company profile was {action}", "/profile")
        if action == "rejected":
            for drive in Drive.query.filter_by(company_id=i, status="approved").all():
                drive.status = "closed"
                audit("Closed after company rejection", drive)
    else:
        abort(400)
    if action in ("block", "rejected"):
        for studentId in releaseAll(u.id, u.role):
            notify(studentId, "An upcoming interview of yours was cancelled", "/interviews")
    audit(action, u)
    return finish("Account updated.", "main.people", role=u.role)


@bp.get("/activity")
@access("admin")
def activity():
    page = listing(Audit.query.order_by(Audit.id.desc()))
    actors = User.query.filter(User.id.in_([x.actor for x in page.items]))
    return render_template("activity.html", page=page, names={u.id: u.name for u in actors})


@bp.post("/drive/<int:i>/<any(approved,rejected):action>")
@access("admin")
def reviewDrive(i, action):
    d = Drive.query.filter_by(id=i).with_for_update(of=Drive).first_or_404()
    if d.status != "pending" or (
        action == "approved"
        and (d.deadline < today() or not d.company.user.active or d.company.status != "approved")
    ):
        abort(409)
    d.correction = field("reason", 300) if action == "rejected" else None
    d.status = action
    if d.correction:
        audit(("Rejected · " + d.correction)[:100], d)
    if action == "approved":
        if current_app.testing or not current_app.extensions.get("mailQueue"):
            announce(d)
    notify(d.company_id, f"Your drive {d.title} was {action}", f"/drive/{d.id}")
    audit(action, d)
    response = finish("Drive updated.", "main.drives")
    queue = current_app.extensions.get("mailQueue")
    if queue and not current_app.testing and action == "approved":
        from rq import Retry

        try:
            queue.enqueue("views.admin.broadcast", i, retry=Retry(max=3, interval=[10, 60, 300]))
        except Exception:
            current_app.logger.exception("Queue unavailable")
            announce(d)
            db.session.commit()
            from services.notify import flush

            flush()
    return response


def broadcast(i):
    from app import app
    from services.notify import flush

    with app.app_context():
        d = Drive.query.filter_by(id=i).with_for_update(of=Drive).first()
        if d and d.open:
            announce(d)
            db.session.commit()
            flush()


def announce(d):
    """Notify each student who can apply right now, once per drive."""
    message = f"New drive: {d.title} at {d.company.name}, apply by {d.deadline:%d %b %Y}"[:300]
    link = f"/drive/{d.id}"
    skip = set(
        db.session.scalars(
            select(Notification.userId).where(Notification.link == link, Notification.message == message)
        )
    )
    skip.update(db.session.scalars(select(Application.student_id).where(Application.drive_id == d.id)))
    from services.workflow import limit

    students = Student.query.join(User, User.id == Student.id).filter(
        User.active.is_(True), User.verified.is_(True)
    )
    for s in students:
        if s.id not in skip and not d.reason(s) and not limit(s.id):
            notify(s.id, message, link)


@bp.post("/export/<any(applications,students):kind>")
@access("admin")
@limiter.limit("10 per minute")
def export(kind):
    if kind == "applications":
        header = [
            "Application",
            "Student",
            "Email",
            "Branch",
            "CGPA",
            "Year",
            "Company",
            "Role",
            "Status",
            "Applied",
        ]
        rows = [
            (
                a.id,
                a.student.user.name,
                a.student.user.email,
                a.student.branch,
                a.student.cgpa,
                a.student.year,
                a.drive.company.name,
                a.drive.title,
                a.status,
                when(a.created),
            )
            for a in Application.query.order_by(Application.id)
        ]
    else:
        header = [
            "Student",
            "Name",
            "Email",
            "College",
            "Degree",
            "Branch",
            "CGPA",
            "Year",
            "Skills",
            "Placed",
        ]
        from models import Offer

        placed = set(
            db.session.scalars(
                select(Application.student_id)
                .join(Offer)
                .where(Offer.decision == "accepted", Offer.category == "Full-time")
            )
        )
        rows = [
            (
                s.id,
                s.user.name,
                s.user.email,
                s.college,
                s.degree,
                s.branch,
                s.cgpa,
                s.year,
                s.skills,
                "Yes" if s.id in placed else "No",
            )
            for s in Student.query.order_by(Student.id)
        ]
    db.session.add(Audit(actor=g.user.id, action=f"Exported {len(rows)} {kind}", target="CSV"))
    db.session.commit()
    return send_file(
        io.BytesIO(build(header, rows)),
        mimetype="text/csv",
        as_attachment=True,
        download_name=f"{kind}-{today().isoformat()}.csv",
    )
