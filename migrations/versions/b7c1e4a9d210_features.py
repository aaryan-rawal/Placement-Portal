"""verification, two-factor, notifications, interview slots, resume text

Revision ID: b7c1e4a9d210
Revises: 81707aace879
"""

from alembic import op
import sqlalchemy as sa

revision = "b7c1e4a9d210"
down_revision = "81707aace879"
branch_labels = None
depends_on = None


def fk(column, target, action="CASCADE"):
    return sa.ForeignKeyConstraint([column], [target], ondelete=action)


def upgrade():
    # Accounts that already exist are treated as verified so nobody is locked out.
    op.add_column("users", sa.Column("verified", sa.Boolean(), nullable=False, server_default=sa.true()))
    op.add_column("users", sa.Column("totpSecret", sa.String(length=200)))
    op.add_column("users", sa.Column("totpStep", sa.BigInteger()))
    op.add_column("users", sa.Column("recovery", sa.JSON()))
    op.add_column("document", sa.Column("text", sa.Text()))
    op.create_table(
        "notification",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("userId", sa.Integer(), nullable=False),
        sa.Column("message", sa.String(length=300), nullable=False),
        sa.Column("link", sa.String(length=200), nullable=False),
        sa.Column("read", sa.Boolean(), nullable=False),
        sa.Column("created", sa.DateTime(timezone=True), nullable=False),
        fk("userId", "users.id"),
    )
    op.create_index("ix_notification_userId", "notification", ["userId"])
    op.create_table(
        "round",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("driveId", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.UniqueConstraint("driveId", "name"),
        fk("driveId", "drive.id"),
    )
    op.create_index("ix_round_driveId", "round", ["driveId"])
    op.create_table(
        "slot",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("roundId", sa.Integer(), nullable=False),
        sa.Column("applicationId", sa.Integer()),
        sa.Column("studentId", sa.Integer()),
        sa.Column("startsAt", sa.DateTime(timezone=True), nullable=False),
        sa.Column("endsAt", sa.DateTime(timezone=True), nullable=False),
        sa.Column("venue", sa.String(length=200), nullable=False),
        sa.UniqueConstraint("roundId", "applicationId"),
        sa.CheckConstraint('"startsAt" < "endsAt"', name="ck_slot_order"),
        fk("roundId", "round.id"),
        fk("applicationId", "application.id", "SET NULL"),
        fk("studentId", "student.id", "SET NULL"),
    )
    for column in ("roundId", "applicationId", "studentId", "startsAt"):
        op.create_index("ix_slot_" + column, "slot", [column])
    if op.get_bind().dialect.name == "postgresql":
        # The database itself refuses two overlapping bookings for one student.
        op.execute("CREATE EXTENSION IF NOT EXISTS btree_gist")
        op.execute(
            "ALTER TABLE slot ADD CONSTRAINT ex_slot_student EXCLUDE USING gist "
            '("studentId" WITH =, tstzrange("startsAt", "endsAt") WITH &&) '
            'WHERE ("studentId" IS NOT NULL)'
        )


def downgrade():
    op.drop_table("slot")
    op.drop_table("round")
    op.drop_table("notification")
    # Plain DROP COLUMN keeps the existing CHECK constraints (a batch rebuild on SQLite would lose them).
    op.drop_column("document", "text")
    for column in ("recovery", "totpStep", "totpSecret", "verified"):
        op.drop_column("users", column)
