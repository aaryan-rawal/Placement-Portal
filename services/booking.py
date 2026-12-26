"""Interview slot rules. Every booking path takes a write lock on the student first."""

from datetime import timezone
from zoneinfo import ZoneInfo
from sqlalchemy import select, update
from models import db, Student, Application, Slot, Round, Drive, now


class Refused(Exception):
    pass


def aware(value):
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def when(value):
    return aware(value).astimezone(ZoneInfo("Asia/Kolkata")).strftime("%d %b %Y, %H:%M IST")


def lock(model, i):
    """A no-op write: row lock on PostgreSQL, database write lock on SQLite."""
    db.session.execute(
        update(model).where(model.id == i).values(id=model.id).execution_options(synchronize_session=False)
    )


def book(studentId, slotId):
    lock(Student, studentId)
    slot = db.session.get(Slot, slotId, populate_existing=True)
    if not slot:
        raise Refused("That slot no longer exists.")
    drive = slot.round.drive
    application = db.session.scalar(
        select(Application)
        .where(Application.student_id == studentId)
        .where(Application.drive_id == drive.id)
        .execution_options(populate_existing=True)
    )
    if not application or application.status != "shortlisted":
        raise Refused("Only shortlisted applicants can book this interview.")
    if (
        drive.status not in ("approved", "closed")
        or drive.company.status != "approved"
        or not drive.company.user.active
    ):
        raise Refused("Interviews for this drive are not open.")
    from services.workflow import next_round

    if next_round(application) != slot.round:
        raise Refused("Complete the preceding round first.")
    if aware(slot.startsAt) <= now():
        raise Refused("That slot has already started.")
    if db.session.scalar(
        select(Slot.id).where(Slot.roundId == slot.roundId, Slot.applicationId == application.id)
    ):
        raise Refused("You already hold a slot in this round. Release it first.")
    if db.session.scalar(
        select(Slot.id)
        .where(Slot.studentId == studentId, Slot.startsAt < slot.endsAt, Slot.endsAt > slot.startsAt)
        .limit(1)
    ):
        raise Refused("This overlaps another interview you have booked.")
    taken = db.session.execute(
        update(Slot)
        .where(Slot.id == slot.id, Slot.applicationId.is_(None))
        .values(applicationId=application.id, studentId=studentId)
        .execution_options(synchronize_session=False)
    )
    if taken.rowcount != 1:
        raise Refused("Someone else just booked that slot.")
    db.session.expire(slot)
    return slot


def releaseAll(userId, role):
    """Free future bookings when a student or employer loses access. Returns affected student ids."""
    query = select(Slot).where(Slot.studentId.is_not(None), Slot.startsAt > now())
    if role == "student":
        query = query.where(Slot.studentId == userId)
    else:
        query = (
            query.join(Round, Round.id == Slot.roundId)
            .join(Drive, Drive.id == Round.driveId)
            .where(Drive.company_id == userId)
        )
    students = []
    for slot in db.session.scalars(query).all():
        students.append(slot.studentId)
        slot.applicationId = slot.studentId = slot.reschedule = None
    return set(students)


def release(applicationId):
    """Free every future slot held by an application. Returns how many were freed."""
    return db.session.execute(
        update(Slot)
        .where(Slot.applicationId == applicationId, Slot.startsAt > now())
        .values(applicationId=None, studentId=None, reschedule=None)
        .execution_options(synchronize_session=False)
    ).rowcount
