"""Backups with restore checks, data retention and account recovery commands."""

import hashlib, json, os, sqlite3, subprocess, tempfile
from datetime import timedelta
from pathlib import Path
import click
from cryptography.fernet import Fernet
from flask import current_app
from sqlalchemy import create_engine, delete, func, inspect, select
from sqlalchemy.engine import make_url
from models import ResumeChoice, db, User, Student, Document, Notification, Audit, now, today
from services.notify import notify, flush
from services.scanner import infected, ScanError


def digest(data):
    return hashlib.sha256(data).hexdigest()


def pgArgs(url):
    """Connection details for pg_dump/pg_restore without putting the password in argv."""
    env = dict(os.environ)
    if url.password:
        env["PGPASSWORD"] = str(url.password)
    if url.query.get("sslmode"):
        env["PGSSLMODE"] = url.query["sslmode"]
    args = []
    for flag, value in (("-h", url.host), ("-p", url.port), ("-U", url.username)):
        if value:
            args += [flag, str(value)]
    return args, env


def run(command, env):
    done = subprocess.run(command, env=env, capture_output=True, text=True)
    if done.returncode:
        raise click.ClickException(f"{command[0]} failed: {done.stderr.strip()[:500]}")


def backup(folder, keepDays):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    url = db.engine.url
    sqlite = url.get_backend_name() == "sqlite"
    name = f"portal-{now():%Y%m%dT%H%M%S%fZ}.{'sqlite' if sqlite else 'dump'}"
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        raw = Path(tmp) / name
        if sqlite:
            source, target = sqlite3.connect(url.database), sqlite3.connect(raw)
            try:
                source.backup(target)
            finally:
                source.close()
                target.close()
        else:
            args, env = pgArgs(url)
            run(["pg_dump", "-Fc", "--no-owner", *args, "-f", str(raw), url.database], env)
        data = raw.read_bytes()
    secret = os.getenv("BACKUP_KEY")
    if secret:
        data = Fernet(secret).encrypt(data)
        name += ".enc"
    path = folder / name
    path.touch(mode=0o600)
    path.write_bytes(data)
    Path(str(path) + ".json").write_text(json.dumps({"sha256": digest(data)}))
    cutoff = (now() - timedelta(days=keepDays)).timestamp()
    for old in folder.glob("portal-*"):
        if not old.name.endswith(".json") and old != path and old.stat().st_mtime < cutoff:
            old.unlink()
            Path(str(old) + ".json").unlink(missing_ok=True)
    return path


def latest(folder):
    files = sorted(p for p in Path(folder).glob("portal-*") if not p.name.endswith(".json"))
    if not files:
        raise click.ClickException("No backups found")
    return files[-1]


def decrypted(path):
    data = path.read_bytes()
    manifest = json.loads(Path(str(path) + ".json").read_text())
    if digest(data) != manifest["sha256"]:
        raise click.ClickException("Checksum mismatch: the backup is damaged")
    if path.name.endswith(".enc"):
        if not os.getenv("BACKUP_KEY"):
            raise click.ClickException("Set BACKUP_KEY to read this backup")
        data = Fernet(os.environ["BACKUP_KEY"]).decrypt(data)
    return data


def counts(engine):
    present = set(inspect(engine).get_table_names())
    needed = set(db.metadata.tables) | {"alembic_version"}
    if needed - present:
        raise click.ClickException(
            "Restored copy is missing tables: " + ", ".join(sorted(needed - present))
        )
    with engine.connect() as conn:
        return {t.name: conn.scalar(select(func.count()).select_from(t)) for t in db.metadata.sorted_tables}


def verify(path, scratch=""):
    """Restore into a throwaway database and check that it is usable."""
    data = decrypted(path)
    with tempfile.TemporaryDirectory() as tmp:
        raw = Path(tmp) / "restore"
        raw.write_bytes(data)
        if ".sqlite" in path.name:
            conn = sqlite3.connect(raw)
            try:
                if conn.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                    raise click.ClickException("Integrity check failed")
                if conn.execute("PRAGMA foreign_key_check").fetchone():
                    raise click.ClickException("Foreign key check failed")
            finally:
                conn.close()
            engine = create_engine("sqlite:///" + raw.as_posix())
            try:
                return counts(engine)
            finally:
                engine.dispose()
        if not scratch:
            raise click.ClickException("Set VERIFY_DATABASE_URL to an empty scratch database")
        url = make_url(scratch.replace("postgresql://", "postgresql+psycopg://", 1))
        live = db.engine.url
        if (url.host, url.port or 5432, url.database) == (live.host, live.port or 5432, live.database):
            raise click.ClickException("The scratch database must not be the live database")
        engine = create_engine(url)
        try:
            if inspect(engine).get_table_names():
                raise click.ClickException("Scratch database is not empty; refusing to touch it")
            args, env = pgArgs(url)
            try:
                run(
                    ["pg_restore", "--no-owner", "--exit-on-error", *args, "-d", url.database, str(raw)],
                    env,
                )
                return counts(engine)
            finally:
                with engine.begin() as conn:
                    conn.exec_driver_sql("DROP SCHEMA public CASCADE")
                    conn.exec_driver_sql("CREATE SCHEMA public")
        finally:
            engine.dispose()


def retention(apply):
    """Apply the rules in RETENTION.md. With apply=False, only count what would go."""
    days = lambda name, default: now() - timedelta(days=int(os.getenv(name, default)))
    graduated = select(Student.id).where(
        Student.year < today().year - int(os.getenv("KEEP_GRADUATED_YEARS", "1"))
    )
    from models import GateIp, GateFail

    rules = {
        "saved résumés": (ResumeChoice, [ResumeChoice.user_id.in_(graduated)]),
        "gate addresses": (GateIp, [GateIp.created < days("KEEP_GATE_DAYS", 30)]),
        "old gate attempts": (GateFail, [GateFail.created < days("KEEP_GATE_DAYS", 30)]),
        "unverified accounts": (
            User,
            [
                User.verified.is_(False),
                User.role != "admin",
                User.created < days("KEEP_UNVERIFIED_DAYS", 7),
            ],
        ),
        "read notifications": (
            Notification,
            [Notification.read.is_(True), Notification.created < days("KEEP_NOTIFICATION_DAYS", 90)],
        ),
        "audit entries": (Audit, [Audit.created < days("KEEP_AUDIT_DAYS", 730)]),
        "graduates' résumés and photos": (Document, [Document.user_id.in_(graduated)]),
    }
    result = {}
    for label, (model, where) in rules.items():
        result[label] = db.session.scalar(select(func.count()).select_from(model).where(*where))
        if apply and result[label]:
            db.session.execute(delete(model).where(*where).execution_options(synchronize_session=False))
    if apply:
        if any(result.values()):
            summary = "Retention removed " + str(sum(result.values())) + " records"
            db.session.add(Audit(actor=0, action=summary, target="System"))
        db.session.commit()
    return result


def rescan(apply):
    """Scan every stored upload. With apply=True, remove infected files and tell their owners."""
    if not current_app.config["CLAMD_HOST"]:
        raise click.ClickException("Set CLAMD_HOST to the ClamAV daemon first")
    checked, found = 0, []
    for model, i in [
        (model, i) for model in (Document, ResumeChoice) for i in db.session.scalars(select(model.id))
    ]:
        document = db.session.get(model, i)
        if not document:
            continue
        try:
            bad = infected(document.content)
        except ScanError as error:
            raise click.ClickException(f"Stopped after {checked} files: {error}")
        checked += 1
        if bad:
            label = "résumé" if model is ResumeChoice or document.kind == "resume" else "photo or logo"
            found.append((document.user_id, label))
            if apply:
                db.session.delete(document)
                db.session.add(
                    Audit(actor=0, action="Removed infected upload", target=f"User #{document.user_id}")
                )
                notify(
                    document.user_id,
                    f"Your {label} failed a malware scan and was removed. Please upload a clean file.",
                    "/profile",
                )
                db.session.commit()
                flush()
        db.session.expire_all()
    return checked, found


def register(app):
    @app.cli.command("rescan")
    @click.option("--apply", is_flag=True, help="Remove infected files. Without this flag nothing changes.")
    def rescanCommand(apply):
        checked, found = rescan(apply)
        for userId, label in found:
            click.echo(f"{'Removed' if apply else 'Infected'}: {label} of user #{userId}")
        click.echo(f"Scanned {checked} files, {len(found)} infected")

    @app.cli.command("backup")
    @click.option("--dir", "folder", default="backups", show_default=True)
    @click.option("--keep-days", "keepDays", default=30, show_default=True)
    def backupCommand(folder, keepDays):
        click.echo(backup(folder, keepDays))

    @app.cli.command("verify-backup")
    @click.argument("path", required=False)
    @click.option("--dir", "folder", default="backups", show_default=True)
    def verifyCommand(path, folder):
        chosen = Path(path) if path else latest(folder)
        rows = verify(chosen, os.getenv("VERIFY_DATABASE_URL", ""))
        click.echo(f"Restore check passed: {chosen.name}")
        click.echo(", ".join(f"{k}={v}" for k, v in rows.items()))

    @app.cli.command("retention")
    @click.option("--apply", is_flag=True, help="Delete. Without this flag nothing changes.")
    def retentionCommand(apply):
        for label, n in retention(apply).items():
            click.echo(f"{'Removed' if apply else 'Would remove'} {n} {label}")

    @app.cli.command("reset-totp")
    @click.option("--email", prompt=True)
    def resetTotp(email):
        user = User.query.filter_by(email=email.strip().lower()).first()
        if not user:
            raise click.ClickException("No such account")
        user.totpSecret = user.totpStep = user.recovery = None
        db.session.add(Audit(actor=0, action="Reset two-factor login", target=f"User #{user.id}"))
        user.version += 1
        db.session.commit()
        click.echo("Two-factor login cleared; sign in and set it up again")
