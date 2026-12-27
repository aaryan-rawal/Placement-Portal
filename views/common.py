import io, warnings, olefile
from functools import wraps
from werkzeug.exceptions import BadRequest, RequestEntityTooLarge
import re
from decimal import Decimal
from flask import abort, current_app, request, flash, redirect, url_for, g
from sqlalchemy import case, func
from PIL import Image, ImageOps
from pypdf import PdfReader
from models import db, User, Student, Company, Drive, Application, Document, Audit, today
from services.match import resumeText
from services.notify import flush
from services.scanner import infected, ScanError

from services.workflow import recruiter, owner

stages = ["applied", "shortlisted", "waitlisted", "selected", "rejected", "withdrawn"]
student_fields = [
    "Department",
    "Phone",
    "Contact email",
    "LinkedIn",
    "GitHub",
    "Portfolio",
    "Projects",
    "Certifications",
    "Internships",
    "Achievements",
    "Permanent address",
    "Current address",
]
company_fields = [
    "HR contact",
    "Official email",
    "Telephone",
    "Company size",
    "Founded",
    "Address",
    "Branch address",
    "LinkedIn",
    "Hiring process",
    "Benefits",
    "Work culture",
]


def bad(name, message, code=400):
    g.bad = name
    abort(code, description=message)


def keeps_input(show):
    """On a rejected form, show it again with what was typed instead of the error page."""

    def wrap(f):
        @wraps(f)
        def view(*a, **kw):
            try:
                return f(*a, **kw)
            except (BadRequest, RequestEntityTooLarge) as e:
                if request.method != "POST":
                    raise
                db.session.rollback()
                g.problem = e.description
                return show(*a, **kw), e.code

        return view

    return wrap


def field(name, limit=100, required=True):
    value = request.form.get(name, "").strip()
    if required and not value:
        bad(name, "Fill in this field.")
    if len(value) > limit or "\x00" in value:
        bad(name, f"Use at most {limit} characters, with no hidden symbols.")
    return value


def number(name, low=1900, high=2100, required=True):
    value = field(name, 10, required)
    if not value:
        return None
    if not value.isascii() or not value.isdecimal() or not low <= int(value) <= high:
        bad(name, f"Enter a whole number from {low} to {high}.")
    return int(value)


def score():
    v = field("cgpa", 5)
    if not re.fullmatch(r"\d{1,2}(\.\d{1,2})?", v) or Decimal(v) > 10:
        bad("cgpa", "Enter a CGPA from 0 to 10, with up to two decimals.")
    return Decimal(v)


def go(endpoint, **values):
    return redirect(url_for(endpoint, **values))


def access(*roles):
    def wrap(f):
        @wraps(f)
        def view(*a, **kw):
            if not g.user:
                return go("auth.login")
            if roles and g.user.role not in roles:
                abort(403)
            return f(*a, **kw)

        return view

    return wrap


def audit(action, obj):
    db.session.add(Audit(actor=g.user.id, action=action, target=f"{type(obj).__name__} #{obj.id}"))


def finish(msg, endpoint, **values):
    db.session.commit()
    flush()
    flash(msg, "success")
    return go(endpoint, **values)


def scan(content):
    try:
        bad = infected(content)
    except ScanError:
        current_app.logger.exception("Malware scan unavailable")
        abort(503)
    if bad:
        db.session.rollback()
        audit("Rejected infected upload", g.user)
        db.session.commit()
        abort(400, description="That file failed the malware scan and was not saved.")


def validate_doc(content):
    with olefile.OleFileIO(io.BytesIO(content), raise_defects=olefile.DEFECT_INCORRECT) as doc:
        if any(part.lower() in {"macros","vba","_vba_project_cur","objectpool","encryptedpackage"} for path in doc.listdir() for part in path):
            raise ValueError()
        header = doc.openstream("WordDocument").read(32)
        flags = int.from_bytes(header[10:12], "little")
        table = "1Table" if flags & 512 else "0Table"
        if len(header) != 32 or header[:2] != b"\xec\xa5" or flags & 0x8101 or not doc.get_size(table):
            raise ValueError()


def attach(kind, store=True):
    f = request.files.get(kind)
    if not f or not f.filename:
        return
    ext = f.filename.rpartition(".")[2].lower() if "." in f.filename else ""
    formats = {"jpg": "JPEG", "jpeg": "JPEG", "png": "PNG"}
    if ext not in ({"pdf", "doc"} if kind == "resume" else formats):
        bad(kind, "Choose a PDF or DOC résumé." if kind == "resume" else "Choose a JPG, JPEG or PNG image.")
    content = f.read()
    if len(content) > (2 if kind == "resume" else 1) * 1024 * 1024:
        bad(
            kind,
            "The résumé must be 2 MB or smaller."
            if kind == "resume"
            else "The image must be 1 MB or smaller.",
            413,
        )
    scan(content)
    try:
        if ext == "doc":
            validate_doc(content)
        elif ext == "pdf":
            if not content.startswith(b"%PDF-"):
                raise ValueError()
            pdf = PdfReader(io.BytesIO(content), strict=True)
            if pdf.is_encrypted or not 1 <= len(pdf.pages) <= 12:
                raise ValueError()
        else:
            with warnings.catch_warnings():
                warnings.simplefilter("error", Image.DecompressionBombWarning)
                image = Image.open(io.BytesIO(content), formats=[formats[ext]])
                if image.width * image.height > 9000000:
                    raise ValueError()
                image.thumbnail((512, 512))
                buf = io.BytesIO()
                ImageOps.exif_transpose(image).convert("RGB").save(buf, "JPEG", quality=86)
                content = buf.getvalue()
    except Exception:
        bad(
            kind,
            "Upload an unencrypted PDF of 1 to 12 pages or a Word 97–2003 DOC without macros or embedded objects."
            if kind == "resume"
            else "Upload a JPG or PNG image of at most 9 megapixels.",
        )
    doc = (Document.query.filter_by(user_id=g.user.id, kind=kind).first() if store else None) or Document(
        user_id=g.user.id, kind=kind
    )
    doc.content = content
    doc.text = resumeText(content) if ext == "pdf" else ("" if ext == "doc" else None)
    if store:
        db.session.add(doc)
    return doc


def active_drives():
    return (
        Drive.query.join(Company, Company.id == Drive.company_id)
        .join(User, User.id == Company.id)
        .filter(
            User.active.is_(True),
            Company.status == "approved",
            Drive.status == "approved",
            Drive.deadline >= today(),
        )
    )


def scope():
    q = Application.query
    if g.user.role == "student":
        q = q.filter_by(student_id=g.user.id)
    if g.user.role == "company":
        q = q.join(Drive, Drive.id == Application.drive_id).filter(Drive.company_id == recruiter())
    return q


def approved():
    c = db.get_or_404(Company, g.user.id)
    if c.status != "approved":
        abort(403)
    return c


def gaps(c):
    values = {
        "website": c.website,
        "industry": c.industry,
        "headquarters": c.headquarters,
        "logo": Document.query.filter_by(user_id=c.id, kind="image").first(),
    }
    values.update(
        {
            k: c.details.get(k)
            for k in ("Address", "Branch address", "Telephone", "Official email", "Founded")
        }
    )
    return [k for k, v in values.items() if not v]


def colleagues(c):
    return [owner(c.id)]


def tally(drives):
    """(non-rejected, all applicants) for each drive, and distinct students across them."""
    q = Application.query.filter(Application.drive_id.in_([d.id for d in drives]))
    live = case((Application.status.not_in(["rejected", "withdrawn"]), Application.student_id))
    pair = (func.count(func.distinct(live)), func.count(func.distinct(Application.student_id)))
    rows = q.with_entities(Application.drive_id, *pair).group_by(Application.drive_id).all()
    return {i: (n, m) for i, n, m in rows}, tuple(q.with_entities(*pair).one())


def metrics():
    from models import Offer, Membership

    students = Student.query.join(User, Student.id == User.id).filter(
        User.active.is_(True), User.verified.is_(True)
    )
    n = students.count()
    ids = students.with_entities(Student.id).statement
    selected = (
        Application.query.filter_by(status="selected")
        .with_entities(Application.student_id)
        .distinct()
        .count()
    )
    accepted = Application.query.join(Offer).filter(
        Offer.decision == "accepted", Application.student_id.in_(ids)
    )
    placed = (
        accepted.filter(Offer.category == "Full-time")
        .with_entities(Application.student_id)
        .distinct()
        .count()
    )
    internships = (
        accepted.filter(Offer.category == "Internship")
        .with_entities(Application.student_id)
        .distinct()
        .count()
    )
    return {
        "Students": Student.query.count(),
        "Companies": Company.query.filter(
            Company.id.not_in(db.select(Membership.member).filter_by(accepted=True))
        ).count(),
        "Drives": Drive.query.count(),
        "Applications": Application.query.count(),
        "Selected students": selected,
        "Offers issued": Offer.query.count(),
        "Internships accepted": internships,
        "Full-time placements": placed,
        "Active verified students": n,
        "Placement rate": f"{100 * placed / n if n else 0:.1f}%",
    }


def listing(q):
    return q.paginate(
        page=min(10000000, max(1, request.args.get("page", 1, type=int))), per_page=12, error_out=False
    )
