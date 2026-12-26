"""device passkeys"""

from alembic import op
import sqlalchemy as sa

revision = "e5f3c9d2b741"
down_revision = "d4e2b8c1a630"
branch_labels = depends_on = None


def upgrade():
    op.add_column("gate_state", sa.Column("publicKey", sa.LargeBinary))
    op.add_column("gate_state", sa.Column("hardware", sa.String(64)))


def downgrade():
    with op.batch_alter_table("gate_state") as t:
        t.drop_column("hardware")
        t.drop_column("publicKey")
