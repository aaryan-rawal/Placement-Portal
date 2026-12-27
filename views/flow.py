import csv, io, secrets
from datetime import date
from statistics import median, mean
from flask import Blueprint, abort, g, request, render_template, session
from email_validator import validate_email, EmailNotValidError
from extensions import limiter
from models import (
    db,
    Student,
    User,
    Company,
    Application,
    Drive,
    Round,
    Slot,
    History,
    SavedDrive,
    Offer,
    Evaluation,
    Organization,
    Membership,
    Revision,
    Document,
    GateState,
    BlockList,
    today,
    now,
)
from services.workflow import change, policy, record, accepted, recruiter, role, next_round
from services.booking import lock, aware, release
from services.notify import notify, mail, absolute
from views.common import access, approved, audit, finish, scope, field, number, listing
from views.auth import sign

bp = Blueprint("flow", __name__)


def day(key):
    try:
        return date.fromisoformat(field(key, 10))
    except ValueError:
        abort(400, description="Enter a valid date.")


@bp.post("/save/<int:i>")
@access("student")
def save(i):
    d = db.get_or_404(Drive, i)
    row = SavedDrive.query.filter_by(student_id=g.user.id, drive_id=i).first()
    if row:
        db.session.delete(row)
    elif d.open:
        db.session.add(SavedDrive(student_id=g.user.id, drive_id=i))
    else:
        abort(409)
    return finish("Bookmark removed." if row else "Drive saved.", "main.drives", saved=1)


@bp.get("/track/<int:i>")
@access()
def track(i):
    a = scope().filter(Application.id == i).first_or_404()
    events = History.query.filter_by(application_id=i).order_by(History.id).all()
    evaluations = (
        db.session.query(Evaluation, Round.name)
        .join(Round, Round.id == Evaluation.round_id)
        .filter(Evaluation.application_id == i)
        .order_by(Round.id)
        .all()
        if g.user.role != "student"
        else []
    )
    return render_template("track.html", a=a, events=events, evaluations=evaluations)


@bp.post("/withdraw/<int:i>")
@access("student")
def withdraw(i):
    a = scope().filter_by(id=i).with_for_update(of=Application).first_or_404()
    lock(Student, g.user.id)
    if a.status not in ("applied", "shortlisted", "waitlisted"):
        abort(409)
    release(i)
    a.status = "withdrawn"
    record(a, "Withdrawn")
    audit("Withdrew application", a)
    notify(a.drive.company_id, f"{g.user.name} withdrew from {a.drive.title}", f"/track/{i}")
    return finish("Application withdrawn.", "flow.track", i=i)


@bp.post("/issue/<int:i>")
@access("company")
def issue(i):
    a = scope().filter(Application.id == i).with_for_update(of=Application).first_or_404()
    category = field("category")
    start, deadline = day("start"), day("deadline")
    if not a.student.user.active or a.status != "selected" or a.offer:
        abort(409)
    if category not in ("Full-time", "Internship") or not today() <= deadline <= start:
        abort(400, description="The response deadline must fall between today and the joining date.")
    o = Offer(
        application_id=i,
        amount=number("amount", 1, 2147483647),
        category=category,
        terms=field("terms", 5000),
        deadline=deadline,
        start=start,
        issuer=a.drive.company.name,
        recipient=a.student.user.name,
    )
    db.session.add(o)
    record(a, "Offer issued")
    audit("Issued offer", a)
    notify(a.student_id, f"Offer for {a.drive.title} · reply by {deadline}", f"/track/{i}")
    return finish("Offer letter issued.", "flow.track", i=i)


@bp.post("/decide/<int:i>")
@access("student", "company")
def decide(i):
    a = scope().filter(Application.id == i).with_for_update(of=Application).first_or_404()
    lock(Student, a.student_id)
    o = a.offer
    decision = field("decision")
    if not o or o.state != "pending":
        abort(409)
    if g.user.role == "company":
        if decision != "revoked":
            abort(403)
    elif decision not in ("accepted", "declined"):
        abort(400)
    elif decision == "accepted":
        if a.drive.company.status != "approved" or not a.drive.company.user.active:
            abort(409)
        maximum = policy().max_accept
        if maximum and accepted(g.user.id) >= maximum:
            abort(409, description="Campus offer limit reached. Contact the placement office.")
    o.decision = decision
    record(a, "Offer " + decision)
    audit("Offer " + decision, a)
    notify(
        a.student_id if decision == "revoked" else a.drive.company_id,
        f"{a.drive.title} · offer {decision}",
        f"/track/{i}",
    )
    return finish("Offer " + decision + ".", "flow.track", i=i)


@bp.post("/batch")
@access("company")
def batch():
    ids = request.form.getlist("ids")
    if not 1 <= len(ids) <= 40 or not all(x.isascii() and x.isdigit() and len(x) < 10 for x in ids):
        abort(400, description="Select applicants from the table.")
    rows = (
        scope()
        .filter(Application.id.in_([int(x) for x in ids]))
        .order_by(Application.id)
        .with_for_update(of=Application)
        .all()
    )
    if len(rows) != len(ids):
        abort(403)
    action = field("action")
    if any(not a.student.user.active for a in rows):
        abort(409)
    if action == "compare":
        if len(rows) > 5:
            abort(400, description="Compare up to five applicants.")
        return render_template("compare.html", candidates=rows)
    if action not in ("shortlisted", "rejected", "waitlisted"):
        abort(400)
    for a in rows:
        change(a, action)
        audit("Batch " + action, a)
    return finish("Applications updated.", "main.applications")


@bp.post("/reschedule/<int:i>")
@access("student", "company")
def reschedule(i):
    s = Slot.query.filter_by(id=i).with_for_update(of=Slot).first_or_404()
    if not s.application or aware(s.startsAt) <= now():
        abort(409)
    a = s.application
    if g.user.role == "student":
        if s.studentId != g.user.id:
            abort(403)
        s.reschedule = field("reason", 250)
        action = "Reschedule requested"
        recipient = a.drive.company_id
    else:
        if a.drive.company_id != recruiter():
            abort(403)
        if not s.reschedule:
            abort(409)
        if field("decision") not in ("approve", "deny"):
            abort(400)
        recipient = a.student_id
        action = "Request declined · original slot retained"
        if field("decision") == "approve":
            action = "Request approved · please book a new slot"
            s.studentId = s.applicationId = None
        s.reschedule = None
    record(a, action)
    audit(action, s)
    notify(
        recipient,
        action + " · " + a.drive.title,
        "/interviews" if g.user.role == "company" else f"/drive/{a.drive_id}/interviews",
    )
    return (
        finish(action, "student.interviews")
        if g.user.role == "student"
        else finish(action, "company.rounds", i=a.drive_id)
    )


@bp.get("/panel")
@access("company")
def panel():
    approved()
    from services.workflow import owner

    org = owner(g.user.id)
    q = (
        Slot.query.join(Round)
        .join(Drive)
        .filter(Drive.company_id == org, Slot.interviewer == g.user.id)
        .order_by(db.case((Slot.endsAt > now(), 0), else_=1), Slot.startsAt)
    )
    return render_template("panel.html", page=listing(q))


@bp.post("/evaluate/<int:i>")
@access("company")
def evaluate(i):
    approved()
    from services.workflow import owner

    s = db.get_or_404(Slot, i)
    if s.round.drive.company_id != owner(g.user.id) or (
        role() == "interviewer" and s.interviewer != g.user.id
    ):
        abort(403)
    if not s.applicationId or aware(s.startsAt) > now():
        abort(409)
    a = Application.query.filter_by(id=s.applicationId).with_for_update(of=Application).first_or_404()
    if a.status != "shortlisted" or next_round(a) != s.round:
        abort(409)
    outcome = field("outcome")
    if outcome not in ("pass", "fail", "absent"):
        abort(400)
    score = None if outcome == "absent" else number("score", 1, 10)
    db.session.add(
        Evaluation(
            application_id=a.id,
            round_id=s.roundId,
            reviewer=g.user.id,
            score=score,
            outcome=outcome,
            notes=field("notes", 1500),
        )
    )
    record(a, s.round.name + " · " + outcome)
    audit("Interview " + outcome, s)
    if outcome != "pass":
        change(a, "rejected")
    else:
        r = next_round(a)
        notify(
            a.student_id,
            s.round.name
            + " passed. "
            + ("Next round · " + r.name if r else "Awaiting the hiring decision."),
            "/interviews",
        )
    return finish("Evaluation saved.", "flow.panel" if role() == "interviewer" else "main.applications")


@bp.route("/team", methods=["GET", "POST"])
@access("company")
def team():
    c = approved()
    incoming = Membership.query.filter_by(member=c.id).first()
    team = Membership.query.filter_by(org=c.id).all()
    if request.method == "GET":
        return render_template("team.html", incoming=incoming, team=team)
    action = field("action")
    lock(Company, c.id)
    if action == "invite":
        if incoming and incoming.accepted:
            abort(403)
        u = User.query.filter_by(
            role="company", verified=True, active=True, email=field("email", 254).lower()
        ).first_or_404()
        job = field("role")
        if job not in ("recruiter", "interviewer") or u.id == c.id:
            abort(400)
        if db.get_or_404(Company, u.id).status != "approved":
            abort(409)
        if (
            Membership.query.filter_by(member=u.id).first()
            or Membership.query.filter_by(org=u.id).first()
            or Drive.query.filter_by(company_id=u.id).first()
        ):
            abort(409, description="Invite an approved staff account without drives or memberships.")
        if not db.session.get(Organization, c.id):
            db.session.add(Organization(id=c.id))
            db.session.flush()
        db.session.add(Membership(org=c.id, member=u.id, role=job))
        notify(u.id, f"{c.name} invited you as {job}.", "/team")
    elif action == "accept" and incoming and not incoming.accepted:
        if (
            team
            or Drive.query.filter_by(company_id=c.id).first()
            or Membership.query.filter_by(member=incoming.org, accepted=True).first()
        ):
            abort(409, description="Only a separate staff account without drives or team members can join.")
        incoming.accepted = True
        notify(incoming.org, f"{c.user.name} joined the team.", "/team")
    elif action in ("remove", "decline"):
        m = Membership.query.filter_by(id=number("id", 1, 2147483647)).first_or_404()
        if m.org != c.id and m.member != c.id:
            abort(403)
        if m.accepted and Slot.query.filter(Slot.interviewer == m.member, Slot.endsAt > now()).first():
            abort(409, description="Reassign upcoming interviews first.")
        db.session.delete(m)
    else:
        abort(400)
    audit("Team " + action, c)
    return finish("Team updated.", "flow.team")


@bp.route("/office", methods=["GET", "POST"])
@access("admin")
def office():
    p = policy()
    if request.method == "GET":
        return render_template(
            "office.html",
            p=p,
            changes=Revision.query.all(),
            devices=listing(GateState.query.filter_by(kind="device",publicKey=None).order_by(GateState.id.desc())),
        )
    action = field("action")
    if action == "policy":
        p.max_accept = number("maximum", 0, 99)
        p.max_open = number("open", 0, 999)
        p.stop_applications = "stop" in request.form
        db.session.add(p)
        audit(
            "Policy · offers %s, applications %s, freeze %s"
            % (p.max_accept, p.max_open, p.stop_applications),
            p,
        )
    elif action in ("revoke", "recover"):
        row = (
            GateState.query.filter_by(id=number("id", 1, 2147483647), kind="device")
            .with_for_update()
            .first_or_404()
        )
        if row.id == session.get("device"):
            abort(409)
        block = BlockList.query.filter_by(scope=row.scope, kind="device", value=row.value)
        if action == "revoke":
            if not block.first():
                db.session.add(BlockList(scope=row.scope, kind="device", value=row.value))
            row.approved = False
        else:
            block.delete()
            row.fails = row.strikes = 0
            row.approved = False
        audit(action + " · " + field("reason", 70), row)
    elif action in ("publish", "return"):
        r = Revision.query.filter_by(id=number("id", 1, 2147483647)).with_for_update().first_or_404()
        c = r.company
        if action == "publish":
            if c.status != "approved" or not c.user.active:
                abort(409)
            for key, value in r.fields.items():
                if key == "hr":
                    c.user.name = value
                else:
                    setattr(c, key, value)
            if r.logo:
                doc = Document.query.filter_by(user_id=c.id, kind="image").first() or Document(
                    user_id=c.id, kind="image"
                )
                doc.content = r.logo
                db.session.add(doc)
            c.correction = None
        else:
            c.correction = field("reason", 300)
        audit(action + " profile revision", c)
        notify(c.id, c.correction or "Profile changes approved.", "/profile")
        db.session.delete(r)
    else:
        abort(400)
    return finish("Office settings updated.", "flow.office")


@bp.post("/import-students")
@access("admin")
@limiter.limit("5 per hour")
def students():
    data = request.form.get("csv", "")
    if request.files or not data.strip():
        abort(400)
    try:
        rows = list(csv.DictReader(io.StringIO(data.lstrip("\ufeff")), strict=True))
        if not 1 <= len(rows) <= 500:
            raise ValueError
        for row in rows:
            name = row["name"].strip()
            email = validate_email(row["email"].strip(), check_deliverability=False).normalized.lower()
            year = int(row["year"])
            branch = row["branch"].strip().upper()
            if (
                not 1900 <= year <= 2100
                or not 1 <= len(branch) <= 80
                or not 1 <= len(name) <= 100
                or "," in branch
                or "\0" in name + branch
            ):
                raise ValueError
            u = User(name=name, email=email, role="student", password="!setup-" + secrets.token_urlsafe(32))
            db.session.add(u)
            db.session.flush()
            db.session.add(Student(id=u.id, year=year, branch=branch))
            link = absolute("auth.reset", token=sign("reset", [u.id, u.version]))
            mail(
                email,
                "Set up your student account",
                "Set your password within 30 minutes or use Forgot password later.\n" + link,
            )
    except (KeyError, ValueError, AttributeError, TypeError, csv.Error, EmailNotValidError):
        db.session.rollback()
        abort(400, description="Check CSV format and values. No students were imported.")
    audit(f"Imported {len(rows)} students", g.user)
    return finish("Students imported. Setup links queued.", "flow.office")


def report():
    from collections import Counter, defaultdict

    q = scope().join(Student, Student.id == Application.student_id)
    year = request.args.get("year", type=int)
    branch = request.args.get("branch", "").strip()
    department = request.args.get("department", "").strip()
    degree = request.args.get("degree", "").strip()
    cohort = Student.query.join(User).filter(User.verified.is_(True), User.active.is_(True))
    for col, value in [
        (Student.details["Department"].as_string(), department),
        (Student.year, year),
        (Student.branch, branch),
        (Student.degree, degree),
    ]:
        if value:
            q = q.filter(col == value)
            cohort = cohort.filter(col == value)
    funnel = Counter()
    groups = defaultdict(list)
    people = set()
    for status, decision, category, amount, uid in q.outerjoin(
        Offer, Offer.application_id == Application.id
    ).with_entities(
        Application.status, Offer.decision, Offer.category, Offer.amount, Application.student_id
    ):
        funnel["Applied"] += 1
        funnel["Selected"] += status == "selected"
        funnel["Issued"] += bool(decision)
        funnel["Accepted"] += decision == "accepted"
        if decision == "accepted":
            groups[category].append(amount)
            if category == "Full-time":
                people.add(uid)
    salary = {
        k: [len(v), min(v), round(median(v), 2), round(mean(v), 2), max(v)] for k, v in groups.items()
    }
    rate = None
    if g.user.role == "admin":
        n = cohort.count()
        count = cohort.filter(Student.id.in_(people)).count()
        rate = f"{count} of {n} active verified students accepted full-time offers · {100 * count / n if n else 0:.1f}%"
    return dict(funnel=funnel, salary=salary, rate=rate)


@bp.get("/revisions/<int:i>/logo")
@access("admin")
def logo(i):
    from flask import Response

    r = db.get_or_404(Revision, i)
    if not r.logo:
        abort(404)
    return Response(r.logo, mimetype="image/jpeg")


@bp.get("/calendar.ics")
@access("student")
def calendar():
    from flask import Response

    def escape(value):
        return (
            value.replace("\\", "\\\\")
            .replace("\r", "")
            .replace("\n", "\\n")
            .replace(",", "\\,")
            .replace(";", "\\;")
        )

    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Placement Cell//Interviews//EN"]
    for s in Slot.query.filter(Slot.studentId == g.user.id, Slot.endsAt > now()):
        lines.extend(
            [
                "BEGIN:VEVENT",
                f"UID:interview-{s.id}-{g.user.id}@placement.local",
                f"DTSTAMP:{now():%Y%m%dT%H%M%SZ}",
                f"DTSTART:{aware(s.startsAt):%Y%m%dT%H%M%SZ}",
                f"DTEND:{aware(s.endsAt):%Y%m%dT%H%M%SZ}",
                "SUMMARY:" + escape(s.round.name + " · " + s.round.drive.title),
                "LOCATION:" + escape(s.venue),
                "END:VEVENT",
            ]
        )
    return Response(
        "\r\n".join(lines + ["END:VCALENDAR", ""]),
        mimetype="text/calendar",
        headers={"Content-Disposition": "attachment; filename=interviews.ics"},
    )


@bp.route("/resumes", methods=["GET", "POST"])
@access("student")
@limiter.limit("12 per minute", methods=["POST"])
def resumes():
    from models import ResumeChoice
    from views.common import attach

    q = ResumeChoice.query.filter_by(user_id=g.user.id)
    if request.method == "GET":
        return render_template("resumes.html", choices=q.order_by(ResumeChoice.id).all())
    lock(Student, g.user.id)
    action = field("action")
    if action == "save":
        if q.count() >= 5:
            abort(409, description="Remove a saved version first. You can keep five.")
        if not request.files.get("resume"):
            abort(400)
        doc = attach("resume", store=False)
        if not doc:
            abort(400)
        row = ResumeChoice(user_id=g.user.id, label=field("label", 60), content=doc.content, text=doc.text)
        db.session.add(row)
        db.session.flush()
    else:
        row = q.filter_by(id=number("id", 1, 2147483647)).first_or_404()
        if action == "remove":
            db.session.delete(row)
        elif action == "activate":
            activate(row.id)
        else:
            abort(400)
    audit("Résumé " + action, row)
    return finish("Résumé library updated.", "flow.resumes")


def activate(i):
    from models import ResumeChoice

    row = ResumeChoice.query.filter_by(user_id=g.user.id, id=i).first_or_404()
    doc = Document.query.filter_by(user_id=g.user.id, kind="resume").first() or Document(
        user_id=g.user.id, kind="resume"
    )
    doc.content, doc.text = row.content, row.text
    db.session.add(doc)
