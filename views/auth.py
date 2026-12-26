import time
from flask import Blueprint, abort, current_app, request, session, flash, render_template, g
from werkzeug.security import generate_password_hash, check_password_hash
from email_validator import validate_email, EmailNotValidError
from itsdangerous import URLSafeTimedSerializer, BadData
from sqlalchemy import update
from extensions import limiter
from models import db, User, Student, Company
from services import totp
from services.booking import lock
from services.notify import mail, flush, absolute
from views.common import field, go, access, audit, finish, keeps_input, bad

bp = Blueprint("auth", __name__)


@bp.route("/register/<role>", methods=["GET", "POST"])
@limiter.limit("6 per hour", methods=["POST"])
@keeps_input(lambda role: render_template("auth.html", mode=role))
def signup(role):
    if role != "student":
        abort(404)
    if g.user:
        return go("main.dashboard")
    if request.method == "GET":
        return render_template("auth.html", mode=role)
    name = field("name")
    try:
        email = validate_email(field("email", 254), check_deliverability=False).normalized.lower()
    except EmailNotValidError:
        bad("email", "Enter a valid email address.")
    pwd = request.form.get("password", "")
    if not 12 <= len(pwd) <= 128:
        bad("password", "Use 12 to 128 characters.")
    companyName = field("company_name") if role == "company" else None
    done = "Account created or already registered. Check your email to continue."
    hashed = generate_password_hash(pwd)
    if User.query.filter_by(email=email).first():
        # Same reply as a new sign-up, so this form cannot reveal who has an account.
        mail(
            email,
            "Placement Portal sign-up",
            "This address already has an account. To set a new password, visit " + absolute("auth.forgot"),
        )
        flush()
        flash(done, "success")
        return go("auth.login")
    u = User(name=name, email=email, role=role, password=hashed)
    db.session.add(u)
    db.session.flush()
    db.session.add(Student(id=u.id) if role == "student" else Company(id=u.id, name=companyName))
    sendVerification(u)
    return finish(done, "auth.login")


@bp.route("/login", methods=["GET", "POST"])
@limiter.limit("10 per minute;50 per hour", methods=["POST"])
@keeps_input(lambda: render_template("auth.html", mode="login"))
def login():
    if g.user:
        return go("main.dashboard")
    if request.method == "POST":
        u = User.query.filter_by(email=field("email", 254).lower()).first()
        pwd = request.form.get("password", "")
        if (
            u
            and u.role == "student"
            and u.active
            and len(pwd) <= 128
            and check_password_hash(u.password, pwd)
        ):
            if not u.verified:
                sendVerification(u)
                flush()
                flash("Confirm your email first. We sent you a new link.", "warning")
                return go("auth.login")
            session.clear()
            if u.totpSecret:
                session["pre"] = [u.id, u.version, int(time.time()) + 300]
                return go("auth.twoFactor")
            return signIn(u)
        flash("Sign-in failed. Check your credentials or contact the placement office.", "danger")
    return render_template("auth.html", mode="login")


@bp.post("/logout")
def logout():
    session.clear()
    return go("main.index")


def loginFor(u):
    return ("auth.login", {}) if u.role == "student" else ("portal.login", {"portal": u.role})


def pendingUser():
    pre = session.get("pre")
    if not pre or pre[2] < time.time():
        return None
    u = db.session.get(User, pre[0])
    return u if u and u.active and u.version == pre[1] and u.totpSecret else None


def useCode(u, given):
    """Accept a current authenticator code once, or burn one recovery code."""
    lock(User, u.id)
    db.session.refresh(u)
    step = totp.match(totp.unseal(u.totpSecret), given, u.totpStep)
    if step is not None:
        u.totpStep = step
        return True
    hashed = totp.hashCode(given)
    if u.recovery and hashed in u.recovery:
        u.recovery = [value for value in u.recovery if value != hashed]
        return True
    db.session.rollback()
    return False


@bp.route("/login/verify", methods=["GET", "POST"])
@limiter.limit("5 per minute;20 per hour", methods=["POST"])
@limiter.limit("10 per hour", methods=["POST"], key_func=lambda: f"totp:{session.get('pre', [0])[0]}")
def twoFactor():
    u = pendingUser()
    if not u:
        session.pop("pre", None)
        return go("auth.login")
    if request.method == "POST":
        if useCode(u, field("code", 20)):
            db.session.commit()
            device = session.get("device")
            session.clear()
            session["device"] = device
            return signIn(u)
        flash("That code was not accepted.", "danger")
    return render_template("account.html", mode="code")


@bp.route("/security", methods=["GET", "POST"])
@access("admin", "company")
@limiter.limit("10 per minute", methods=["POST"])
def security():
    u = g.user
    codes = None
    if request.method == "POST":
        if not check_password_hash(u.password, request.form.get("password", "")[:128]):
            flash("Password was not accepted.", "danger")
        elif field("action", 10) == "disable" and u.totpSecret:
            if u.role == "admin" and current_app.config["ADMIN_TOTP_REQUIRED"]:
                flash("Two-factor login is mandatory for administrators here.", "warning")
            elif useCode(u, field("code", 20)):
                u.totpSecret = u.totpStep = u.recovery = None
                audit("Disabled two-factor login", u)
                return finish("Two-factor login is off.", "auth.security")
            else:
                flash("That code was not accepted.", "danger")
        elif not u.totpSecret and "setup" in session:
            step = totp.match(totp.unseal(session["setup"]), field("code", 20))
            if step is None:
                flash("That code was not accepted. Check your phone's clock.", "danger")
            else:
                codes, hashed = totp.recoveryCodes()
                u.totpSecret, u.totpStep, u.recovery = session.pop("setup"), step, hashed
                u.version += 1
                audit("Enabled two-factor login", u)
                db.session.commit()
                session["version"] = u.version
    secret = None
    if not u.totpSecret:
        if "setup" not in session:
            session["setup"] = totp.seal(totp.newSecret())
        secret = totp.unseal(session["setup"])
    return render_template(
        "account.html",
        mode="security",
        secret=secret,
        qr=totp.qr(secret, u.email) if secret else None,
        codes=codes,
    )


def signer(salt):
    return URLSafeTimedSerializer(current_app.config["SECRET_KEY"], salt="placement-" + salt)


def sign(salt, data):
    return signer(salt).dumps(data)


def load(salt, token, age):
    try:
        return signer(salt).loads(token, max_age=age)
    except BadData:
        return None


def sendVerification(u):
    link = absolute("auth.verify", token=sign("verify", [u.id, u.email]))
    mail(u.email, "Confirm your Placement Portal email", f"Confirm within 24 hours:\n{link}")


def signIn(u):
    session.permanent = True
    session.update(uid=u.id, version=u.version)
    return go("main.dashboard")


@bp.route("/verify/<token>", methods=["GET", "POST"])
@limiter.limit("10 per hour", methods=["POST"])
def verify(token):
    data = load("verify", token, 86400)
    u = db.session.get(User, data[0]) if data else None
    if not u or u.email != data[1]:
        flash("That link is invalid or expired. Sign in to get a new one.", "warning")
        return go("auth.login")
    if u.verified:
        flash("Your email is already confirmed.", "success")
        return go(*loginFor(u)[:1], **loginFor(u)[1])
    if request.method == "POST":
        # Asking for the password stops someone else's pre-registration of your address.
        if check_password_hash(u.password, request.form.get("password", "")[:128]):
            u.verified = True
            return finish("Email confirmed. Sign in to continue.", loginFor(u)[0], **loginFor(u)[1])
        flash(
            "Password was not accepted. If you did not create this account, use Forgot password.", "danger"
        )
    return render_template("account.html", mode="verify")


@bp.route("/forgot", methods=["GET", "POST"])
@limiter.limit("5 per hour", methods=["POST"])
def forgot():
    if request.method == "POST":
        u = User.query.filter_by(email=field("email", 254).lower()).first()
        if u and u.active:
            link = absolute("auth.reset", token=sign("reset", [u.id, u.version]))
            mail(
                u.email,
                "Reset your Placement Portal password",
                f"Set a new password within 30 minutes:\n{link}\n\nIgnore this if you did not ask for it.",
            )
            flush()
        flash("If that address has an account, a reset link is on its way.", "success")
        return go("auth.login")
    return render_template("account.html", mode="forgot")


@bp.route("/reset/<token>", methods=["GET", "POST"])
@limiter.limit("10 per hour", methods=["POST"])
@keeps_input(lambda token: render_template("account.html", mode="reset"))
def reset(token):
    data = load("reset", token, 1800)
    u = db.session.get(User, data[0]) if data else None
    if not u or not u.active or u.version != data[1]:
        flash("That link is invalid or expired. Request a new one.", "warning")
        return go("auth.forgot")
    if request.method == "POST":
        pwd = request.form.get("password", "")
        if not 12 <= len(pwd) <= 128:
            bad("password", "Use 12 to 128 characters.")
        # Bumping the version signs out every session and makes this link single-use.
        changed = db.session.execute(
            update(User)
            .where(User.id == u.id, User.version == data[1])
            .values(password=generate_password_hash(pwd), version=data[1] + 1, verified=True)
        )
        if changed.rowcount != 1:
            abort(409)
        session.clear()
        mail(
            u.email,
            "Your Placement Portal password changed",
            "If this was not you, contact the placement office.",
        )
        return finish("Password changed. Sign in with the new one.", loginFor(u)[0], **loginFor(u)[1])
    return render_template("account.html", mode="reset")
