"""Minimal synthetic Game and HasDLC subset of the original diagram."""

from alembic import op

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE poc.game (
            game_id BIGINT PRIMARY KEY CHECK (game_id > 0),
            title TEXT NOT NULL CHECK (length(trim(title)) > 0)
        )
    """)
    op.execute("""
        CREATE TABLE poc.has_dlc (
            base_game_id BIGINT REFERENCES poc.game(game_id),
            dlc_game_id BIGINT REFERENCES poc.game(game_id),
            PRIMARY KEY (base_game_id, dlc_game_id),
            CHECK (base_game_id <> dlc_game_id)
        )
    """)


def downgrade() -> None:
    raise RuntimeError("Recreate the disposable fixture; dropping Game loses data.")
