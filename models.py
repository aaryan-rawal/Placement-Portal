from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import event
from sqlalchemy.engine import Engine
import sqlite3

db = SQLAlchemy()
C = db.Column
S = db.String
I = db.Integer


def now():
    return datetime.now(timezone.utc)


def today():
    return datetime.now(ZoneInfo("Asia/Kolkata")).date()


@event.listens_for(Engine, "connect")
def foreign_keys(conn, record):
    if isinstance(conn, sqlite3.Connection):
        conn.execute("PRAGMA foreign_keys=ON")


def ref(target):
    return C(I, db.ForeignKey(target, ondelete="CASCADE"), nullable=False, index=True)


class User(db.Model):
    __tablename__ = "users"
    id = C(I, primary_key=True)
    name = C(S(100), nullable=False)
    email = C(S(254), unique=True, nullable=False)
    password = C(S(300), nullable=False)
    role = C(S(10), nullable=False, index=True)
    active = C(db.Boolean, nullable=False, default=True)
    version = C(I, nullable=False, default=1)
    created = C(db.DateTime(timezone=True), default=now, nullable=False)
    verified = C(db.Boolean, nullable=False, default=False)
    totpSecret = C(S(200))
    totpStep = C(db.BigInteger)
    recovery = C(db.JSON)
    __table_args__ = (
        db.CheckConstraint("role IN ('student','company','admin')"),
        {"sqlite_autoincrement": True},
    )


required_levels = ("10th", "12th", "Undergrad")
levels = (*required_levels, "Diploma", "Postgrad", "Other")


class Student(db.Model):
    uploads = db.relationship(
        "Document", primaryjoin="Student.id==foreign(Document.user_id)", viewonly=True, lazy="selectin"
    )
    education = db.relationship("Education", lazy="selectin", passive_deletes=True)

    @property
    def missing(self):
        fields = {
            "college": self.college,
            "degree": self.degree,
            "graduation year": self.year,
            "branch": self.branch,
            "CGPA": self.cgpa is not None,
            "skills": self.skills,
            "profile photo": any(d.kind == "image" for d in self.uploads),
        }
        absent = [k for k, v in fields.items() if not v]
        absent.extend(
            k for k in ("Current address", "Permanent address") if not (self.details or {}).get(k)
        )
        return absent + [k for k in required_levels if not any(e.level == k for e in self.education)]

    id = C(I, db.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    user = db.relationship(User, lazy="joined")
    college = C(S(150))
    degree = C(S(80))
    branch = C(S(80), index=True)
    cgpa = C(db.Numeric(4, 2))
    year = C(I, index=True)
    skills = C(S(500))
    details = C(db.JSON, default=dict, nullable=False)
    __table_args__ = (db.CheckConstraint("cgpa BETWEEN 0 AND 10"),)

    @property
    def complete(self):
        return not self.missing


class Company(db.Model):
    correction = C(S(300))
    id = C(I, db.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    user = db.relationship(User, lazy="joined")
    name = C(S(100), nullable=False, index=True)
    industry = C(S(100))
    headquarters = C(S(120))
    website = C(S(300))
    description = C(db.Text)
    details = C(db.JSON, default=dict, nullable=False)
    status = C(S(12), nullable=False, index=True, default="pending")
    __table_args__ = (db.CheckConstraint("status IN ('pending','approved','rejected')"),)


class Education(db.Model):
    id = C(I, primary_key=True)
    student_id = ref("student.id")
    level = C(S(80), nullable=False)
    institute = C(S(150), nullable=False)
    board = C(S(150))
    specialization = C(S(120))
    score = C(S(30))
    start = C(I)
    end = C(I)


class Document(db.Model):
    id = C(I, primary_key=True)
    user_id = ref("users.id")
    kind = C(S(10), nullable=False)
    content = db.deferred(C(db.LargeBinary, nullable=False))
    text = db.deferred(C(db.Text))
    __table_args__ = (
        db.UniqueConstraint("user_id", "kind"),
        db.CheckConstraint("kind IN ('resume','image')"),
    )


class Drive(db.Model):
    pay = C(I)
    period = C(S(10))
    correction = C(S(300))
    id = C(I, primary_key=True)
    company_id = ref("company.id")
    company = db.relationship(Company, lazy="joined")
    title = C(S(120), nullable=False)
    description = C(db.Text, nullable=False)
    location = C(S(120), nullable=False)
    salary = C(S(80))
    kind = C(S(32), nullable=False)
    skills = C(S(500))
    cgpa = C(db.Numeric(4, 2), nullable=False)
    year = C(I)
    branches = C(S(500))
    deadline = C(db.Date, nullable=False)
    status = C(S(12), nullable=False, default="pending")
    __table_args__ = (
        db.CheckConstraint("cgpa BETWEEN 0 AND 10"),
        db.CheckConstraint("status IN ('pending','approved','rejected','closed')"),
        db.Index("ix_drive_open", "status", "deadline"),
        db.Index("ix_company_drive", "company_id", "status"),
    )

    @property
    def open(self):
        return (
            self.status == "approved"
            and self.company.status == "approved"
            and self.company.user.active
            and self.deadline >= today()
        )

    def reason(self, s):
        if not self.open:
            return "Applications closed"
        if not s.complete:
            return "Complete your profile · " + ", ".join(s.missing)
        if s.cgpa < self.cgpa:
            return f"CGPA {s.cgpa} below minimum {self.cgpa}"
        if self.year and self.year != s.year:
            return f"Graduation year {s.year} differs from required year {self.year}"
        if self.branches and s.branch.casefold() not in {
            b.strip().casefold() for b in self.branches.split(",")
        }:
            return f"Branch outside criteria · your branch {s.branch} · eligible branches {self.branches}"
        return ""


class Application(db.Model):
    id = C(I, primary_key=True)
    student_id = ref("student.id")
    drive_id = ref("drive.id")
    student = db.relationship(Student, lazy="joined")
    drive = db.relationship(Drive, lazy="joined")
    created = C(db.DateTime(timezone=True), default=now, nullable=False)
    status = C(S(15), nullable=False, default="applied")
    __table_args__ = (
        db.UniqueConstraint("student_id", "drive_id"),
        db.Index("ix_drive_stage", "drive_id", "status"),
        db.CheckConstraint(
            "status IN ('applied','shortlisted','selected','rejected','withdrawn','waitlisted')"
        ),
    )


class Audit(db.Model):
    id = C(I, primary_key=True)
    actor = C(I, nullable=False)
    action = C(S(100), nullable=False)
    target = C(S(60), nullable=False)
    created = C(db.DateTime(timezone=True), default=now, nullable=False, index=True)


class Notification(db.Model):
    id = C(I, primary_key=True)
    userId = ref("users.id")
    message = C(S(300), nullable=False)
    link = C(S(200), nullable=False)
    read = C(db.Boolean, nullable=False, default=False)
    created = C(db.DateTime(timezone=True), default=now, nullable=False)


class Round(db.Model):
    id = C(I, primary_key=True)
    driveId = ref("drive.id")
    drive = db.relationship(Drive, lazy="joined")
    name = C(S(80), nullable=False)
    slots = db.relationship("Slot", order_by="Slot.startsAt, Slot.id", viewonly=True)
    __table_args__ = (db.UniqueConstraint("driveId", "name"),)


class Slot(db.Model):
    interviewer = C(I, index=True)
    reschedule = C(S(250))
    id = C(I, primary_key=True)
    roundId = ref("round.id")
    round = db.relationship(Round, lazy="joined")
    applicationId = C(I, db.ForeignKey("application.id", ondelete="SET NULL"), index=True)
    application = db.relationship(Application)
    studentId = C(I, db.ForeignKey("student.id", ondelete="SET NULL"), index=True)
    startsAt = C(db.DateTime(timezone=True), nullable=False, index=True)
    endsAt = C(db.DateTime(timezone=True), nullable=False)
    venue = C(S(200), nullable=False)
    __table_args__ = (
        db.UniqueConstraint("roundId", "applicationId"),
        db.CheckConstraint('"startsAt" < "endsAt"', name="ck_slot_order"),
    )


class GateState(db.Model):
    __tablename__ = "gate_state"
    id = C(I, primary_key=True)
    scope = C(S(10), nullable=False)
    kind = C(S(10), nullable=False)
    value = C(S(64), nullable=False)
    fails = C(I, nullable=False, default=0)
    strikes = C(I, nullable=False, default=0)
    approved = C(db.Boolean, nullable=False, default=False, server_default=db.false())
    ip = C(S(45))
    agent = C(S(200))
    publicKey = C(db.LargeBinary)
    hardware = C(S(64))
    __table_args__ = (db.UniqueConstraint("scope", "kind", "value"),)


class GateIp(db.Model):
    """Addresses seen per device. Internal record only; never shown and never used to block."""

    __tablename__ = "gate_ip"
    id = C(I, primary_key=True)
    scope = C(S(10), nullable=False)
    value = C(S(64), nullable=False)
    ip = C(S(45), nullable=False)
    flagged = C(db.Boolean, nullable=False, default=False)
    created = C(db.DateTime(timezone=True), server_default=db.func.now(), nullable=False)
    __table_args__ = (db.UniqueConstraint("scope", "value", "ip"),)


class GateFail(db.Model):
    """One wrong PIN from a device that has never entered the right one."""

    __tablename__ = "gate_fail"
    id = C(I, primary_key=True)
    scope = C(S(10), nullable=False)
    created = C(db.DateTime(timezone=True), server_default=db.func.now(), nullable=False)


class BlockList(db.Model):
    __tablename__ = "block_list"
    id = C(I, primary_key=True)
    scope = C(S(10), nullable=False)
    kind = C(S(10), nullable=False)
    value = C(S(64), nullable=False)
    created = C(db.DateTime(timezone=True), server_default=db.func.now(), nullable=False)
    __table_args__ = (db.UniqueConstraint("scope", "kind", "value"),)


class Organization(db.Model):
    id = C(I, db.ForeignKey("company.id", ondelete="CASCADE"), primary_key=True)
    owner = db.relationship(Company)


class Membership(db.Model):
    id = C(I, primary_key=True)
    org = ref("organization.id")
    member = ref("company.id")
    company = db.relationship(Company)
    organization = db.relationship(Organization)
    role = C(S(16), nullable=False)
    accepted = C(db.Boolean, default=False, nullable=False)
    __table_args__ = (
        db.UniqueConstraint("member"),
        db.CheckConstraint("role IN ('recruiter','interviewer')"),
    )


class SavedDrive(db.Model):
    id = C(I, primary_key=True)
    student_id = ref("student.id")
    drive_id = ref("drive.id")
    __table_args__ = (db.UniqueConstraint("student_id", "drive_id"),)


class History(db.Model):
    id = C(I, primary_key=True)
    application_id = ref("application.id")
    event = C(S(250), nullable=False)
    created = C(db.DateTime(timezone=True), default=now, nullable=False)


class Evaluation(db.Model):
    id = C(I, primary_key=True)
    application_id = ref("application.id")
    round_id = ref("round.id")
    reviewer = C(I, nullable=False)
    outcome = C(S(12), nullable=False)
    score = C(I)
    notes = C(S(1500), nullable=False)
    __table_args__ = (
        db.UniqueConstraint("application_id", "round_id"),
        db.CheckConstraint("score BETWEEN 1 AND 10"),
    )


class Offer(db.Model):
    id = C(I, primary_key=True)
    application_id = ref("application.id")
    application = db.relationship(
        Application, backref=db.backref("offer", uselist=False, passive_deletes=True)
    )
    amount = C(I, nullable=False)
    category = C(S(20), nullable=False)
    deadline = C(db.Date, nullable=False)
    start = C(db.Date, nullable=False)
    terms = C(db.Text, nullable=False)
    recipient = C(S(100), nullable=False)
    issuer = C(S(100), nullable=False)
    issued = C(db.Date, default=today, nullable=False)
    decision = C(S(16), nullable=False, default="pending", index=True)
    __table_args__ = (
        db.UniqueConstraint("application_id"),
        db.CheckConstraint("amount > 0"),
    )

    @property
    def state(self):
        return "expired" if self.decision == "pending" and self.deadline < today() else self.decision


class PlacementPolicy(db.Model):
    id = C(I, primary_key=True)
    max_accept = C(I, nullable=False, default=0)
    stop_applications = C(db.Boolean, default=False, nullable=False)
    max_open = C(I, nullable=False, default=0)


class Revision(db.Model):
    id = C(I, db.ForeignKey("company.id", ondelete="CASCADE"), primary_key=True)
    company = db.relationship(Company)
    fields = C(db.JSON, nullable=False)
    logo = db.deferred(C(db.LargeBinary))


class ResumeChoice(db.Model):
    id = C(I, primary_key=True)
    user_id = ref("student.id")
    label = C(S(60), nullable=False)
    content = db.deferred(C(db.LargeBinary, nullable=False))
    text = db.deferred(C(db.Text))
    __table_args__ = (db.UniqueConstraint("user_id", "label"),)
