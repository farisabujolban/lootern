"""Retain exported review measurements independently of the derived count total."""

from alembic import op

revision = "0004_review_source_fields"
down_revision = "0003_lookup_ids"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE public.review
            ADD COLUMN num_reviews_total BIGINT CHECK (num_reviews_total >= 0),
            ADD COLUMN pct_pos_total NUMERIC CHECK (pct_pos_total BETWEEN 0 AND 100)
    """)


def downgrade() -> None:
    raise RuntimeError(
        "Restore a verified backup instead of discarding source reviews."
    )
