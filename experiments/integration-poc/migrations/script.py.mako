"""${message}"""
from alembic import op

revision = ${repr(up_revision)}
down_revision = ${repr(down_revision)}
branch_labels = None
depends_on = None


def upgrade():
    raise NotImplementedError("Write and review explicit migration SQL.")


def downgrade():
    raise RuntimeError("No safe reversal has been defined.")
