--
-- PostgreSQL database dump
--

\restrict looternTrustedMigrationSnapshot

-- Dumped from database version 17.11 (Debian 17.11-1.pgdg12+2)
-- Dumped by pg_dump version 17.11 (Debian 17.11-1.pgdg12+2)

SET statement_timeout = 0;
SET lock_timeout = 0;
SET idle_in_transaction_session_timeout = 0;
SET transaction_timeout = 0;
SET client_encoding = 'UTF8';
SET standard_conforming_strings = on;
SELECT pg_catalog.set_config('search_path', '', false);
SET check_function_bodies = false;
SET xmloption = content;
SET client_min_messages = warning;
SET row_security = off;

--
-- Name: poc; Type: SCHEMA; Schema: -; Owner: -
--

CREATE SCHEMA poc;


--
-- Name: public; Type: SCHEMA; Schema: -; Owner: -
--

CREATE SCHEMA IF NOT EXISTS public;


--
-- Name: SCHEMA public; Type: COMMENT; Schema: -; Owner: -
--

COMMENT ON SCHEMA public IS 'standard public schema';


SET default_tablespace = '';

SET default_table_access_method = heap;

--
-- Name: active_catalog; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.active_catalog (
    singleton boolean DEFAULT true NOT NULL,
    source_snapshot_id bigint NOT NULL,
    CONSTRAINT active_catalog_singleton_check CHECK (singleton)
);


--
-- Name: game; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.game (
    appid bigint NOT NULL,
    title text NOT NULL,
    release_date date,
    windows boolean,
    mac boolean,
    linux boolean,
    price numeric(12,2),
    price_currency text,
    required_age smallint,
    catalog_source_snapshot_id bigint,
    CONSTRAINT game_game_id_check CHECK ((appid > 0)),
    CONSTRAINT game_price_check CHECK ((price >= (0)::numeric)),
    CONSTRAINT game_price_currency_check CHECK ((price_currency ~ '^[A-Z]{3}$'::text)),
    CONSTRAINT game_required_age_check CHECK ((required_age >= 0)),
    CONSTRAINT game_title_check CHECK ((length(TRIM(BOTH FROM title)) > 0))
);


--
-- Name: active_game; Type: VIEW; Schema: public; Owner: -
--

CREATE VIEW public.active_game AS
 SELECT g.appid,
    g.title,
    g.release_date,
    g.windows,
    g.mac,
    g.linux,
    g.price,
    g.price_currency,
    g.required_age,
    g.catalog_source_snapshot_id
   FROM (public.game g
     JOIN public.active_catalog a ON ((g.catalog_source_snapshot_id = a.source_snapshot_id)));


--
-- Name: game_snapshot_metrics; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.game_snapshot_metrics (
    appid bigint NOT NULL,
    source_snapshot_id bigint NOT NULL,
    average_playtime_minutes numeric,
    median_playtime_minutes numeric,
    owners_lower bigint,
    owners_upper bigint,
    average_playtime_quality text,
    median_playtime_quality text,
    CONSTRAINT game_snapshot_metrics_average_playtime_minutes_check CHECK ((average_playtime_minutes >= (0)::numeric)),
    CONSTRAINT game_snapshot_metrics_average_playtime_quality_check CHECK ((average_playtime_quality = ANY (ARRAY['ambiguous_source_zero'::text, 'missing_source_value'::text, 'unverified_definition'::text]))),
    CONSTRAINT game_snapshot_metrics_check CHECK ((((owners_lower IS NULL) AND (owners_upper IS NULL)) OR ((owners_lower IS NOT NULL) AND (owners_upper IS NOT NULL) AND (owners_lower >= 0) AND (owners_upper >= owners_lower)))),
    CONSTRAINT game_snapshot_metrics_check1 CHECK (((average_playtime_minutes IS NULL) = (average_playtime_quality IS NOT NULL))),
    CONSTRAINT game_snapshot_metrics_check2 CHECK (((median_playtime_minutes IS NULL) = (median_playtime_quality IS NOT NULL))),
    CONSTRAINT game_snapshot_metrics_median_playtime_minutes_check CHECK ((median_playtime_minutes >= (0)::numeric)),
    CONSTRAINT game_snapshot_metrics_median_playtime_quality_check CHECK ((median_playtime_quality = ANY (ARRAY['ambiguous_source_zero'::text, 'missing_source_value'::text, 'unverified_definition'::text])))
);


--
-- Name: active_game_snapshot_metrics; Type: VIEW; Schema: public; Owner: -
--

CREATE VIEW public.active_game_snapshot_metrics AS
 SELECT m.appid,
    m.source_snapshot_id,
    m.average_playtime_minutes,
    m.median_playtime_minutes,
    m.owners_lower,
    m.owners_upper,
    m.average_playtime_quality,
    m.median_playtime_quality
   FROM (public.game_snapshot_metrics m
     JOIN public.active_catalog a USING (source_snapshot_id));


--
-- Name: game_tag; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.game_tag (
    appid bigint NOT NULL,
    source_tag_votes bigint,
    tag_id integer NOT NULL,
    source_snapshot_id bigint NOT NULL,
    CONSTRAINT game_tag_weight_check CHECK ((source_tag_votes >= 0))
);


--
-- Name: active_game_tag; Type: VIEW; Schema: public; Owner: -
--

CREATE VIEW public.active_game_tag AS
 SELECT t.appid,
    t.source_tag_votes,
    t.tag_id,
    t.source_snapshot_id
   FROM (public.game_tag t
     JOIN public.active_catalog a USING (source_snapshot_id));


--
-- Name: review; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.review (
    appid bigint NOT NULL,
    source_snapshot_id bigint NOT NULL,
    positive_review_count bigint NOT NULL,
    negative_review_count bigint NOT NULL,
    count_pair_total bigint GENERATED ALWAYS AS ((positive_review_count + negative_review_count)) STORED,
    num_reviews_total bigint,
    pct_pos_total numeric,
    CONSTRAINT review_negative_review_count_check CHECK ((negative_review_count >= 0)),
    CONSTRAINT review_num_reviews_total_check CHECK ((num_reviews_total >= 0)),
    CONSTRAINT review_pct_pos_total_check CHECK (((pct_pos_total >= (0)::numeric) AND (pct_pos_total <= (100)::numeric))),
    CONSTRAINT review_positive_review_count_check CHECK ((positive_review_count >= 0))
);


--
-- Name: active_review; Type: VIEW; Schema: public; Owner: -
--

CREATE VIEW public.active_review AS
 SELECT r.appid,
    r.source_snapshot_id,
    r.positive_review_count,
    r.negative_review_count,
    r.count_pair_total,
    r.num_reviews_total,
    r.pct_pos_total,
    ((100.0 * (r.positive_review_count)::numeric) / (NULLIF(r.count_pair_total, 0))::numeric) AS positive_percentage
   FROM (public.review r
     JOIN public.active_catalog a USING (source_snapshot_id));


--
-- Name: developer; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.developer (
    name text NOT NULL,
    developer_id integer NOT NULL,
    CONSTRAINT developer_name_check CHECK (((name = TRIM(BOTH FROM name)) AND (length(name) > 0)))
);


--
-- Name: developer_developer_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.developer ALTER COLUMN developer_id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.developer_developer_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: game_developer; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.game_developer (
    appid bigint NOT NULL,
    developer_id integer NOT NULL
);


--
-- Name: game_genre; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.game_genre (
    appid bigint NOT NULL,
    genre_id integer NOT NULL
);


--
-- Name: game_publisher; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.game_publisher (
    appid bigint NOT NULL,
    publisher_id integer NOT NULL
);


--
-- Name: genre; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.genre (
    name text NOT NULL,
    genre_id integer NOT NULL,
    CONSTRAINT genre_name_check CHECK (((name = TRIM(BOTH FROM name)) AND (length(name) > 0)))
);


--
-- Name: genre_genre_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.genre ALTER COLUMN genre_id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.genre_genre_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: import_attempt; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.import_attempt (
    import_attempt_id bigint NOT NULL,
    source_snapshot_id bigint NOT NULL,
    processing_version text NOT NULL,
    state text NOT NULL,
    started_at timestamp with time zone DEFAULT CURRENT_TIMESTAMP NOT NULL,
    finished_at timestamp with time zone,
    counts jsonb DEFAULT '{}'::jsonb NOT NULL,
    options jsonb DEFAULT '{}'::jsonb NOT NULL,
    failure_reason text,
    CONSTRAINT import_attempt_processing_version_check CHECK ((length(TRIM(BOTH FROM processing_version)) > 0)),
    CONSTRAINT import_attempt_state_check CHECK ((state = ANY (ARRAY['running'::text, 'succeeded'::text, 'failed'::text, 'noop'::text])))
);


--
-- Name: import_attempt_import_attempt_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.import_attempt ALTER COLUMN import_attempt_id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.import_attempt_import_attempt_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: import_staging; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.import_staging (
    staging_id bigint NOT NULL,
    import_attempt_id bigint NOT NULL,
    source_row bigint NOT NULL,
    appid bigint,
    reason text NOT NULL,
    raw_fields jsonb NOT NULL,
    CONSTRAINT import_staging_source_row_check CHECK ((source_row > 0))
);


--
-- Name: import_staging_staging_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.import_staging ALTER COLUMN staging_id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.import_staging_staging_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: monthly_player_stats; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.monthly_player_stats (
    appid bigint NOT NULL,
    month date NOT NULL,
    avg_concurrent_players numeric,
    peak_concurrent_players bigint,
    source_snapshot_id bigint NOT NULL,
    CONSTRAINT monthly_player_stats_avg_concurrent_players_check CHECK ((avg_concurrent_players >= (0)::numeric)),
    CONSTRAINT monthly_player_stats_check CHECK ((avg_concurrent_players <= (peak_concurrent_players)::numeric)),
    CONSTRAINT monthly_player_stats_month_check CHECK ((EXTRACT(day FROM month) = (1)::numeric)),
    CONSTRAINT monthly_player_stats_peak_concurrent_players_check CHECK ((peak_concurrent_players >= 0))
);


--
-- Name: publisher; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.publisher (
    name text NOT NULL,
    publisher_id integer NOT NULL,
    CONSTRAINT publisher_name_check CHECK (((name = TRIM(BOTH FROM name)) AND (length(name) > 0)))
);


--
-- Name: publisher_publisher_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.publisher ALTER COLUMN publisher_id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.publisher_publisher_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: source_snapshot; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.source_snapshot (
    source_snapshot_id bigint NOT NULL,
    source_name text NOT NULL,
    source_url text NOT NULL,
    dataset_version text,
    file_sha256 text NOT NULL,
    downloaded_at timestamp with time zone,
    imported_at timestamp with time zone DEFAULT CURRENT_TIMESTAMP NOT NULL,
    observed_at timestamp with time zone,
    CONSTRAINT source_snapshot_file_sha256_check CHECK ((file_sha256 ~ '^[0-9a-f]{64}$'::text)),
    CONSTRAINT source_snapshot_source_name_check CHECK ((length(TRIM(BOTH FROM source_name)) > 0)),
    CONSTRAINT source_snapshot_source_url_check CHECK ((length(TRIM(BOTH FROM source_url)) > 0))
);


--
-- Name: source_snapshot_source_snapshot_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.source_snapshot ALTER COLUMN source_snapshot_id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.source_snapshot_source_snapshot_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: tag; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.tag (
    name text NOT NULL,
    tag_id integer NOT NULL,
    CONSTRAINT tag_name_check CHECK (((name = TRIM(BOTH FROM name)) AND (length(name) > 0)))
);


--
-- Name: tag_tag_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.tag ALTER COLUMN tag_id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.tag_tag_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: active_catalog active_catalog_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.active_catalog
    ADD CONSTRAINT active_catalog_pkey PRIMARY KEY (singleton);


--
-- Name: developer developer_name_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.developer
    ADD CONSTRAINT developer_name_key UNIQUE (name);


--
-- Name: developer developer_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.developer
    ADD CONSTRAINT developer_pkey PRIMARY KEY (developer_id);


--
-- Name: game_developer game_developer_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.game_developer
    ADD CONSTRAINT game_developer_pkey PRIMARY KEY (appid, developer_id);


--
-- Name: game_genre game_genre_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.game_genre
    ADD CONSTRAINT game_genre_pkey PRIMARY KEY (appid, genre_id);


--
-- Name: game game_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.game
    ADD CONSTRAINT game_pkey PRIMARY KEY (appid);


--
-- Name: game_publisher game_publisher_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.game_publisher
    ADD CONSTRAINT game_publisher_pkey PRIMARY KEY (appid, publisher_id);


--
-- Name: game_snapshot_metrics game_snapshot_metrics_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.game_snapshot_metrics
    ADD CONSTRAINT game_snapshot_metrics_pkey PRIMARY KEY (appid, source_snapshot_id);


--
-- Name: game_tag game_tag_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.game_tag
    ADD CONSTRAINT game_tag_pkey PRIMARY KEY (appid, tag_id, source_snapshot_id);


--
-- Name: genre genre_name_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.genre
    ADD CONSTRAINT genre_name_key UNIQUE (name);


--
-- Name: genre genre_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.genre
    ADD CONSTRAINT genre_pkey PRIMARY KEY (genre_id);


--
-- Name: import_attempt import_attempt_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.import_attempt
    ADD CONSTRAINT import_attempt_pkey PRIMARY KEY (import_attempt_id);


--
-- Name: import_staging import_staging_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.import_staging
    ADD CONSTRAINT import_staging_pkey PRIMARY KEY (staging_id);


--
-- Name: monthly_player_stats monthly_player_stats_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.monthly_player_stats
    ADD CONSTRAINT monthly_player_stats_pkey PRIMARY KEY (appid, month);


--
-- Name: publisher publisher_name_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.publisher
    ADD CONSTRAINT publisher_name_key UNIQUE (name);


--
-- Name: publisher publisher_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.publisher
    ADD CONSTRAINT publisher_pkey PRIMARY KEY (publisher_id);


--
-- Name: review review_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.review
    ADD CONSTRAINT review_pkey PRIMARY KEY (appid, source_snapshot_id);


--
-- Name: source_snapshot source_snapshot_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.source_snapshot
    ADD CONSTRAINT source_snapshot_pkey PRIMARY KEY (source_snapshot_id);


--
-- Name: source_snapshot source_snapshot_source_name_file_sha256_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.source_snapshot
    ADD CONSTRAINT source_snapshot_source_name_file_sha256_key UNIQUE (source_name, file_sha256);


--
-- Name: tag tag_name_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.tag
    ADD CONSTRAINT tag_name_key UNIQUE (name);


--
-- Name: tag tag_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.tag
    ADD CONSTRAINT tag_pkey PRIMARY KEY (tag_id);


--
-- Name: active_catalog active_catalog_source_snapshot_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.active_catalog
    ADD CONSTRAINT active_catalog_source_snapshot_id_fkey FOREIGN KEY (source_snapshot_id) REFERENCES public.source_snapshot(source_snapshot_id);


--
-- Name: game game_catalog_source_snapshot_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.game
    ADD CONSTRAINT game_catalog_source_snapshot_id_fkey FOREIGN KEY (catalog_source_snapshot_id) REFERENCES public.source_snapshot(source_snapshot_id);


--
-- Name: game_developer game_developer_appid_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.game_developer
    ADD CONSTRAINT game_developer_appid_fkey FOREIGN KEY (appid) REFERENCES public.game(appid) ON DELETE CASCADE;


--
-- Name: game_developer game_developer_developer_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.game_developer
    ADD CONSTRAINT game_developer_developer_id_fkey FOREIGN KEY (developer_id) REFERENCES public.developer(developer_id) ON DELETE CASCADE;


--
-- Name: game_genre game_genre_appid_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.game_genre
    ADD CONSTRAINT game_genre_appid_fkey FOREIGN KEY (appid) REFERENCES public.game(appid) ON DELETE CASCADE;


--
-- Name: game_genre game_genre_genre_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.game_genre
    ADD CONSTRAINT game_genre_genre_id_fkey FOREIGN KEY (genre_id) REFERENCES public.genre(genre_id) ON DELETE CASCADE;


--
-- Name: game_publisher game_publisher_appid_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.game_publisher
    ADD CONSTRAINT game_publisher_appid_fkey FOREIGN KEY (appid) REFERENCES public.game(appid) ON DELETE CASCADE;


--
-- Name: game_publisher game_publisher_publisher_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.game_publisher
    ADD CONSTRAINT game_publisher_publisher_id_fkey FOREIGN KEY (publisher_id) REFERENCES public.publisher(publisher_id) ON DELETE CASCADE;


--
-- Name: game_snapshot_metrics game_snapshot_metrics_appid_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.game_snapshot_metrics
    ADD CONSTRAINT game_snapshot_metrics_appid_fkey FOREIGN KEY (appid) REFERENCES public.game(appid);


--
-- Name: game_snapshot_metrics game_snapshot_metrics_source_snapshot_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.game_snapshot_metrics
    ADD CONSTRAINT game_snapshot_metrics_source_snapshot_id_fkey FOREIGN KEY (source_snapshot_id) REFERENCES public.source_snapshot(source_snapshot_id);


--
-- Name: game_tag game_tag_appid_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.game_tag
    ADD CONSTRAINT game_tag_appid_fkey FOREIGN KEY (appid) REFERENCES public.game(appid) ON DELETE CASCADE;


--
-- Name: game_tag game_tag_source_snapshot_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.game_tag
    ADD CONSTRAINT game_tag_source_snapshot_id_fkey FOREIGN KEY (source_snapshot_id) REFERENCES public.source_snapshot(source_snapshot_id);


--
-- Name: game_tag game_tag_tag_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.game_tag
    ADD CONSTRAINT game_tag_tag_id_fkey FOREIGN KEY (tag_id) REFERENCES public.tag(tag_id) ON DELETE CASCADE;


--
-- Name: import_attempt import_attempt_source_snapshot_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.import_attempt
    ADD CONSTRAINT import_attempt_source_snapshot_id_fkey FOREIGN KEY (source_snapshot_id) REFERENCES public.source_snapshot(source_snapshot_id);


--
-- Name: import_staging import_staging_import_attempt_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.import_staging
    ADD CONSTRAINT import_staging_import_attempt_id_fkey FOREIGN KEY (import_attempt_id) REFERENCES public.import_attempt(import_attempt_id);


--
-- Name: monthly_player_stats monthly_player_stats_appid_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.monthly_player_stats
    ADD CONSTRAINT monthly_player_stats_appid_fkey FOREIGN KEY (appid) REFERENCES public.game(appid);


--
-- Name: monthly_player_stats monthly_player_stats_source_snapshot_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.monthly_player_stats
    ADD CONSTRAINT monthly_player_stats_source_snapshot_id_fkey FOREIGN KEY (source_snapshot_id) REFERENCES public.source_snapshot(source_snapshot_id);


--
-- Name: review review_appid_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.review
    ADD CONSTRAINT review_appid_fkey FOREIGN KEY (appid) REFERENCES public.game(appid);


--
-- Name: review review_source_snapshot_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.review
    ADD CONSTRAINT review_source_snapshot_id_fkey FOREIGN KEY (source_snapshot_id) REFERENCES public.source_snapshot(source_snapshot_id);


--
-- PostgreSQL database dump complete
--

\unrestrict looternTrustedMigrationSnapshot
