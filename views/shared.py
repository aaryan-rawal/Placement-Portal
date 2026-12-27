import io, json, math
from urllib.parse import urlsplit
from flask import Blueprint, abort, current_app, request, flash, render_template, g, send_file
from sqlalchemy import select, func, or_
from redis.exceptions import RedisError
from email_validator import validate_email, EmailNotValidError
from extensions import limiter
from models import db, User, Student, Company, Drive, Education, Application, Document, Notification, today
from services.match import resumeText, score
from views.common import (
    student_fields,
    company_fields,
    field,
    number,
    score as cgpaScore,
    go,
    access,
    finish,
    attach,
    active_drives,
    scope,
    approved,
    gaps,
    metrics,
    listing,
    keeps_input,
    bad,
)

from services.workflow import recruiter, limit, role as team_role
from models import SavedDrive, Membership, Revision

bp = Blueprint("main", __name__)


@bp.get("/")
def index():
    if g.user:
        return go("main.dashboard")
    open_now = active_drives().order_by(Drive.deadline, Drive.id).limit(5).all()
    return render_template("auth.html", mode="home", open_now=open_now)


@bp.get("/dashboard")
@access()
def dashboard():
    role = g.user.role
    if role == "company" and db.get_or_404(Company, g.user.id).status != "approved":
        return go("main.profile")
    profile = (
        db.session.get(Student if role == "student" else Company, g.user.id) if role != "admin" else None
    )
    if role == "company" and team_role() == "interviewer":
        return go("flow.panel")
    q = scope()
    drives = active_drives() if role == "student" else Drive.query
    if role == "company":
        org = recruiter()
        profile = db.get_or_404(Company, org)
        drives = drives.filter_by(company_id=org)
    counts = dict(
        q.with_entities(Application.status, func.count(Application.id)).group_by(Application.status).all()
    )
    cards = [
        ("Applications", sum(counts.values()), "main.applications"),
        ("Shortlisted", counts.get("shortlisted", 0), "main.applications"),
        ("Selected", counts.get("selected", 0), "main.applications"),
    ]
    if role == "admin":
        cards = [
            ("Company reviews", Company.query.filter_by(status="pending").count(), "main.people"),
            ("Drive reviews", drives.filter_by(status="pending").count(), "main.drives"),
            cards[0],
            cards[-1],
        ]
    else:
        cards.insert(
            0, ("Open drives" if role == "student" else "Your drives", drives.count(), "main.drives")
        )
    if role == "student":
        drives = drives.filter(
            Drive.id.not_in(select(Application.drive_id).filter_by(student_id=g.user.id))
        )
    recent = drives.order_by(Drive.deadline if role == "student" else Drive.id.desc()).limit(5).all()
    if role == "student":
        cards = cards[1:] + [("Rejected", counts.get("rejected", 0), "main.applications")]
    from models import Offer, Slot, now

    tasks = []
    if role == "student":
        for a in (
            q.join(Offer)
            .filter(Offer.decision == "pending", Offer.deadline >= today())
            .order_by(Offer.deadline)
            .limit(4)
        ):
            tasks.append((f"Reply by {a.offer.deadline} · {a.drive.title}", f"/track/{a.id}"))
        from services.booking import when

        for slot in (
            Slot.query.filter(Slot.studentId == g.user.id, Slot.startsAt > now())
            .order_by(Slot.startsAt)
            .limit(3)
        ):
            tasks.append((slot.round.name + " · " + when(slot.startsAt), "/interviews"))
    if role == "admin" and Revision.query.count():
        tasks.append(("Review company profile changes", "/office"))
    if role == "company":
        for a in q.filter(Application.status == "selected", ~Application.offer.has()).limit(5):
            tasks.append(("Issue offer · " + a.student.user.name, f"/track/{a.id}"))
    return render_template(
        "dashboard.html",
        tasks=tasks,
        cards=cards,
        profile=profile,
        counts=counts,
        recent=recent,
        totals=metrics() if role == "admin" else {},
        latest=q.order_by(Application.id.desc()).limit(5).all() if role != "company" else [],
        missing=gaps(profile) if role == "company" else [],
    )


def show_profile():
    student = g.user.role == "student"
    p = db.get_or_404(Student if student else Company, g.user.id)
    editing = request.method == "POST" or request.args.get("edit")
    return render_template(
        "summary.html" if student and not editing else "profile.html",
        p=p,
        student=student,
        extra=student_fields if student else company_fields,
        missing=gaps(p) if not student else p.missing,
        docs={d.kind for d in Document.query.filter_by(user_id=g.user.id)},
        education=Education.query.filter_by(student_id=g.user.id).all() if student else [],
    )


@bp.route("/profile", methods=["GET", "POST"])
@access("company", "student")
@limiter.limit("15 per minute", methods=["POST"])
@keeps_input(show_profile)
def profile():
    student = g.user.role == "student"
    p = db.get_or_404(Student if student else Company, g.user.id)
    extra = student_fields if student else company_fields
    if request.method == "POST":
        stage = not student and p.status == "approved"
        name = field("name")
        if student:
            p.college = field("college", 150)
            p.degree = field("degree", 80)
            p.branch = field("branch", 80).upper()
            if "," in p.branch or len(p.branch) > 80:
                bad("branch", "Enter one branch code, without commas.")
            p.year = number("year")
            p.cgpa = cgpaScore()
            p.skills = field("skills", 500)
            attach("resume")
        else:
            website = field("website", 300)
            if website:
                try:
                    parts = urlsplit(website)
                    valid = (
                        parts.scheme == "https"
                        and parts.hostname
                        and parts.username is None
                        and parts.port != 0
                    )
                except ValueError:
                    valid = False
                if not valid:
                    bad("website", "Enter a full address starting with https://")
            if (
                p.name != name
                or p.status == "rejected"
                or p.website != website
                or p.details.get("Official email") != field("Official email").lower()
                or request.files.get("image")
            ):
                p.status = "pending"
            p.name = name
            p.industry = field("industry")
            p.headquarters = field("headquarters", 120)
            p.website = website
            p.description = field("description", 4000, False)
        g.user.name = name if student else field("hr_name")
        p.details = {
            k: field(
                k,
                1000,
                k
                in (
                    "Permanent address",
                    "Current address",
                    "Address",
                    "Branch address",
                    "Founded",
                    "Telephone",
                    "Official email",
                ),
            )
            for k in extra
        }
        contact = "Contact email" if student else "Official email"
        if p.details[contact]:
            try:
                p.details[contact] = validate_email(
                    p.details[contact], check_deliverability=False
                ).normalized.lower()
            except EmailNotValidError:
                bad(contact, "Enter a valid email address.")
        if not student:
            number("Founded", 1000, today().year)
        attach("image")
        if not student and gaps(p):
            abort(400, description="Complete the company profile. Missing " + ", ".join(gaps(p)) + ".")
        if stage:
            values = {
                k: getattr(p, k)
                for k in ("name", "industry", "headquarters", "website", "description", "details")
            }
            logo = (
                Document.query.filter_by(user_id=p.id, kind="image").first().content
                if request.files.get("image")
                else None
            )
            hr = g.user.name
            db.session.rollback()
            rev = db.session.get(Revision, p.id) or Revision(id=p.id)
            rev.fields = dict(values, hr=hr)
            rev.logo = logo
            db.session.add(rev)
            from services.notify import notify

            for officer in User.query.filter_by(role="admin", active=True):
                notify(officer.id, f"Profile changes for {p.name}", "/office")
            from views.common import audit

            audit("Submitted company profile revision", rev)
            return finish("Changes submitted for review. The approved profile stays live.", "main.profile")
        return finish("Profile updated.", "main.profile")
    return show_profile()


@bp.get("/students/<int:uid>")
@access("admin", "company")
def candidate(uid):
    if g.user.role == "company":
        approved()
        if not scope().filter(Application.student_id == uid).first():
            abort(403)
    p = db.get_or_404(Student, uid)
    if not p.user.active and g.user.role != "admin":
        abort(403)
    return render_template(
        "summary.html", p=p, student=True, docs={d.kind for d in p.uploads}, education=p.education
    )


@bp.get("/files/<int:uid>/<kind>")
@access()
def document(uid, kind):
    if kind not in ("resume", "image"):
        abort(404)
    if uid != g.user.id and g.user.role != "admin":
        company = db.session.get(Company, uid)
        if (
            g.user.role == "student"
            and kind == "image"
            and company
            and company.status == "approved"
            and company.user.active
        ):
            pass
        elif (
            g.user.role == "company"
            and approved()
            and scope().filter(Application.student_id == uid).first()
            and db.get_or_404(User, uid).active
        ):
            pass
        else:
            abort(403)
    d = Document.query.filter_by(user_id=uid, kind=kind).first_or_404()
    is_doc = kind == "resume" and d.content.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1")
    ext, mime = ("doc", "application/msword") if is_doc else ("pdf", "application/pdf")
    return send_file(
        io.BytesIO(d.content),
        mimetype=mime if kind == "resume" else "image/jpeg",
        as_attachment=kind == "resume",
        download_name=f"resume-{uid}.{ext}" if kind == "resume" else "image.jpg",
    )


@bp.get("/drives")
@access()
def drives():
    role = g.user.role
    q = Drive.query
    s = None
    if role == "company":
        q = q.filter(Drive.company_id == recruiter())
    if role == "student":
        q = active_drives()
        s = db.session.get(Student, g.user.id)
        if request.args.get("status") == "eligible":
            if limit(s.id):
                q = q.filter(db.false())
            if not s.complete:
                flash("Complete your profile to see recommendations.", "warning")
                return go("main.profile")
            branch = func.lower(func.replace(Drive.branches, ", ", ","))
            q = q.filter(
                Drive.cgpa <= s.cgpa,
                or_(Drive.year == None, Drive.year == s.year),
                or_(
                    Drive.branches == "",
                    ("," + branch + ",").contains("," + s.branch.lower() + ",", autoescape=True),
                ),
            )
    elif request.args.get("status"):
        q = q.filter(Drive.status == request.args["status"])
    search = request.args.get("q", "").strip()[:100]
    if search:
        q = q.filter(
            or_(
                Drive.title.icontains(search, autoescape=True),
                Drive.location.icontains(search, autoescape=True),
                Drive.company.has(Company.name.icontains(search, autoescape=True)),
            )
        )
    for key in ("kind", "location", "period"):
        if request.args.get(key):
            q = q.filter(getattr(Drive, key).icontains(request.args[key][:100], autoescape=True))
    amount = request.args.get("minimum", type=int)
    if amount is not None:
        q = q.filter(Drive.pay >= min(max(amount, 0), 2147483647))
    if request.args.get("until"):
        from datetime import date

        try:
            q = q.filter(Drive.deadline <= date.fromisoformat(request.args["until"]))
        except ValueError:
            abort(400)
    saved = set()
    if s:
        saved = set(db.session.scalars(select(SavedDrive.drive_id).filter_by(student_id=s.id)))
        if request.args.get("saved"):
            q = q.filter(Drive.id.in_(saved))
        if request.args.get("hide"):
            q = q.filter(Drive.id.not_in(select(Application.drive_id).filter_by(student_id=s.id)))
    matches = {}
    if s and request.args.get("sort") == "match":
        everything = (
            q.with_entities(Drive.id, Drive.skills, Drive.description)
            .order_by(Drive.deadline, Drive.id)
            .all()
        )
        matches = matchDrives(s, everything)
        everything.sort(key=lambda d: -(matches[d.id]["score"] if matches.get(d.id) else -1))
        page = Pages(everything)
        selected = {d.id: d for d in Drive.query.filter(Drive.id.in_([r.id for r in page.items]))}
        page.items = [selected[r.id] for r in page.items if r.id in selected]
    else:
        page = listing(q.order_by(Drive.deadline, Drive.id))
        if s:
            matches = matchDrives(s, page.items)
    ids = [d.id for d in page.items]
    query = Application.query.filter(Application.drive_id.in_(ids))
    if s:
        query = query.filter_by(student_id=s.id)
    totals = dict(
        query.with_entities(Application.drive_id, func.count()).group_by(Application.drive_id).all()
    )
    return render_template("drives.html", page=page, s=s, totals=totals, matches=matches, saved=saved)


@bp.get("/drive/<int:i>")
@access()
def detail(i):
    d = db.get_or_404(Drive, i)
    a = None
    reason = ""
    if g.user.role == "company":
        approved()
    if g.user.role == "company" and d.company_id != recruiter():
        abort(403)
    if g.user.role == "student":
        a = Application.query.filter_by(student_id=g.user.id, drive_id=i).first()
        if not a and not d.open:
            abort(404)
        reason = d.reason(db.session.get(Student, g.user.id)) or limit(g.user.id)
    from models import ResumeChoice

    return render_template(
        "detail.html",
        choices=ResumeChoice.query.filter_by(user_id=g.user.id).all() if g.user.role == "student" else [],
        d=d,
        a=a,
        reason=reason,
        match=matchDrives(db.session.get(Student, g.user.id), [d]).get(d.id)
        if g.user.role == "student"
        else None,
        total=Application.query.filter_by(drive_id=i).count() if g.user.role != "student" else 0,
    )


@bp.get("/applications")
@access()
def applications():
    if g.user.role == "company":
        approved()
    q = scope()
    i = request.args.get("drive", type=int)
    drive = None
    if i:
        drive = db.get_or_404(Drive, i)
        if g.user.role == "company" and drive.company_id != recruiter():
            abort(403)
        if g.user.role == "student" and not q.filter_by(drive_id=i).first():
            abort(404)
        q = q.filter(Application.drive_id == i)
    counts = dict(
        q.with_entities(Application.status, func.count(Application.id)).group_by(Application.status).all()
    )
    if request.args.get("status"):
        q = q.filter(Application.status == request.args["status"])
    term = request.args.get("q", "").strip()[:100]
    if term:
        q = q.filter(
            or_(
                Application.drive.has(Drive.title.icontains(term, autoescape=True)),
                Application.student.has(Student.user.has(User.name.icontains(term, autoescape=True))),
            )
        )
    page = listing(q.order_by(Application.id.desc()))
    ids = [a.student_id for a in page.items]
    docs = set(
        db.session.scalars(
            select(Document.user_id).where(Document.kind == "resume", Document.user_id.in_(ids))
        )
    )
    photos = set(
        db.session.scalars(
            select(Document.user_id).where(Document.kind == "image", Document.user_id.in_(ids))
        )
    )
    return render_template(
        "applications.html", page=page, docs=docs, photos=photos, drive=drive, counts=counts
    )


@bp.get("/people")
@access("admin", "student")
def people():
    if g.user.role == "student" and request.args.get("role") == "student":
        abort(403)
    admin = g.user.role == "admin"
    role = "student" if admin and request.args.get("role") == "student" else "company"
    q = User.query.filter_by(role=role)
    if role == "company":
        q = q.join(Company, Company.id == User.id)
        if not admin:
            q = q.filter(
                Company.status == "approved",
                User.active.is_(True),
                Company.id.not_in(select(Membership.member).filter_by(accepted=True)),
            )
        elif request.args.get("status") in ("approved", "pending", "rejected"):
            q = q.filter(Company.status == request.args["status"])
    if admin and request.args.get("status") == "blocked":
        q = q.filter(User.active.is_(False))
    term = request.args.get("q", "").strip()[:100]
    if term:
        choices = [User.name.icontains(term, autoescape=True)] if admin else []
        if role == "student":
            choices.append(
                User.id.in_(
                    select(Student.id).where(
                        or_(
                            Student.skills.icontains(term, autoescape=True),
                            Student.branch.icontains(term, autoescape=True),
                        )
                    )
                )
            )
        if admin:
            choices.append(User.email.icontains(term, autoescape=True))
        if role == "company":
            choices.extend(
                [
                    Company.industry.icontains(term, autoescape=True),
                    Company.name.icontains(term, autoescape=True),
                ]
            )
        q = q.filter(or_(*choices))
    page = listing(q.order_by(User.id.desc()))
    model = Company if role == "company" else Student
    profiles = {x.id: x for x in model.query.filter(model.id.in_([u.id for u in page.items])).all()}
    photos = set(
        db.session.scalars(
            select(Document.user_id).where(Document.kind == "image", Document.user_id.in_(list(profiles)))
        )
    )
    return render_template("people.html", page=page, profiles=profiles, listing_role=role, photos=photos)


@bp.get("/company/<int:i>")
@access()
def company(i):
    if g.user.role == "company":
        approved()
    if g.user.role == "company" and i != g.user.id:
        abort(403)
    c = db.get_or_404(Company, i)
    if g.user.role != "admin" and g.user.id != i and (not c.user.active or c.status != "approved"):
        abort(404)
    return render_template(
        "company.html",
        c=c,
        missing=gaps(c) if g.user.role == "admin" else [],
        recent=active_drives().filter(Drive.company_id == i).order_by(Drive.deadline).limit(10).all(),
        image=Document.query.filter_by(user_id=i, kind="image").first(),
    )


@bp.get("/analytics")
@access("company", "admin")
def analytics():
    if g.user.role == "company":
        approved()
    cache = current_app.extensions["cache"]
    key = "portal:v2:analytics:" + ("org" + str(recruiter()) if g.user.role == "company" else "admin")
    data = None
    if cache:
        try:
            data = cache.get(key)
        except RedisError:
            pass
    if data:
        data = json.loads(data)
    else:
        rows = (
            scope()
            .join(Student, Student.id == Application.student_id)
            .with_entities(Student.branch, Application.status, func.count(Application.id))
            .group_by(Student.branch, Application.status)
            .all()
        )
        data = {}
        for b, status, n in rows:
            data.setdefault(b or "Other", {})[status] = n
        if cache:
            try:
                cache.setex(key, 30, json.dumps(data))
            except RedisError:
                pass
    charts = {}
    if g.user.role == "admin":
        charts["Application status"] = (
            db.session.query(Application.status, func.count()).group_by(Application.status).all()
        )
        charts["Drive status"] = db.session.query(Drive.status, func.count()).group_by(Drive.status).all()
        charts["Top companies by applications"] = (
            db.session.query(Company.name, func.count(Application.id))
            .select_from(Company)
            .join(Drive, Drive.company_id == Company.id)
            .join(Application, Application.drive_id == Drive.id)
            .group_by(Company.id, Company.name)
            .order_by(func.count(Application.id).desc(), Company.name)
            .limit(5)
            .all()
        )
        charts["Students by branch"] = (
            db.session.query(Student.branch, func.count())
            .group_by(Student.branch)
            .order_by(func.count().desc())
            .limit(8)
            .all()
        )
    from views.flow import report

    return render_template(
        "analytics.html", data=data, charts=charts, totals=metrics() if charts else {}, **report()
    )


@bp.get("/notifications")
@access()
def notifications():
    q = Notification.query.filter_by(userId=g.user.id).order_by(Notification.id.desc())
    return render_template("notifications.html", page=listing(q))


@bp.post("/notifications/read")
@access()
def markRead():
    Notification.query.filter_by(userId=g.user.id, read=False).update({"read": True})
    db.session.commit()
    return go("main.notifications")


class Pages:
    """Pagination for a list already sorted in Python."""

    def __init__(self, items, size=12):
        self.total = len(items)
        self.pages = max(1, math.ceil(self.total / size))
        self.page = min(self.pages, max(1, request.args.get("page", 1, type=int)))
        self.items = items[(self.page - 1) * size : self.page * size]

    def iter_pages(self):
        return range(1, self.pages + 1)


def matchDrives(s, drives):
    """Match scores are shown to the student only; employers never see them."""
    resume = Document.query.filter_by(user_id=s.id, kind="resume").first()
    if resume and resume.text is None:
        resume.text = resumeText(resume.content)
        db.session.commit()
    details = s.details or {}
    listed = " ".join(
        [s.skills or ""]
        + [details.get(k) or "" for k in ("Projects", "Certifications", "Internships", "Achievements")]
    )
    import hashlib

    cache = current_app.extensions["cache"]

    def cached(key, compute):
        if cache:
            try:
                hit = cache.get(key)
                if hit:
                    return json.loads(hit)
            except RedisError:
                pass
        data = compute()
        if cache:
            try:
                cache.setex(key, 120, json.dumps(data))
            except RedisError:
                pass
        return data

    from collections import Counter
    from services.match import words

    def corpus():
        counts = Counter()
        n = 0
        for desc in db.session.scalars(select(Drive.description).where(Drive.status == "approved")):
            n += 1
            counts.update(set(words(desc)))
        return [n, dict(counts)]

    n, counts = cached("portal:words:v3", corpus)

    def weigh(word):
        return math.log((n + 1) / (counts.get(word, 0) + 1)) + 1

    text = resume.text if resume else ""
    fingerprint = hashlib.sha256(
        json.dumps([s.id, listed, text, [(d.id, d.skills, d.description) for d in drives]]).encode()
    ).hexdigest()
    results = cached(
        "portal:scores:" + fingerprint,
        lambda: [score(d.skills, d.description, listed, text, weigh) for d in drives],
    )
    return {d.id: v for d, v in zip(drives, results)}
