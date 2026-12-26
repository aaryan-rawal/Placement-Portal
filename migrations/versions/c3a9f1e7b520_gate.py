"""portal gate state and block list"""

from alembic import op
import sqlalchemy as sa

revision = "c3a9f1e7b520"
down_revision = "b7c1e4a9d210"
branch_labels = depends_on = None


def keys():
    return [
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("scope", sa.String(10), nullable=False),
        sa.Column("kind", sa.String(10), nullable=False),
        sa.Column("value", sa.String(64), nullable=False),
    ]


def upgrade():
    op.create_table(
        "gate_state",
        *keys(),
        sa.Column("fails", sa.Integer, nullable=False),
        sa.Column("strikes", sa.Integer, nullable=False),
        sa.UniqueConstraint("scope", "kind", "value"),
    )
    op.create_table(
        "block_list",
        *keys(),
        sa.Column("created", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("scope", "kind", "value"),
    )


def downgrade():
    op.drop_table("block_list")
    op.drop_table("gate_state")
