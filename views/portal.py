import hashlib, hmac, os, re, secrets, time
from flask import after_this_request
from functools import wraps
from flask import Blueprint, abort, current_app, flash, g, render_template, request, session
from email_validator import validate_email, EmailNotValidError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from werkzeug.security import generate_password_hash, check_password_hash
from extensions import limiter
from models import db, User, Company, Drive, GateState, BlockList, GateIp
from views.auth import signIn, sendVerification
from views.common import (
    active_drives,
    field,
    go,
    bad,
    finish,
    keeps_input,
    access,
    approved,
    colleagues,
    tally,
)

bp = Blueprint("portal", __name__)
base = "/<any(admin,company):portal>"
TTL = 3600  # seconds an unlocked gate stays open
MAX_STRIKES = 3  # the third block of a device is permanent


def secret(portal):
    pin = os.getenv(portal.upper() + "_GATE_PIN", "")
    return pin if re.fullmatch(r"[0-9]{8}", pin) else ""


def browser_id(portal):
    key = "placement_browser_" + portal
    token = request.cookies.get(key, "")
    if not re.fullmatch("[a-f0-9]{64}", token):
        if request.method != "GET":
            abort(400, description="Enable cookies and reopen the portal.")
        token = secrets.token_hex(32)

        @after_this_request
        def save_cookie(response):
            response.set_cookie(
                key,
                token,
                max_age=31536000,
                httponly=True,
                secure=current_app.config["SESSION_COOKIE_SECURE"],
                samesite="Lax",
            )
            return response

    return hashlib.sha256(token.encode()).hexdigest()


def find(portal, lock=False):
    q = select(GateState).filter_by(scope=portal, kind="device", value=browser_id(portal), publicKey=None)
    if lock:
        if db.engine.dialect.name == "sqlite":
            db.session.execute(
                db.update(GateState)
                .where(GateState.id == session.get("device"))
                .values(fails=GateState.fails)
            )
        q = q.with_for_update().execution_options(populate_existing=True)
    return db.session.scalar(q)


def keepDevice():
    """Clear the session at sign-in without forgetting which device this is."""
    device = session.get("device")
    session.clear()
    session["device"] = device


def blocked(row):
    listed = BlockList.query.filter_by(scope=row.scope, kind="device", value=row.value).first()
    return row.strikes >= MAX_STRIKES or listed is not None


def noteIp(row):
    """Keep the addresses each device uses. Those of a blocked device are flagged.
    This is internal: nothing is shown to the visitor, and no address is ever blocked."""
    address = (request.remote_addr or "")[:45]
    bad = blocked(row)
    known = GateIp.query.filter_by(scope=row.scope, value=row.value)
    changed = False
    if not known.filter_by(ip=address).first():
        db.session.add(GateIp(scope=row.scope, value=row.value, ip=address, flagged=bad))
        changed = True
    if bad and known.filter_by(flagged=False).update({"flagged": True}):
        changed = True
    if changed:
        try:
            db.session.commit()
        except IntegrityError:  # a parallel request saved the same address first
            db.session.rollback()


@bp.before_app_request
def trackDevice():
    if request.endpoint not in ("static", "health") and session.get("device"):
        row = db.session.get(GateState, session["device"])
        if row:
            noteIp(row)


def turnAway():
    row = db.session.get(GateState, session.get("device")) if session.get("device") else None
    code = " Browser code " + row.value[:12] if row else ""
    flash("Access from this browser has been blocked." + code, "danger")
    return go("main.index")


def gated(view):
    @wraps(view)
    def wrapped(portal):
        if not secret(portal):
            abort(404)
        if g.user:
            if g.user.role != portal:
                abort(404)
            return (
                view(portal)
                if portal == "company" and request.endpoint == "portal.home"
                else go("main.dashboard")
            )
        row = find(portal)
        if row:
            session["device"] = row.id
        if row and blocked(row):
            session.pop("gate_" + portal, None)
            return turnAway()
        if not row:
            session.pop("gate_" + portal, None)
            if request.endpoint != "portal.home" or request.method != "POST":
                if request.endpoint != "portal.home":
                    return go("portal.home", portal=portal)
                return render_template("portal.html", mode="gate", portal=portal, left=3)
            row = GateState(
                scope=portal, kind="device", value=browser_id(portal), agent=request.user_agent.string[:200]
            )
            db.session.add(row)
            db.session.flush()
        session["device"] = row.id
        if not row.approved or time.time() - session.get("gate_" + portal, 0) > TTL:
            if request.endpoint != "portal.home":
                return go("portal.home", portal=portal)
            return unlock(portal)
        return view(portal)

    return wrapped


def unlock(portal):
    # Locking the row means parallel guesses from one device are checked one at a time.
    row = find(portal, lock=True)
    if blocked(row):
        db.session.rollback()
        return turnAway()
    allowed = 1 if row.strikes else 3
    left = max(1, allowed - row.fails)
    if request.method == "POST":
        row.ip = (request.remote_addr or "")[:45]
        given = request.form.get("password", "")[:20]
        if hmac.compare_digest(given.encode(), secret(portal).encode()):
            row.fails = 0
            row.approved = True  # has proved knowledge of the PIN
            db.session.commit()
            noteIp(row)
            session["gate_" + portal] = time.time()
            return go("portal.home", portal=portal)
        row.fails += 1
        left = allowed - row.fails
        if left <= 0:
            row.fails = 0
            row.strikes += 1
            db.session.add(BlockList(scope=portal, kind="device", value=row.value))
            db.session.commit()
            noteIp(row)
            current_app.logger.warning("Gate %s blocked device %s", portal, row.value[:8])
            return turnAway()
        flash(f"Wrong PIN. {left} attempt{'s' if left > 1 else ''} remaining.", "danger")
    db.session.commit()
    return render_template("portal.html", mode="gate", portal=portal, left=left)


@bp.before_app_request
def enforceDeviceBlock():
    """A block also ends admin and company sessions that are already signed in."""
    if not g.get("user") or g.user.role not in ("admin", "company"):
        return
    row = find(g.user.role)
    if not row or row.id != session.get("device") or not row.approved or blocked(row):
        session.clear()
        g.user = None
        return turnAway()


@bp.route(base, methods=["GET", "POST"])
@limiter.limit("20 per hour", methods=["POST"])
@gated
def home(portal):
    if request.method == "POST":
        return go("portal.home", portal=portal)
    from services.workflow import role

    if g.user and role() == "interviewer":
        return go("flow.panel")
    mine = approved() if g.user else None
    drives = (
        active_drives().filter(Drive.company_id.in_(colleagues(mine))).order_by(Drive.deadline).all()
        if mine
        else []
    )
    counts, total = tally(drives)
    return render_template(
        "portal.html", mode="home", portal=portal, drives=drives, counts=counts, total=total, company=mine
    )


@bp.get("/company/drives")
@access("company")
def companyDrives():
    from services.workflow import recruiter

    recruiter()
    c = approved()
    drives = Drive.query.filter(Drive.company_id.in_(colleagues(c))).order_by(Drive.id.desc()).all()
    counts, total = tally(drives)
    return render_template(
        "portal.html",
        mode="all",
        portal="company",
        drives=drives,
        counts=counts,
        total=total,
        company=db.get_or_404(Company, recruiter()),
    )


@bp.route(base + "/login", methods=["GET", "POST"])
@limiter.limit("10 per minute;50 per hour", methods=["POST"])
@gated
def login(portal):
    if request.method == "POST":
        u = User.query.filter_by(email=field("email", 254).lower(), role=portal).first()
        pwd = request.form.get("password", "")
        if u and u.active and len(pwd) <= 128 and check_password_hash(u.password, pwd):
            if not u.verified:
                sendVerification(u)
                return finish(
                    "Confirm your email first. We sent you a new link.", "portal.login", portal=portal
                )
            keepDevice()
            if u.totpSecret:
                session["pre"] = [u.id, u.version, int(time.time()) + 300]
                return go("auth.twoFactor")
            return signIn(u)
        flash("Sign-in failed. Check your credentials.", "danger")
    return render_template("portal.html", mode="login", portal=portal)


@bp.route(base + "/register", methods=["GET", "POST"])
@limiter.limit("6 per hour", methods=["POST"])
@keeps_input(lambda portal: render_template("portal.html", mode="register", portal=portal))
@gated
def register(portal):
    if portal == "admin":
        abort(404)  # administrators are created only with `flask create-admin`
    if request.method == "GET":
        return render_template("portal.html", mode="register", portal=portal)
    name = field("name")
    company = field("company_name")
    try:
        email = validate_email(field("email", 254), check_deliverability=False).normalized.lower()
    except EmailNotValidError:
        bad("email", "Enter a valid email address.")
    pwd = request.form.get("password", "")
    if not 12 <= len(pwd) <= 128:
        bad("password", "Use 12 to 128 characters.")
    if pwd != request.form.get("confirm", ""):
        bad("confirm", "The passwords do not match.")
    if User.query.filter_by(email=email).first():
        bad("email", "This email address cannot be used.")
    u = User(name=name, email=email, role=portal, password=generate_password_hash(pwd))
    db.session.add(u)
    db.session.flush()
    db.session.add(Company(id=u.id, name=company))
    db.session.flush()
    from models import Organization

    db.session.add(Organization(id=u.id))
    sendVerification(u)
    return finish("Account created. Check your email to confirm it.", "portal.login", portal=portal)
