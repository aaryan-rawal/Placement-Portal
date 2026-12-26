from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from flask import Blueprint, abort, request, flash, render_template, g
from sqlalchemy import func
from models import db, User, Student, Company, Drive, Application, Round, Slot, now, today
from services.booking import lock, when, aware
from services.notify import notify
from views.common import (
    field,
    number,
    score,
    go,
    access,
    audit,
    finish,
    scope,
    approved,
    stages,
    keeps_input,
    bad,
)

from services.workflow import recruiter, change, next_round
from models import Membership

bp = Blueprint("company", __name__)


@bp.route("/drive/new", methods=["GET", "POST"])
@bp.route("/drive/<int:i>/edit", methods=["GET", "POST"])
@access("company")
@keeps_input(
    lambda i=None: render_template(
        "edit.html", d=db.get_or_404(Drive, i) if i else Drive(company_id=recruiter())
    )
)
def edit(i=None):
    approved()
    d = (
        Drive.query.filter_by(id=i, company_id=recruiter()).with_for_update(of=Drive).first_or_404()
        if i
        else Drive(company_id=recruiter())
    )
    if i and (d.status == "closed" or Application.query.filter_by(drive_id=i).first()):
        abort(409)
    if request.method == "POST":
        d.title = field("title", 120)
        d.description = field("description", 5000)
        d.location = field("location", 120)
        d.salary = field("salary", 80, False)
        d.pay = number("pay", 0, 2147483647, False)
        d.period = field("period", 10, False) or "year"
        if d.period not in ("year", "month"):
            abort(400)
        if d.pay is not None:
            d.salary = f"₹{d.pay:,} / {d.period}"
        d.correction = None
        d.kind = field("kind", 32)
        d.skills = field("skills", 500, False)
        d.cgpa = score()
        d.year = number("year", required=False)
        d.branches = ",".join(
            b.strip().upper() for b in field("branches", 500, False).split(",") if b.strip()
        )
        if len(d.branches) > 500:
            bad("branches", "The branch list is too long.")
        if d.branches == "ALL":
            d.branches = ""
        try:
            d.deadline = date.fromisoformat(field("deadline"))
        except ValueError:
            bad("deadline", "Enter a valid date.")
        if d.deadline < today():
            bad("deadline", "Choose today or a later date.")
        d.status = "pending"
        db.session.add(d)
        db.session.flush()
        audit("Submitted for review", d)
        for officer in User.query.filter_by(role="admin", active=True):
            notify(officer.id, f"Drive awaiting review: {d.title}", f"/drive/{d.id}")
        return finish("Drive submitted for approval.", "main.detail", i=d.id)
    return render_template("edit.html", d=d)


@bp.post("/applications/<int:i>")
@access("company")
def update(i):
    approved()
    a = scope().filter(Application.id == i).with_for_update(of=Application).first_or_404()
    status = field("status")
    if status not in stages:
        abort(400)
    audit(a.status + " → " + status, a)
    change(a, status)
    return finish("Applicant status updated.", "main.applications", drive=a.drive_id)


@bp.post("/drive/<int:i>/<any(delete,close):action>")
@access("company")
def manageDrive(i, action):
    approved()
    d = Drive.query.filter_by(id=i).with_for_update(of=Drive).first_or_404()
    if d.company_id != recruiter():
        abort(403)
    if action == "delete":
        if Application.query.filter_by(drive_id=i).first():
            abort(409)
        db.session.delete(d)
    else:
        if d.status != "approved":
            abort(409)
        d.status = "closed"
    audit(action, d)
    return finish("Drive updated.", "main.drives")


def showRounds(i=None, driveId=None):
    if driveId is None:
        driveId = i
    d = ownDrive(driveId)
    found = Round.query.filter_by(driveId=d.id).order_by(Round.id).all()
    return render_template(
        "rounds.html",
        d=d,
        rounds=found,
        staff=[d.company]
        + [
            m.company
            for m in Membership.query.filter_by(org=d.company_id, accepted=True)
            if m.company.user.active and m.company.status == "approved"
        ],
    )


def showSlotForm(i):
    return showRounds(driveId=db.get_or_404(Round, i).driveId)


def ownDrive(i):
    d = db.get_or_404(Drive, i)
    if g.user.role == "company":
        approved()
        if d.company_id != recruiter():
            abort(403)
    return d


def requireLive(d):
    if d.status not in ("approved", "closed"):
        abort(409)


@bp.get("/drive/<int:i>/interviews")
@access("company", "admin")
def rounds(i):
    return showRounds(i)


@bp.post("/drive/<int:i>/rounds")
@access("company")
@keeps_input(showRounds)
def addRound(i):
    d = ownDrive(i)
    requireLive(d)
    lock(Drive, i)
    name = " ".join(field("name", 80).split())
    if Round.query.filter_by(driveId=i, name=name).first():
        flash("This drive already has a round with that name.", "warning")
        return go("company.rounds", i=i)
    r = Round(driveId=i, name=name)
    db.session.add(r)
    db.session.flush()
    audit("Added interview round", r)
    return finish("Round added. Now add its slots.", "company.rounds", i=i)


@bp.post("/rounds/<int:i>/slots")
@access("company")
@keeps_input(showSlotForm)
def addSlots(i):
    r = db.get_or_404(Round, i)
    d = ownDrive(r.driveId)
    requireLive(d)
    try:
        start = datetime.fromisoformat(field("start", 16))
    except ValueError:
        bad("start", "Enter a valid date and time.")
    if start.tzinfo:
        bad("start", "Enter the time in IST, without a timezone.")
    start = start.replace(tzinfo=ZoneInfo("Asia/Kolkata")).astimezone(timezone.utc)
    minutes = number("minutes", 5, 480)
    total = number("count", 1, 30)
    venue = " ".join(field("venue", 200).split())
    if not now() < start < now() + timedelta(days=366):
        flash("Choose a start time in the future, within a year.", "warning")
        return go("company.rounds", i=d.id)
    end = start + timedelta(minutes=minutes * total)
    lock(Company, d.company_id)
    interviewer = number("interviewer", 1, 2147483647, False) or g.user.id
    if (
        interviewer != d.company_id
        and not Membership.query.filter_by(org=d.company_id, member=interviewer, accepted=True).first()
    ):
        abort(403)
    staff = db.get_or_404(Company, interviewer)
    if not staff.user.active or staff.status != "approved":
        abort(409)
    clash = (
        Slot.query.join(Round, Round.id == Slot.roundId)
        .join(Drive, Drive.id == Round.driveId)
        .filter(
            Drive.company_id == d.company_id,
            db.or_(func.lower(Slot.venue) == venue.lower(), Slot.interviewer == interviewer),
            Slot.startsAt < end,
            Slot.endsAt > start,
        )
        .first()
    )
    if clash:
        db.session.rollback()
        flash("That interviewer, venue or meeting link already has a slot in this time range.", "warning")
        return go("company.rounds", i=r.driveId)
    for n in range(total):
        begin = start + timedelta(minutes=minutes * n)
        db.session.add(
            Slot(
                interviewer=interviewer,
                roundId=r.id,
                startsAt=begin,
                endsAt=begin + timedelta(minutes=minutes),
                venue=venue,
            )
        )
    notify(interviewer, "Interview schedule added · " + d.title, "/panel")
    for a in Application.query.filter_by(drive_id=d.id, status="shortlisted"):
        if next_round(a) != r:
            continue
        notify(a.student_id, f"Book your {r.name} slot for {d.title}", "/interviews")
    audit(f"Added {total} interview slots", r)
    return finish("Slots added.", "company.rounds", i=d.id)


@bp.post("/slots/<int:i>/cancel")
@access("company")
def cancelSlot(i):
    slot = db.get_or_404(Slot, i)
    d = ownDrive(slot.round.driveId)
    if slot.startsAt and aware(slot.startsAt) <= now():
        abort(409)
    if slot.studentId:
        lock(Student, slot.studentId)
        notify(
            slot.studentId,
            f"Interview cancelled: {slot.round.name} for {d.title} on {when(slot.startsAt)}",
            "/interviews",
        )
    if slot.application:
        from services.workflow import record

        record(slot.application, "Interview cancelled · " + slot.round.name)
    audit("Cancelled interview slot", slot)
    db.session.delete(slot)
    return finish("Slot cancelled.", "company.rounds", i=d.id)


@bp.post("/slots/<int:i>/assign")
@access("company")
def assign(i):
    org = recruiter()
    lock(Company, org)
    s = Slot.query.filter_by(id=i).with_for_update(of=Slot).first_or_404()
    if s.round.drive.company_id != org:
        abort(403)
    if aware(s.startsAt) <= now():
        abort(409)
    uid = number("interviewer", 1, 2147483647)
    if uid != org and not Membership.query.filter_by(member=uid, org=org, accepted=True).first():
        abort(403)
    c = db.get_or_404(Company, uid)
    if not c.user.active or c.status != "approved":
        abort(409)
    if Slot.query.filter(
        Slot.id != i, Slot.interviewer == uid, Slot.startsAt < s.endsAt, Slot.endsAt > s.startsAt
    ).first():
        abort(409, description="Interviewer already scheduled.")
    s.interviewer = uid
    audit(f"Assigned interviewer #{uid}", s)
    notify(uid, "Interview assigned · " + when(s.startsAt), "/panel")
    return finish("Interview assigned.", "company.rounds", i=s.round.driveId)
