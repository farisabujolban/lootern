"""Add descriptions and category relationships for game discovery."""

from alembic import op

revision = "0002_discovery_fields"
down_revision = "0001_application_schema"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE public.game ADD COLUMN short_description TEXT")
    op.execute("""
        CREATE TABLE public.category (
            name TEXT PRIMARY KEY CHECK (name = trim(name) AND length(name) > 0)
        )
    """)
    op.execute("""
        CREATE TABLE public.game_category (
            appid BIGINT REFERENCES public.game(appid),
            category_name TEXT REFERENCES public.category(name),
            PRIMARY KEY (appid, category_name)
        )
    """)


def downgrade() -> None:
    raise RuntimeError(
        "Restore a verified backup instead of discarding descriptions or categories."
    )
