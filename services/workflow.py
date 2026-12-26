from flask import abort, g
from models import (
    db,
    Membership,
    Company,
    Application,
    History,
    Evaluation,
    Round,
    Offer,
    PlacementPolicy,
    Student,
)
from services.booking import release, lock
from services.notify import notify


def member(uid):
    return Membership.query.filter_by(member=uid, accepted=True).first()


def owner(uid):
    m = member(uid)
    if m:
        c = m.organization.owner
        if not c.user.active or c.status != "approved":
            abort(403)
        return m.org
    return uid


def role():
    m = member(g.user.id)
    return m.role if m else "owner"


def recruiter():
    c = db.get_or_404(Company, g.user.id)
    if c.status != "approved" or role() == "interviewer":
        abort(403)
    return owner(c.id)


def record(a, event):
    db.session.add(History(application_id=a.id, event=event[:250]))


def policy():
    return db.session.get(PlacementPolicy, 1) or PlacementPolicy(
        id=1, max_open=0, max_accept=0, stop_applications=False
    )


def accepted(uid):
    return (
        Offer.query.join(Application)
        .filter(Application.student_id == uid, Offer.decision == "accepted")
        .count()
    )


def limit(uid):
    p = policy()
    if p.stop_applications and accepted(uid):
        return "Campus policy closes new applications after an accepted offer."
    if (
        p.max_open
        and Application.query.filter(
            Application.student_id == uid, Application.status.in_(["applied", "shortlisted", "waitlisted"])
        ).count()
        >= p.max_open
    ):
        return "You have reached the campus limit for active applications."
    return ""


def next_round(a):
    passed = db.select(Evaluation.round_id).filter_by(application_id=a.id, outcome="pass")
    return (
        Round.query.filter(Round.driveId == a.drive_id, Round.id.not_in(passed)).order_by(Round.id).first()
    )


def options(a):
    if a.status in ("withdrawn", "rejected", "selected"):
        return []
    result = ["rejected"]
    if a.status != "waitlisted":
        result.insert(0, "waitlisted")
    if a.status != "shortlisted":
        result.insert(0, "shortlisted")
    if not next_round(a) and (
        a.status == "shortlisted" or not Round.query.filter_by(driveId=a.drive_id).first()
    ):
        result.insert(0, "selected")
    return result


def change(a, status):
    if (
        not a.student.user.active
        or a.drive.status not in ("approved", "closed")
        or status not in options(a)
    ):
        abort(
            409,
            description="This transition is unavailable. Check the current stage and interview results.",
        )
    lock(Student, a.student_id)
    if status != "shortlisted":
        if release(a.id):
            notify(a.student_id, "Upcoming interview cancelled · " + a.drive.title, "/interviews")
    a.status = status
    record(a, status.capitalize())
    notify(a.student_id, f"{a.drive.title} · {status}", f"/track/{a.id}")
