"""Preserve artifact measurements and audit explicit imports without changing history."""

# SQL identifiers below are fixed revision literals, never source input.
# ruff: noqa: S608

from alembic import op

revision = "0004_source_imports"
down_revision = "0003_application_schema"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Revision 0003 did not record tag provenance. Refuse to invent it for old rows.
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT FROM public.game_tag) THEN
                RAISE EXCEPTION 'Legacy tag associations lack artifact provenance; preserve and explicitly map them before upgrading';
            END IF;
        END $$
    """)
    for entity in ("genre", "tag", "developer", "publisher"):
        # All identifiers are fixed migration literals, never imported source values.
        op.execute(f"""
            ALTER TABLE public.{entity}
                ADD COLUMN {entity}_id INTEGER GENERATED ALWAYS AS IDENTITY;
            ALTER TABLE public.game_{entity} DROP CONSTRAINT game_{entity}_{entity}_name_fkey;
            ALTER TABLE public.{entity} DROP CONSTRAINT {entity}_pkey;
            ALTER TABLE public.{entity} ADD PRIMARY KEY ({entity}_id), ADD UNIQUE (name);
            ALTER TABLE public.game_{entity} ADD COLUMN {entity}_id INTEGER;
            UPDATE public.game_{entity} j SET {entity}_id = l.{entity}_id
                FROM public.{entity} l WHERE j.{entity}_name = l.name;
            ALTER TABLE public.game_{entity} DROP CONSTRAINT game_{entity}_pkey;
            ALTER TABLE public.game_{entity} DROP COLUMN {entity}_name;
            ALTER TABLE public.game_{entity} ALTER COLUMN {entity}_id SET NOT NULL;
            ALTER TABLE public.game_{entity} DROP CONSTRAINT game_{entity}_appid_fkey;
            ALTER TABLE public.game_{entity}
                ADD FOREIGN KEY (appid) REFERENCES public.game ON DELETE CASCADE,
                ADD FOREIGN KEY ({entity}_id) REFERENCES public.{entity} ON DELETE CASCADE;
        """)
        if entity != "tag":
            op.execute(
                f"ALTER TABLE public.game_{entity} ADD PRIMARY KEY (appid, {entity}_id)"
            )
    op.execute("""
        ALTER TABLE public.game_tag RENAME COLUMN weight TO source_tag_votes;
        ALTER TABLE public.game_tag
            ADD COLUMN source_snapshot_id BIGINT NOT NULL REFERENCES public.source_snapshot,
            ADD PRIMARY KEY (appid, tag_id, source_snapshot_id);
        ALTER TABLE public.game
            ADD COLUMN catalog_source_snapshot_id BIGINT REFERENCES public.source_snapshot;
        ALTER TABLE public.review RENAME COLUMN total_review_count TO count_pair_total;
        ALTER TABLE public.review
            ADD COLUMN num_reviews_total BIGINT CHECK (num_reviews_total >= 0),
            ADD COLUMN pct_pos_total NUMERIC CHECK (pct_pos_total BETWEEN 0 AND 100);
        CREATE TABLE public.active_catalog (
            singleton BOOLEAN PRIMARY KEY DEFAULT TRUE CHECK (singleton),
            source_snapshot_id BIGINT NOT NULL REFERENCES public.source_snapshot
        );
        CREATE TABLE public.import_attempt (
            import_attempt_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            source_snapshot_id BIGINT NOT NULL REFERENCES public.source_snapshot,
            processing_version TEXT NOT NULL CHECK (length(trim(processing_version)) > 0),
            state TEXT NOT NULL CHECK (state IN ('running', 'succeeded', 'failed', 'noop')),
            started_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
            finished_at TIMESTAMPTZ,
            counts JSONB NOT NULL DEFAULT '{}',
            options JSONB NOT NULL DEFAULT '{}',
            failure_reason TEXT
        );
        CREATE TABLE public.import_staging (
            staging_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            import_attempt_id BIGINT NOT NULL REFERENCES public.import_attempt,
            source_row BIGINT NOT NULL CHECK (source_row > 0),
            appid BIGINT,
            reason TEXT NOT NULL,
            raw_fields JSONB NOT NULL
        );
        CREATE VIEW public.active_game AS
            SELECT g.* FROM public.game g JOIN public.active_catalog a
                ON g.catalog_source_snapshot_id = a.source_snapshot_id;
        CREATE VIEW public.active_game_tag AS
            SELECT t.* FROM public.game_tag t JOIN public.active_catalog a
                USING (source_snapshot_id);
        CREATE VIEW public.active_review AS
            SELECT r.*, 100.0 * positive_review_count / NULLIF(count_pair_total, 0)
                AS positive_percentage
            FROM public.review r JOIN public.active_catalog a USING (source_snapshot_id);
        CREATE VIEW public.active_game_snapshot_metrics AS
            SELECT m.* FROM public.game_snapshot_metrics m JOIN public.active_catalog a
                USING (source_snapshot_id);
    """)


def downgrade() -> None:
    raise RuntimeError(
        "Restore a verified backup; source history cannot be safely discarded."
    )
