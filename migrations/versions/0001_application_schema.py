"""Create the application schema from the agreed ER diagram."""

from alembic import op

revision = "0001_application_schema"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE public.game (
            appid BIGINT PRIMARY KEY CHECK (appid > 0),
            title TEXT NOT NULL CHECK (length(trim(title)) > 0),
            release_date DATE,
            windows BOOLEAN,
            mac BOOLEAN,
            linux BOOLEAN,
            price NUMERIC(12, 2) CHECK (price >= 0),
            required_age SMALLINT CHECK (required_age >= 0)
        )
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
            positive_review_count BIGINT NOT NULL CHECK (positive_review_count >= 0),
            negative_review_count BIGINT NOT NULL CHECK (negative_review_count >= 0),
            total_review_count BIGINT GENERATED ALWAYS AS
                (positive_review_count + negative_review_count) STORED,
            PRIMARY KEY (appid)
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


def downgrade() -> None:
    raise RuntimeError(
        "Restore a verified backup instead of dropping application data."
    )
