"""Evolve the integration database into the catalog application schema.

Keep historical revisions unchanged. Only the exact documented synthetic row
is removed; other preexisting Game rows retain their identifiers and titles.
"""

from alembic import op

revision = "0003_application_schema"
down_revision = "0002_defer_dlc"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("DELETE FROM poc.game WHERE game_id = 1 AND title = 'Fixture Game'")
    op.execute("ALTER TABLE poc.game SET SCHEMA public")
    op.execute("ALTER TABLE public.game RENAME COLUMN game_id TO appid")
    op.execute("""
        ALTER TABLE public.game
            ADD COLUMN release_date DATE,
            ADD COLUMN windows BOOLEAN,
            ADD COLUMN mac BOOLEAN,
            ADD COLUMN linux BOOLEAN,
            ADD COLUMN price NUMERIC(12, 2) CHECK (price >= 0),
            ADD COLUMN price_currency TEXT CHECK (price_currency ~ '^[A-Z]{3}$'),
            ADD COLUMN required_age SMALLINT CHECK (required_age >= 0)
    """)
    op.execute("""
        CREATE TABLE public.source_snapshot (
            source_snapshot_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            source_name TEXT NOT NULL CHECK (length(trim(source_name)) > 0),
            source_url TEXT NOT NULL CHECK (length(trim(source_url)) > 0),
            dataset_version TEXT,
            file_sha256 TEXT NOT NULL CHECK (file_sha256 ~ '^[0-9a-f]{64}$'),
            downloaded_at TIMESTAMPTZ,
            imported_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
            observed_at TIMESTAMPTZ,
            UNIQUE (source_name, file_sha256)
        )
    """)
    op.execute("""
        CREATE TABLE public.genre (
            name TEXT PRIMARY KEY CHECK (name = trim(name) AND length(name) > 0)
        )
    """)
    op.execute("""
        CREATE TABLE public.tag (
            name TEXT PRIMARY KEY CHECK (name = trim(name) AND length(name) > 0)
        )
    """)
    op.execute("""
        CREATE TABLE public.developer (
            name TEXT PRIMARY KEY CHECK (name = trim(name) AND length(name) > 0)
        )
    """)
    op.execute("""
        CREATE TABLE public.publisher (
            name TEXT PRIMARY KEY CHECK (name = trim(name) AND length(name) > 0)
        )
    """)
    op.execute("""
        CREATE TABLE public.game_genre (
            appid BIGINT REFERENCES public.game(appid),
            genre_name TEXT REFERENCES public.genre(name),
            PRIMARY KEY (appid, genre_name)
        )
    """)
    op.execute("""
        CREATE TABLE public.game_tag (
            appid BIGINT REFERENCES public.game(appid),
            tag_name TEXT REFERENCES public.tag(name),
            weight BIGINT CHECK (weight >= 0),
            PRIMARY KEY (appid, tag_name)
        )
    """)
    op.execute("""
        CREATE TABLE public.game_developer (
            appid BIGINT REFERENCES public.game(appid),
            developer_name TEXT REFERENCES public.developer(name),
            PRIMARY KEY (appid, developer_name)
        )
    """)
    op.execute("""
        CREATE TABLE public.game_publisher (
            appid BIGINT REFERENCES public.game(appid),
            publisher_name TEXT REFERENCES public.publisher(name),
            PRIMARY KEY (appid, publisher_name)
        )
    """)
    op.execute("""
        CREATE TABLE public.review (
            appid BIGINT REFERENCES public.game(appid),
            source_snapshot_id BIGINT REFERENCES public.source_snapshot,
            positive_review_count BIGINT NOT NULL CHECK (positive_review_count >= 0),
            negative_review_count BIGINT NOT NULL CHECK (negative_review_count >= 0),
            total_review_count BIGINT GENERATED ALWAYS AS
                (positive_review_count + negative_review_count) STORED,
            PRIMARY KEY (appid, source_snapshot_id)
        )
    """)
    op.execute("""
        CREATE TABLE public.game_snapshot_metrics (
            appid BIGINT REFERENCES public.game(appid),
            source_snapshot_id BIGINT REFERENCES public.source_snapshot,
            average_playtime_minutes NUMERIC CHECK (average_playtime_minutes >= 0),
            median_playtime_minutes NUMERIC CHECK (median_playtime_minutes >= 0),
            owners_lower BIGINT,
            owners_upper BIGINT,
            average_playtime_quality TEXT CHECK (average_playtime_quality IN
                ('ambiguous_source_zero', 'missing_source_value', 'unverified_definition')),
            median_playtime_quality TEXT CHECK (median_playtime_quality IN
                ('ambiguous_source_zero', 'missing_source_value', 'unverified_definition')),
            PRIMARY KEY (appid, source_snapshot_id),
            CHECK ((owners_lower IS NULL AND owners_upper IS NULL) OR
                (owners_lower IS NOT NULL AND owners_upper IS NOT NULL
                 AND owners_lower >= 0 AND owners_upper >= owners_lower)),
            CHECK ((average_playtime_minutes IS NULL) =
                   (average_playtime_quality IS NOT NULL)),
            CHECK ((median_playtime_minutes IS NULL) =
                   (median_playtime_quality IS NOT NULL))
        )
    """)
    op.execute("""
        CREATE TABLE public.monthly_player_stats (
            appid BIGINT REFERENCES public.game(appid),
            month DATE CHECK (EXTRACT(DAY FROM month) = 1),
            avg_concurrent_players NUMERIC CHECK (avg_concurrent_players >= 0),
            peak_concurrent_players BIGINT CHECK (peak_concurrent_players >= 0),
            source_snapshot_id BIGINT NOT NULL REFERENCES public.source_snapshot,
            PRIMARY KEY (appid, month),
            CHECK (avg_concurrent_players <= peak_concurrent_players)
        )
    """)
    # Moving Game preserves its ACL. Retire only the old fixture reader's grant.
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'lootern_poc_reader') THEN
                REVOKE ALL ON public.game FROM lootern_poc_reader;
            END IF;
        END $$
    """)


def downgrade() -> None:
    raise RuntimeError(
        "The application migration removes synthetic data and adds catalog tables. "
        "Restore a verified backup instead of dropping application data."
    )
