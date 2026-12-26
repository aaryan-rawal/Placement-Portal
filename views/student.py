from flask import Blueprint, abort, request, flash, render_template, g
from sqlalchemy import func
from extensions import limiter
from models import db, Student, Drive, Education, Application, Round, Slot, levels, required_levels, now
from services.booking import book, lock, aware, when, Refused
from services.notify import notify
from views.common import field, number, go, access, audit, finish, scope, listing, keeps_input, bad
from views.shared import show_profile

from services.workflow import limit, record, next_round

bp = Blueprint("student", __name__)


@bp.post("/education")
@access("student")
@keeps_input(show_profile)
def education():
    i = number("id", 1, 2147483647, False)
    e = (
        Education.query.filter_by(id=i, student_id=g.user.id).first_or_404()
        if i
        else Education(student_id=g.user.id)
    )
    remove = i and request.form.get("remove")
    level = None if remove else field("level", 80)
    if (
        i
        and e.level in required_levels
        and level != e.level
        and Education.query.filter_by(student_id=g.user.id, level=e.level).count() == 1
    ):
        flash(f"Keep at least one {e.level} record.", "warning")
        return go("main.profile", edit=1)
    if remove:
        db.session.delete(e)
    else:
        if level not in levels:
            bad("level", "Choose a qualification from the list.")
        e.level = level
        e.institute = field("institute", 150)
        e.board = field("board", 150, False)
        e.specialization = field("specialization", 120, False)
        e.score = field("score", 30, False)
        e.start = number("start", required=False)
        e.end = number("end", required=False)
        if e.start and e.end and e.start > e.end:
            bad("end", "The end year cannot be before the start year.")
        db.session.add(e)
    return finish("Education updated.", "main.profile", edit=1)


@bp.get("/history")
@access("student")
def history():
    q = scope()
    counts = dict(
        q.with_entities(Application.status, func.count(Application.id)).group_by(Application.status).all()
    )
    return render_template("history.html", page=listing(q.order_by(Application.id.desc())), counts=counts)


@bp.post("/drive/<int:i>/apply")
@access("student")
def apply(i):
    d = Drive.query.filter_by(id=i).with_for_update(of=Drive).first_or_404()
    lock(Student, g.user.id)
    reason = d.reason(db.session.get(Student, g.user.id)) or limit(g.user.id)
    if reason:
        flash(reason, "warning")
        return go("main.detail", i=i)
    choice = number("choice", 1, 2147483647, False)
    if choice:
        from views.flow import activate

        activate(choice)
    a = Application(student_id=g.user.id, drive_id=i)
    db.session.add(a)
    db.session.flush()
    record(a, "Applied")
    audit("Applied", a)
    notify(d.company_id, f"{g.user.name} applied to {d.title}", f"/applications?drive={i}")
    return finish("Application submitted.", "main.applications")


@bp.get("/interviews")
@access("student")
def interviews():
    shortlisted = Application.query.filter_by(student_id=g.user.id, status="shortlisted").all()
    invited = [r.id for a in shortlisted if (r := next_round(a))]
    mine = Slot.query.filter_by(studentId=g.user.id).order_by(Slot.startsAt).all()
    booked = {s.roundId for s in mine}
    rounds = []
    for r in Round.query.filter(Round.id.in_(invited)).order_by(Round.id):
        d = r.drive
        if r.id in booked or d.status not in ("approved", "closed") or d.company.status != "approved":
            continue
        rounds.append((r, [s for s in r.slots if not s.applicationId and aware(s.startsAt) > now()]))
    upcoming = [s for s in mine if aware(s.endsAt) > now()]
    startable = {s.id for s in upcoming if aware(s.startsAt) > now()}
    from datetime import timedelta
    from models import today
    from zoneinfo import ZoneInfo

    days = [
        (day, [s for s in upcoming if aware(s.startsAt).astimezone(ZoneInfo("Asia/Kolkata")).date() == day])
        for day in (today() + timedelta(days=n) for n in range(7))
    ]
    return render_template("interviews.html", days=days, mine=upcoming, rounds=rounds, startable=startable)


@bp.post("/slots/<int:i>/book")
@access("student")
@limiter.limit("30 per minute")
def bookSlot(i):
    try:
        slot = book(g.user.id, i)
    except Refused as problem:
        db.session.rollback()
        flash(str(problem), "warning")
        return go("student.interviews")
    d = slot.round.drive
    text = f"{slot.round.name} for {d.title} on {when(slot.startsAt)}"
    notify(g.user.id, "Interview booked: " + text + " · " + slot.venue, "/interviews")
    notify(d.company_id, f"{g.user.name} booked {text}", f"/drive/{d.id}/interviews")
    record(slot.application, "Booked " + text)
    audit("Booked interview slot", slot)
    return finish("Interview slot booked.", "student.interviews")


@bp.post("/slots/<int:i>/release")
@access("student")
def releaseSlot(i):
    lock(Student, g.user.id)
    slot = Slot.query.filter_by(id=i, studentId=g.user.id).populate_existing().first_or_404()
    if aware(slot.startsAt) <= now():
        abort(409)
    d = slot.round.drive
    notify(
        d.company_id,
        f"{g.user.name} released {slot.round.name} for {d.title} on {when(slot.startsAt)}",
        f"/drive/{d.id}/interviews",
    )
    record(slot.application, "Released " + slot.round.name)
    slot.applicationId = slot.studentId = slot.reschedule = None
    audit("Released interview slot", slot)
    return finish("Slot released.", "student.interviews")
