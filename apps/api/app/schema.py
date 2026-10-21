"""Relations exposed to the schema tool and granted to the application reader."""

APPLICATION_TABLES = (
    "category",
    "developer",
    "game",
    "game_category",
    "game_developer",
    "game_genre",
    "game_publisher",
    "game_snapshot_metrics",
    "game_tag",
    "genre",
    "monthly_player_stats",
    "publisher",
    "review",
    "source_snapshot",
    "tag",
)

TABLE_MEANINGS = {
    "game": "One Steam AppID. NULL release/platform/price/age fields are unknown. Price currency and free-to-play status are unresolved.",
    "source_snapshot": "One source artifact, not a per-game observation date. observed_at is known only when supplied.",
    "review": "One game. total_review_count is positive plus negative counts. num_reviews_total and pct_pos_total are independent source exports. Zero denominator means unknown positive share.",
    "game_snapshot_metrics": "One game per artifact. Playtimes are minutes only when verified; independent quality reasons explain NULLs. Owners are bounds, never exact counts.",
    "monthly_player_stats": "One game per first-of-month reporting date. Concurrent players differ from snapshot playtime. Missing months/values are unknown. Trends require adjacent months; zero baseline has no percentage change.",
    "category": "Exact trimmed category name key.",
}
for _table in ("developer", "publisher", "genre", "tag"):
    TABLE_MEANINGS[_table] = (
        "Numeric lookup ID and exact trimmed name. No fuzzy name equivalence."
    )
for _table in (
    "game_category",
    "game_developer",
    "game_publisher",
    "game_genre",
    "game_tag",
):
    TABLE_MEANINGS[_table] = (
        "Game/lookup association. Composite key prevents duplicate pairs."
    )

# Maintained against revisions 0001 through 0004; introspection must match.
EXPECTED_COLUMNS = {
    "category": {"name": ("text", False)},
    "developer": {"name": ("text", False), "developer_id": ("integer", False)},
    "game": {
        "appid": ("bigint", False),
        "title": ("text", False),
        "release_date": ("date", True),
        "windows": ("boolean", True),
        "mac": ("boolean", True),
        "linux": ("boolean", True),
        "price": ("numeric(12,2)", True),
        "required_age": ("smallint", True),
        "short_description": ("text", True),
    },
    "game_category": {"appid": ("bigint", False), "category_name": ("text", False)},
    "game_developer": {"appid": ("bigint", False), "developer_id": ("integer", False)},
    "game_genre": {"appid": ("bigint", False), "genre_id": ("integer", False)},
    "game_publisher": {"appid": ("bigint", False), "publisher_id": ("integer", False)},
    "game_snapshot_metrics": {
        "appid": ("bigint", False),
        "source_snapshot_id": ("bigint", False),
        "average_playtime_minutes": ("numeric", True),
        "median_playtime_minutes": ("numeric", True),
        "owners_lower": ("bigint", True),
        "owners_upper": ("bigint", True),
        "average_playtime_quality": ("text", True),
        "median_playtime_quality": ("text", True),
    },
    "game_tag": {"appid": ("bigint", False), "tag_id": ("integer", False)},
    "genre": {"name": ("text", False), "genre_id": ("integer", False)},
    "monthly_player_stats": {
        "appid": ("bigint", False),
        "month": ("date", False),
        "avg_concurrent_players": ("numeric", True),
        "peak_concurrent_players": ("bigint", True),
        "source_snapshot_id": ("bigint", False),
    },
    "publisher": {"name": ("text", False), "publisher_id": ("integer", False)},
    "review": {
        "appid": ("bigint", False),
        "positive_review_count": ("bigint", False),
        "negative_review_count": ("bigint", False),
        "total_review_count": ("bigint", True),
        "num_reviews_total": ("bigint", True),
        "pct_pos_total": ("numeric", True),
    },
    "source_snapshot": {
        "source_snapshot_id": ("bigint", False),
        "source_name": ("text", False),
        "source_url": ("text", False),
        "dataset_version": ("text", True),
        "file_sha256": ("text", False),
        "downloaded_at": ("timestamp with time zone", True),
        "imported_at": ("timestamp with time zone", False),
        "observed_at": ("timestamp with time zone", True),
    },
    "tag": {"name": ("text", False), "tag_id": ("integer", False)},
}
EXPECTED_CONSTRAINTS = {
    "category": {"category_name_check": "check", "category_pkey": "primary_key"},
    "developer": {
        "developer_name_check": "check",
        "developer_name_key": "unique",
        "developer_pkey": "primary_key",
    },
    "game": {
        "game_appid_check": "check",
        "game_price_check": "check",
        "game_required_age_check": "check",
        "game_title_check": "check",
        "game_pkey": "primary_key",
    },
    "game_snapshot_metrics": {
        "game_snapshot_metrics_average_playtime_minutes_check": "check",
        "game_snapshot_metrics_average_playtime_quality_check": "check",
        "game_snapshot_metrics_check": "check",
        "game_snapshot_metrics_check1": "check",
        "game_snapshot_metrics_check2": "check",
        "game_snapshot_metrics_median_playtime_minutes_check": "check",
        "game_snapshot_metrics_median_playtime_quality_check": "check",
        "game_snapshot_metrics_pkey": "primary_key",
        "game_snapshot_metrics_appid_fkey": "foreign_key",
        "game_snapshot_metrics_source_snapshot_id_fkey": "foreign_key",
    },
    "genre": {
        "genre_name_check": "check",
        "genre_name_key": "unique",
        "genre_pkey": "primary_key",
    },
    "monthly_player_stats": {
        "monthly_player_stats_avg_concurrent_players_check": "check",
        "monthly_player_stats_check": "check",
        "monthly_player_stats_month_check": "check",
        "monthly_player_stats_peak_concurrent_players_check": "check",
        "monthly_player_stats_pkey": "primary_key",
        "monthly_player_stats_appid_fkey": "foreign_key",
        "monthly_player_stats_source_snapshot_id_fkey": "foreign_key",
    },
    "publisher": {
        "publisher_name_check": "check",
        "publisher_name_key": "unique",
        "publisher_pkey": "primary_key",
    },
    "review": {
        "review_negative_review_count_check": "check",
        "review_num_reviews_total_check": "check",
        "review_pct_pos_total_check": "check",
        "review_positive_review_count_check": "check",
        "review_pkey": "primary_key",
        "review_appid_fkey": "foreign_key",
    },
    "source_snapshot": {
        "source_snapshot_file_sha256_check": "check",
        "source_snapshot_source_name_check": "check",
        "source_snapshot_source_url_check": "check",
        "source_snapshot_pkey": "primary_key",
        "source_snapshot_source_name_file_sha256_key": "unique",
    },
    "tag": {
        "tag_name_check": "check",
        "tag_name_key": "unique",
        "tag_pkey": "primary_key",
    },
    "game_category": {
        "game_category_pkey": "primary_key",
        "game_category_appid_fkey": "foreign_key",
        "game_category_category_name_fkey": "foreign_key",
    },
    "game_developer": {
        "game_developer_pkey": "primary_key",
        "game_developer_appid_fkey": "foreign_key",
        "game_developer_developer_id_fkey": "foreign_key",
    },
    "game_genre": {
        "game_genre_pkey": "primary_key",
        "game_genre_appid_fkey": "foreign_key",
        "game_genre_genre_id_fkey": "foreign_key",
    },
    "game_publisher": {
        "game_publisher_pkey": "primary_key",
        "game_publisher_appid_fkey": "foreign_key",
        "game_publisher_publisher_id_fkey": "foreign_key",
    },
    "game_tag": {
        "game_tag_pkey": "primary_key",
        "game_tag_appid_fkey": "foreign_key",
        "game_tag_tag_id_fkey": "foreign_key",
    },
}
