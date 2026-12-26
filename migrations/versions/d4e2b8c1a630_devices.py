"""device approval"""

from alembic import op
import sqlalchemy as sa

revision = "d4e2b8c1a630"
down_revision = "c3a9f1e7b520"
branch_labels = depends_on = None


def upgrade():
    op.add_column("gate_state", sa.Column("approved", sa.Boolean, nullable=False, server_default=sa.false()))
    op.add_column("gate_state", sa.Column("ip", sa.String(45)))
    op.add_column("gate_state", sa.Column("agent", sa.String(200)))


def downgrade():
    with op.batch_alter_table("gate_state") as t:
        t.drop_column("agent")
        t.drop_column("ip")
        t.drop_column("approved")
