"""workflows

Revision ID: d9cccde7e9c0
Revises: f6a4d0e3c852
Create Date: 2026-12-26 18:00:47.760364

"""

from alembic import op
import sqlalchemy as sa


revision = "d9cccde7e9c0"
down_revision = "f6a4d0e3c852"
branch_labels = None
depends_on = None


def stages(extended):
    statuses = "'applied','shortlisted','selected','rejected'"
    if extended:
        statuses += ",'waitlisted','withdrawn'"
    else:
        op.execute("UPDATE application SET status='rejected' WHERE status='withdrawn'")
        op.execute("UPDATE application SET status='applied' WHERE status='waitlisted'")
    bind = op.get_bind()
    check = f"status IN ({statuses})"
    if bind.dialect.name == "sqlite":
        op.execute('CREATE TEMP TABLE saved_links AS SELECT id, "applicationId" FROM slot')
        op.execute(
            f"CREATE TABLE app_copy (id INTEGER PRIMARY KEY, student_id INTEGER NOT NULL REFERENCES student(id) ON DELETE CASCADE, drive_id INTEGER NOT NULL REFERENCES drive(id) ON DELETE CASCADE, created DATETIME NOT NULL, status VARCHAR(15) NOT NULL CHECK ({check}), UNIQUE(student_id,drive_id))"
        )
        op.execute("INSERT INTO app_copy SELECT id,student_id,drive_id,created,status FROM application")
        op.drop_table("application")
        op.rename_table("app_copy", "application")
        for key in ["student_id", "drive_id"]:
            op.create_index("ix_application_" + key, "application", [key])
        op.create_index("ix_drive_stage", "application", ["drive_id", "status"])
        op.execute(
            'UPDATE slot SET "applicationId"=(SELECT "applicationId" FROM saved_links WHERE saved_links.id=slot.id)'
        )
        op.execute("DROP TABLE saved_links")
    else:
        old = next(
            c for c in sa.inspect(bind).get_check_constraints("application") if "status" in c["sqltext"]
        )
        op.drop_constraint(old["name"], "application", type_="check")
        op.create_check_constraint("ck_application_stage", "application", check)


def upgrade():
    stages(True)
    op.create_table(
        "resume_choice",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("student.id", ondelete="CASCADE"), nullable=False),
        sa.Column("label", sa.String(60), nullable=False),
        sa.Column("content", sa.LargeBinary(), nullable=False),
        sa.Column("text", sa.Text()),
        sa.UniqueConstraint("user_id", "label"),
    )
    op.create_index("ix_resume_choice_user_id", "resume_choice", ["user_id"])
    op.create_table(
        "placement_policy",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("max_accept", sa.Integer(), nullable=False),
        sa.Column("stop_applications", sa.Boolean(), nullable=False),
        sa.Column("max_open", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "organization",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["id"], ["company.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "revision",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("fields", sa.JSON(), nullable=False),
        sa.Column("logo", sa.LargeBinary(), nullable=True),
        sa.ForeignKeyConstraint(["id"], ["company.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "membership",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("org", sa.Integer(), nullable=False),
        sa.Column("member", sa.Integer(), nullable=False),
        sa.Column("role", sa.String(length=16), nullable=False),
        sa.Column("accepted", sa.Boolean(), nullable=False),
        sa.CheckConstraint("role IN ('recruiter','interviewer')"),
        sa.ForeignKeyConstraint(["member"], ["company.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["org"], ["organization.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("member"),
    )
    with op.batch_alter_table("membership", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_membership_member"), ["member"], unique=False)
        batch_op.create_index(batch_op.f("ix_membership_org"), ["org"], unique=False)

    op.create_table(
        "saved_drive",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("student_id", sa.Integer(), nullable=False),
        sa.Column("drive_id", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["drive_id"], ["drive.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["student_id"], ["student.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("student_id", "drive_id"),
    )
    with op.batch_alter_table("saved_drive", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_saved_drive_drive_id"), ["drive_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_saved_drive_student_id"), ["student_id"], unique=False)

    op.create_table(
        "evaluation",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("application_id", sa.Integer(), nullable=False),
        sa.Column("round_id", sa.Integer(), nullable=False),
        sa.Column("reviewer", sa.Integer(), nullable=False),
        sa.Column("outcome", sa.String(length=12), nullable=False),
        sa.Column("score", sa.Integer(), nullable=True),
        sa.Column("notes", sa.String(length=1500), nullable=False),
        sa.CheckConstraint("score BETWEEN 1 AND 10"),
        sa.ForeignKeyConstraint(["application_id"], ["application.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["round_id"], ["round.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("application_id", "round_id"),
    )
    with op.batch_alter_table("evaluation", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_evaluation_application_id"), ["application_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_evaluation_round_id"), ["round_id"], unique=False)

    op.create_table(
        "history",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("application_id", sa.Integer(), nullable=False),
        sa.Column("event", sa.String(length=250), nullable=False),
        sa.Column("created", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["application_id"], ["application.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    with op.batch_alter_table("history", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_history_application_id"), ["application_id"], unique=False)

    op.create_table(
        "offer",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("application_id", sa.Integer(), nullable=False),
        sa.Column("amount", sa.Integer(), nullable=False),
        sa.Column("category", sa.String(length=20), nullable=False),
        sa.Column("deadline", sa.Date(), nullable=False),
        sa.Column("start", sa.Date(), nullable=False),
        sa.Column("terms", sa.Text(), nullable=False),
        sa.Column("recipient", sa.String(length=100), nullable=False),
        sa.Column("issuer", sa.String(length=100), nullable=False),
        sa.Column("issued", sa.Date(), nullable=False),
        sa.Column("decision", sa.String(length=16), nullable=False),
        sa.CheckConstraint("amount > 0"),
        sa.ForeignKeyConstraint(["application_id"], ["application.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("application_id"),
    )
    with op.batch_alter_table("offer", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_offer_application_id"), ["application_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_offer_decision"), ["decision"], unique=False)

    with op.batch_alter_table("company", schema=None) as batch_op:
        batch_op.add_column(sa.Column("correction", sa.String(length=300), nullable=True))

    with op.batch_alter_table("drive", schema=None) as batch_op:
        batch_op.add_column(sa.Column("pay", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("period", sa.String(length=10), nullable=True))
        batch_op.add_column(sa.Column("correction", sa.String(length=300), nullable=True))

    with op.batch_alter_table("slot", schema=None) as batch_op:
        batch_op.add_column(sa.Column("interviewer", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("reschedule", sa.String(length=250), nullable=True))
        batch_op.create_index(batch_op.f("ix_slot_interviewer"), ["interviewer"], unique=False)

    op.execute("INSERT INTO organization(id) SELECT id FROM company")
    op.execute(
        "INSERT INTO history(application_id,event,created) SELECT id,'Applied',created FROM application"
    )
    op.execute(
        "INSERT INTO history(application_id,event,created) SELECT id,'At migration · ' || status,CURRENT_TIMESTAMP FROM application WHERE status!='applied'"
    )
    op.execute("UPDATE gate_state SET hardware=NULL")


def downgrade():
    op.drop_table("resume_choice")
    op.drop_index("ix_slot_interviewer", table_name="slot")
    for table, key in [
        ("slot", "reschedule"),
        ("slot", "interviewer"),
        ("drive", "correction"),
        ("drive", "period"),
        ("drive", "pay"),
        ("company", "correction"),
    ]:
        op.drop_column(table, key)
    with op.batch_alter_table("offer", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_offer_decision"))
        batch_op.drop_index(batch_op.f("ix_offer_application_id"))

    op.drop_table("offer")
    with op.batch_alter_table("history", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_history_application_id"))

    op.drop_table("history")
    with op.batch_alter_table("evaluation", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_evaluation_round_id"))
        batch_op.drop_index(batch_op.f("ix_evaluation_application_id"))

    op.drop_table("evaluation")
    with op.batch_alter_table("saved_drive", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_saved_drive_student_id"))
        batch_op.drop_index(batch_op.f("ix_saved_drive_drive_id"))

    op.drop_table("saved_drive")
    with op.batch_alter_table("membership", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_membership_org"))
        batch_op.drop_index(batch_op.f("ix_membership_member"))

    op.drop_table("membership")
    op.drop_table("revision")
    op.drop_table("organization")
    op.drop_table("placement_policy")
    stages(False)
