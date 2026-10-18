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
-- Name: category; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.category (
    name text NOT NULL,
    CONSTRAINT category_name_check CHECK (((name = TRIM(BOTH FROM name)) AND (length(name) > 0)))
);


--
-- Name: developer; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.developer (
    name text NOT NULL,
    CONSTRAINT developer_name_check CHECK (((name = TRIM(BOTH FROM name)) AND (length(name) > 0)))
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
    required_age smallint,
    short_description text,
    CONSTRAINT game_appid_check CHECK ((appid > 0)),
    CONSTRAINT game_price_check CHECK ((price >= (0)::numeric)),
    CONSTRAINT game_required_age_check CHECK ((required_age >= 0)),
    CONSTRAINT game_title_check CHECK ((length(TRIM(BOTH FROM title)) > 0))
);


--
-- Name: game_category; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.game_category (
    appid bigint NOT NULL,
    category_name text NOT NULL
);


--
-- Name: game_developer; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.game_developer (
    appid bigint NOT NULL,
    developer_name text NOT NULL
);


--
-- Name: game_genre; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.game_genre (
    appid bigint NOT NULL,
    genre_name text NOT NULL
);


--
-- Name: game_publisher; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.game_publisher (
    appid bigint NOT NULL,
    publisher_name text NOT NULL
);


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
-- Name: game_tag; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.game_tag (
    appid bigint NOT NULL,
    tag_name text NOT NULL
);


--
-- Name: genre; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.genre (
    name text NOT NULL,
    CONSTRAINT genre_name_check CHECK (((name = TRIM(BOTH FROM name)) AND (length(name) > 0)))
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
    CONSTRAINT publisher_name_check CHECK (((name = TRIM(BOTH FROM name)) AND (length(name) > 0)))
);


--
-- Name: review; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.review (
    appid bigint NOT NULL,
    positive_review_count bigint NOT NULL,
    negative_review_count bigint NOT NULL,
    total_review_count bigint GENERATED ALWAYS AS ((positive_review_count + negative_review_count)) STORED,
    CONSTRAINT review_negative_review_count_check CHECK ((negative_review_count >= 0)),
    CONSTRAINT review_positive_review_count_check CHECK ((positive_review_count >= 0))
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
    CONSTRAINT tag_name_check CHECK (((name = TRIM(BOTH FROM name)) AND (length(name) > 0)))
);


--
-- Name: category category_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.category
    ADD CONSTRAINT category_pkey PRIMARY KEY (name);


--
-- Name: developer developer_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.developer
    ADD CONSTRAINT developer_pkey PRIMARY KEY (name);


--
-- Name: game_category game_category_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.game_category
    ADD CONSTRAINT game_category_pkey PRIMARY KEY (appid, category_name);


--
-- Name: game_developer game_developer_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.game_developer
    ADD CONSTRAINT game_developer_pkey PRIMARY KEY (appid, developer_name);


--
-- Name: game_genre game_genre_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.game_genre
    ADD CONSTRAINT game_genre_pkey PRIMARY KEY (appid, genre_name);


--
-- Name: game game_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.game
    ADD CONSTRAINT game_pkey PRIMARY KEY (appid);


--
-- Name: game_publisher game_publisher_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.game_publisher
    ADD CONSTRAINT game_publisher_pkey PRIMARY KEY (appid, publisher_name);


--
-- Name: game_snapshot_metrics game_snapshot_metrics_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.game_snapshot_metrics
    ADD CONSTRAINT game_snapshot_metrics_pkey PRIMARY KEY (appid, source_snapshot_id);


--
-- Name: game_tag game_tag_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.game_tag
    ADD CONSTRAINT game_tag_pkey PRIMARY KEY (appid, tag_name);


--
-- Name: genre genre_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.genre
    ADD CONSTRAINT genre_pkey PRIMARY KEY (name);


--
-- Name: monthly_player_stats monthly_player_stats_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.monthly_player_stats
    ADD CONSTRAINT monthly_player_stats_pkey PRIMARY KEY (appid, month);


--
-- Name: publisher publisher_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.publisher
    ADD CONSTRAINT publisher_pkey PRIMARY KEY (name);


--
-- Name: review review_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.review
    ADD CONSTRAINT review_pkey PRIMARY KEY (appid);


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
-- Name: tag tag_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.tag
    ADD CONSTRAINT tag_pkey PRIMARY KEY (name);


--
-- Name: game_category game_category_appid_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.game_category
    ADD CONSTRAINT game_category_appid_fkey FOREIGN KEY (appid) REFERENCES public.game(appid);


--
-- Name: game_category game_category_category_name_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.game_category
    ADD CONSTRAINT game_category_category_name_fkey FOREIGN KEY (category_name) REFERENCES public.category(name);


--
-- Name: game_developer game_developer_appid_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.game_developer
    ADD CONSTRAINT game_developer_appid_fkey FOREIGN KEY (appid) REFERENCES public.game(appid);


--
-- Name: game_developer game_developer_developer_name_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.game_developer
    ADD CONSTRAINT game_developer_developer_name_fkey FOREIGN KEY (developer_name) REFERENCES public.developer(name);


--
-- Name: game_genre game_genre_appid_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.game_genre
    ADD CONSTRAINT game_genre_appid_fkey FOREIGN KEY (appid) REFERENCES public.game(appid);


--
-- Name: game_genre game_genre_genre_name_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.game_genre
    ADD CONSTRAINT game_genre_genre_name_fkey FOREIGN KEY (genre_name) REFERENCES public.genre(name);


--
-- Name: game_publisher game_publisher_appid_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.game_publisher
    ADD CONSTRAINT game_publisher_appid_fkey FOREIGN KEY (appid) REFERENCES public.game(appid);


--
-- Name: game_publisher game_publisher_publisher_name_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.game_publisher
    ADD CONSTRAINT game_publisher_publisher_name_fkey FOREIGN KEY (publisher_name) REFERENCES public.publisher(name);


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
    ADD CONSTRAINT game_tag_appid_fkey FOREIGN KEY (appid) REFERENCES public.game(appid);


--
-- Name: game_tag game_tag_tag_name_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.game_tag
    ADD CONSTRAINT game_tag_tag_name_fkey FOREIGN KEY (tag_name) REFERENCES public.tag(name);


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
-- PostgreSQL database dump complete
--

\unrestrict looternTrustedMigrationSnapshot
