"""device addresses and new-device PIN failures"""

from alembic import op
import sqlalchemy as sa

revision = "f6a4d0e3c852"
down_revision = "e5f3c9d2b741"
branch_labels = depends_on = None


def created():
    return sa.Column("created", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False)


def upgrade():
    op.create_table(
        "gate_ip",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("scope", sa.String(10), nullable=False),
        sa.Column("value", sa.String(64), nullable=False),
        sa.Column("ip", sa.String(45), nullable=False),
        sa.Column("flagged", sa.Boolean, nullable=False),
        created(),
        sa.UniqueConstraint("scope", "value", "ip"),
    )
    op.create_table(
        "gate_fail",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("scope", sa.String(10), nullable=False),
        created(),
    )


def downgrade():
    op.drop_table("gate_fail")
    op.drop_table("gate_ip")
