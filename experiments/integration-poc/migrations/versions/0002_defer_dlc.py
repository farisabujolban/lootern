"""Rehearse DLC deferral without modifying core Game data."""

from alembic import op

revision = "0002_defer_dlc"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("DROP TABLE poc.has_dlc")


def downgrade() -> None:
    raise RuntimeError("Recreating HasDLC cannot restore deleted relationships.")
