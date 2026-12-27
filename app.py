import os, secrets
from dotenv import load_dotenv

load_dotenv()
from pathlib import Path
from datetime import timedelta
from flask import Flask, request, g, session, render_template, redirect, url_for
from flask_migrate import Migrate
from flask_wtf import CSRFProtect
from flask_wtf.csrf import CSRFError
from werkzeug.middleware.proxy_fix import ProxyFix
from werkzeug.exceptions import HTTPException
from werkzeug.security import generate_password_hash
from redis import Redis
from redis.exceptions import RedisError
from rq import Queue
from sqlalchemy.exc import IntegrityError
from models import db, User
from extensions import limiter, redisUrl
import click
from email_validator import validate_email

app = Flask(__name__)
if os.getenv("REQUIRE_STAFF_GATES") == "1":
    for name in ("ADMIN_GATE_PIN", "COMPANY_GATE_PIN"):
        pin = os.getenv(name, "")
        if not pin.isascii() or not pin.isdigit() or len(pin) != 8:
            raise RuntimeError(name + " requires eight digits")
prod = os.getenv("PORTAL_ENV") == "production" or bool(os.getenv("RENDER"))
uri = (
    os.getenv("DATABASE_URL", "sqlite:///portal.db")
    .replace("postgres://", "postgresql://", 1)
    .replace("postgresql://", "postgresql+psycopg://", 1)
)
key = os.getenv("SECRET_KEY", "")
baseUrl = os.getenv("BASE_URL", "").rstrip("/")
clamdHost = "" if os.getenv("MALWARE_SCAN") == "off" else os.getenv("CLAMD_HOST", "")
if prod:
    pins = [os.getenv(name, "") for name in ("ADMIN_GATE_PIN", "COMPANY_GATE_PIN")]
    if len(set(pins)) != 2 or any(
        len(pin) != 8 or not pin.isascii() or not pin.isdigit() for pin in pins
    ):
        raise RuntimeError("Production requires two different eight-digit staff PINs")
    if len(key) < 32 or not redisUrl or not uri.startswith("postgresql+psycopg://"):
        raise RuntimeError(
            "Production requires PostgreSQL DATABASE_URL, REDIS_URL and a random SECRET_KEY of at least 32 characters"
        )
    if not baseUrl.startswith("https://") or not os.getenv("SMTP_HOST"):
        raise RuntimeError("Production requires an HTTPS BASE_URL and SMTP_HOST")
    if not clamdHost and os.getenv("MALWARE_SCAN") != "off":
        raise RuntimeError(
            "Production requires CLAMD_HOST, or set MALWARE_SCAN=off to accept that risk"
        )
if not key:
    folder = Path(app.instance_path)
    folder.mkdir(exist_ok=True)
    path = folder / "session.key"
    if not path.exists():
        path.write_text(secrets.token_hex(32))
        path.chmod(0o600)
    key = path.read_text().strip()
app.config.update(
    SECRET_KEY=key,
    SQLALCHEMY_DATABASE_URI=uri,
    SQLALCHEMY_ENGINE_OPTIONS={
        "pool_pre_ping": True,
        # Neon suspends idle connections, and its pooler cannot use server-side prepared statements.
        **(
            {"pool_recycle": 300, "connect_args": {"prepare_threshold": None}}
            if uri.startswith("postgresql")
            else {}
        ),
    },
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SECURE=prod,
    SESSION_COOKIE_SAMESITE="Lax",
    PERMANENT_SESSION_LIFETIME=timedelta(hours=4),
    MAX_CONTENT_LENGTH=4 * 1024 * 1024,
    MAX_FORM_PARTS=60,
    BASE_URL=baseUrl,
    CLAMD_HOST=clamdHost,
    CLAMD_PORT=int(os.getenv("CLAMD_PORT", "3310")),
    ADMIN_TOTP_REQUIRED=os.getenv("ADMIN_TOTP_REQUIRED", "1" if prod else "0") == "1",
)
hops = int(os.getenv("TRUSTED_PROXY_HOPS", "0"))
if hops:
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=hops, x_proto=0)
db.init_app(app)
Migrate(app, db)
limiter.init_app(app)
cache = (
    Redis.from_url(redisUrl, socket_timeout=2, socket_connect_timeout=2)
    if redisUrl
    else None
)
app.extensions["cache"] = cache
# MAIL_QUEUE=off sends during the request, for hosts that cannot run a worker process.
useQueue = cache is not None and os.getenv("MAIL_QUEUE") != "off"
app.extensions["mailQueue"] = Queue("mail", connection=cache) if useQueue else None


# Must be registered before CSRFProtect, which reads the form. A signed-in profile upload that is
# somewhat too large is still read, so the per-file checks can reject it and keep the typed input.
@app.before_request
def profile_upload_room():
    if request.endpoint == "main.profile" and "uid" in session:
        request.max_content_length = 12 * 1024 * 1024


CSRFProtect(app)


@app.before_request
def identify():
    g.user = None
    if request.endpoint in ("static", "health"):
        return
    if "uid" in session:
        user = db.session.get(User, session["uid"])
        if user and user.active and user.version == session.get("version"):
            g.user = user
        else:
            session.clear()
    if (
        g.user
        and g.user.role == "admin"
        and app.config["ADMIN_TOTP_REQUIRED"]
        and not g.user.totpSecret
        and request.endpoint not in ("auth.security", "auth.logout")
    ):
        return redirect(url_for("auth.security"))


@app.after_request
def headers(r):
    r.headers["Content-Security-Policy"] = (
        "default-src 'self'; img-src 'self' data:; base-uri 'none'; form-action 'self'; object-src 'none'; frame-ancestors 'none'"
    )
    r.headers["X-Frame-Options"] = "DENY"
    r.headers["X-Content-Type-Options"] = "nosniff"
    r.headers["Referrer-Policy"] = "same-origin"
    r.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    if request.endpoint != "static":
        r.headers["Cache-Control"] = "private, no-store"
    return r


@app.errorhandler(RedisError)
def outage(e):
    return render_template("error.html", code=503), 503


@app.errorhandler(HTTPException)
def error(e):
    response = e.get_response()
    # Only show messages written by this app, not library defaults
    custom = (
        e.code in (400, 409, 413)
        and not isinstance(e, CSRFError)
        and e.description != type(e).description
    )
    response.data = render_template(
        "error.html", code=e.code, detail=e.description if custom else None
    )
    return response


@app.errorhandler(IntegrityError)
def conflict(e):
    db.session.rollback()
    return render_template("error.html", code=409), 409


@app.get("/health")
def health():
    db.session.execute(db.text("select 1 from users limit 1"))
    if cache:
        cache.ping()
    return {"status": "ok"}


@app.cli.command("create-admin")
@click.option("--email", prompt=True)
@click.password_option()
def createAdmin(email, password):
    email = validate_email(email, check_deliverability=False).normalized.lower()
    if len(password) < 12 or len(password) > 128:
        raise click.ClickException("Use 12–128 characters")
    if User.query.filter_by(email=email).first():
        raise click.ClickException("Email already registered")
    db.session.add(
        User(
            email=email,
            name="Placement Office",
            role="admin",
            password=generate_password_hash(password),
            verified=True,
        )
    )
    db.session.commit()
    click.echo("Administrator created")


from views import register
from services import ops

register(app)
ops.register(app)
if __name__ == "__main__":
    app.run(debug=False)
