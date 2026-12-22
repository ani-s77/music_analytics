-- Prerequisites:
--   .read sql/01_create_tables.sql
--   .read sql/06_identify_seasonal_tracks.sql
--   .read sql/08_mainstream_success_dates.sql
--
-- Build one row per Spotify URI for the primary research question:
-- Can the first eight calendar weeks of US Spotify chart behavior predict
-- sustained Billboard Top 40 success during the following 52 weeks?
--
-- Windows are half-open to prevent overlap and off-by-one errors:
--   feature window: [spotify_first_week, spotify_first_week + 56 days)
--   outcome window: [prediction_date, prediction_date + 364 days)

CREATE OR REPLACE VIEW spotify_modeling_cohort AS
WITH dataset_bounds AS (
    SELECT
        MIN(chart_date) AS spotify_data_start,
        MAX(chart_date) AS spotify_data_end,
        (SELECT MAX(chart_date) FROM billboard_weekly) AS billboard_data_end
    FROM spotify_weekly
),

spotify_first_appearance AS (
    SELECT
        spotify_uri,
        MIN(chart_date) AS spotify_first_week
    FROM spotify_weekly
    GROUP BY spotify_uri
),

feature_window_rows AS (
    SELECT
        spotify.spotify_uri,
        spotify.song,
        spotify.performer,
        spotify.song_id,
        spotify.chart_date,
        spotify.chart_position,
        spotify.streams,
        first_seen.spotify_first_week,
        DATE_DIFF('day', first_seen.spotify_first_week, spotify.chart_date)
            AS days_since_first_spotify_week
    FROM spotify_weekly AS spotify
    JOIN spotify_first_appearance AS first_seen
      ON spotify.spotify_uri = first_seen.spotify_uri
    WHERE spotify.chart_date >= first_seen.spotify_first_week
      AND spotify.chart_date < first_seen.spotify_first_week + INTERVAL 56 DAY
),

spotify_features AS (
    SELECT
        spotify_uri,
        ARG_MIN(song, chart_date) AS track_title,
        ARG_MIN(performer, chart_date) AS artist_name,
        ARG_MIN(song_id, chart_date) AS spotify_song_id,
        MIN(spotify_first_week) AS spotify_first_week,
        MIN(spotify_first_week) + INTERVAL 56 DAY AS prediction_date,
        MIN(spotify_first_week) + INTERVAL 420 DAY AS outcome_window_end,

        COUNT(DISTINCT chart_date) AS weeks_charted_first_8,
        8 - COUNT(DISTINCT chart_date) AS weeks_missing_first_8,
        MAX(chart_date) AS last_chart_week_in_first_8,
        DATE_DIFF('day', MIN(spotify_first_week), MAX(chart_date)) AS active_span_days_first_8,

        ARG_MIN(chart_position, chart_date) AS initial_rank,
        ARG_MAX(chart_position, chart_date) AS final_observed_rank,
        MIN(chart_position) AS best_rank_first_8,
        MAX(chart_position) AS worst_rank_first_8,
        ROUND(AVG(chart_position), 2) AS average_rank_first_8,
        ROUND(MEDIAN(chart_position), 2) AS median_rank_first_8,
        ROUND(STDDEV_SAMP(chart_position), 2) AS rank_stddev_first_8,
        ARG_MIN(chart_position, chart_date) - ARG_MAX(chart_position, chart_date)
            AS rank_improvement_first_to_last,
        ROUND(REGR_SLOPE(chart_position, days_since_first_spotify_week), 4)
            AS rank_slope_per_day,

        ARG_MIN(streams, chart_date) AS initial_week_streams,
        ARG_MAX(streams, chart_date) AS final_observed_week_streams,
        SUM(streams) AS total_streams_first_8,
        ROUND(AVG(streams), 2) AS average_streams_first_8,
        MAX(streams) AS max_weekly_streams_first_8,
        ARG_MAX(streams, chart_date) - ARG_MIN(streams, chart_date)
            AS stream_change_first_to_last,
        ROUND(
            100.0 * (
                ARG_MAX(streams, chart_date) - ARG_MIN(streams, chart_date)
            ) / NULLIF(ARG_MIN(streams, chart_date), 0),
            2
        ) AS stream_growth_pct_first_to_last,
        ROUND(REGR_SLOPE(streams, days_since_first_spotify_week), 2)
            AS stream_slope_per_day
    FROM feature_window_rows
    GROUP BY spotify_uri
),

uri_bridge AS (
    SELECT DISTINCT
        spotify_uri,
        master_track_id,
        identity_method
    FROM master_track_source_bridge
),

uri_billboard_outcomes AS (
    SELECT
        bridge.spotify_uri,
        STRING_AGG(
            DISTINCT bridge.master_track_id,
            '|' ORDER BY bridge.master_track_id
        ) AS master_track_ids,
        COUNT(DISTINCT bridge.master_track_id) AS matched_master_track_count,
        MIN(tracks.billboard_first_week) AS billboard_first_week,
        MIN(tracks.billboard_peak_rank) AS billboard_peak_rank,
        MAX(tracks.billboard_top_40_weeks) AS billboard_top_40_weeks,
        BOOL_OR(tracks.mainstream_success_4_in_12) AS ever_mainstream_success,
        MIN(success.mainstream_success_date) AS mainstream_success_date,
        BOOL_OR(COALESCE(seasonality.is_recurring_seasonal, FALSE))
            AS is_recurring_seasonal,
        STRING_AGG(
            DISTINCT bridge.identity_method,
            '|' ORDER BY bridge.identity_method
        ) AS identity_methods
    FROM uri_bridge AS bridge
    JOIN master_tracks AS tracks
      ON bridge.master_track_id = tracks.master_track_id
    LEFT JOIN mainstream_success_dates AS success
      ON bridge.master_track_id = success.master_track_id
    LEFT JOIN track_seasonality AS seasonality
      ON bridge.master_track_id = seasonality.master_track_id
    GROUP BY bridge.spotify_uri
),

cohort AS (
    SELECT
        features.*,
        outcomes.master_track_ids,
        COALESCE(outcomes.matched_master_track_count, 0)
            AS matched_master_track_count,
        outcomes.billboard_first_week,
        outcomes.billboard_peak_rank,
        outcomes.billboard_top_40_weeks,
        COALESCE(outcomes.ever_mainstream_success, FALSE)
            AS ever_mainstream_success,
        outcomes.mainstream_success_date,
        COALESCE(outcomes.is_recurring_seasonal, FALSE)
            AS is_recurring_seasonal,
        outcomes.identity_methods,
        bounds.spotify_data_start,
        bounds.spotify_data_end,
        bounds.billboard_data_end,

        features.spotify_first_week = bounds.spotify_data_start
            AS is_left_censored_at_spotify_start,
        features.prediction_date <= bounds.spotify_data_end
            AS has_complete_8_week_feature_window,
        features.outcome_window_end <= bounds.billboard_data_end
            AS has_complete_52_week_outcome_window,
        outcomes.billboard_first_week < features.prediction_date
            AS billboard_entry_before_prediction,
        outcomes.mainstream_success_date < features.prediction_date
            AS mainstream_success_before_prediction,
        outcomes.billboard_first_week < features.spotify_first_week
            AS billboard_history_before_spotify_observation,

        COALESCE(
            outcomes.mainstream_success_date >= features.prediction_date
            AND outcomes.mainstream_success_date < features.outcome_window_end,
            FALSE
        ) AS mainstream_success_within_52_weeks,

        COALESCE(
            outcomes.billboard_first_week >= features.prediction_date
            AND outcomes.billboard_first_week < features.outcome_window_end,
            FALSE
        ) AS billboard_debut_within_52_weeks
    FROM spotify_features AS features
    CROSS JOIN dataset_bounds AS bounds
    LEFT JOIN uri_billboard_outcomes AS outcomes
      ON features.spotify_uri = outcomes.spotify_uri
)

SELECT
    *,
    COALESCE(master_track_ids, spotify_uri) AS model_group_id,
    matched_master_track_count > 0 AS has_billboard_identity_match,
    CASE
        WHEN matched_master_track_count = 0 THEN 'not_assessed_no_billboard_match'
        WHEN is_recurring_seasonal THEN 'recurring_seasonal'
        ELSE 'not_recurring_seasonal'
    END AS seasonality_status,
    CASE
        WHEN mainstream_success_within_52_weeks
            THEN 'sustained_top40_success_within_52_weeks'
        WHEN billboard_debut_within_52_weeks
            THEN 'billboard_debut_without_sustained_success'
        WHEN COALESCE(billboard_entry_before_prediction, FALSE)
            THEN 'billboard_entry_before_prediction_without_future_success'
        ELSE 'no_billboard_debut_within_52_weeks'
    END AS outcome_group,

    has_complete_8_week_feature_window
    AND has_complete_52_week_outcome_window
    AND NOT is_left_censored_at_spotify_start
    AND NOT COALESCE(mainstream_success_before_prediction, FALSE)
        AS baseline_cohort_eligible,

    has_complete_8_week_feature_window
    AND has_complete_52_week_outcome_window
    AND NOT is_left_censored_at_spotify_start
    AND NOT COALESCE(mainstream_success_before_prediction, FALSE)
    AND NOT COALESCE(billboard_history_before_spotify_observation, FALSE)
        AS primary_cohort_eligible,

    has_complete_8_week_feature_window
    AND has_complete_52_week_outcome_window
    AND NOT is_left_censored_at_spotify_start
    AND NOT COALESCE(billboard_entry_before_prediction, FALSE)
    AND NOT COALESCE(mainstream_success_before_prediction, FALSE)
        AS pre_billboard_cohort_eligible
FROM cohort;

-- Select one prediction row per recording group. Ranking happens before the
-- eligibility filter so an older ineligible URI cannot be replaced by a later
-- rerelease of the same matched recording.
CREATE OR REPLACE VIEW spotify_primary_modeling_sample AS
WITH ranked_recordings AS (
    SELECT
        *,
        ROW_NUMBER() OVER (
            PARTITION BY model_group_id
            ORDER BY spotify_first_week, spotify_uri
        ) AS recording_uri_sequence
    FROM spotify_modeling_cohort
)
SELECT *
FROM ranked_recordings
WHERE recording_uri_sequence = 1
  AND primary_cohort_eligible;

-- Materialize the view for Tableau, notebooks and reproducible review.
COPY (
    SELECT *
    FROM spotify_modeling_cohort
    ORDER BY spotify_first_week, spotify_uri
) TO 'data/processed/spotify_modeling_cohort.csv' (
    HEADER,
    DELIMITER ','
);

COPY (
    SELECT *
    FROM spotify_primary_modeling_sample
    ORDER BY spotify_first_week, spotify_uri
) TO 'data/processed/spotify_primary_modeling_sample.csv' (
    HEADER,
    DELIMITER ','
);

-- Compact run summary.
SELECT
    COUNT(*) AS spotify_uris,
    COUNT(*) FILTER (WHERE matched_master_track_count > 0) AS matched_uris,
    COUNT(*) FILTER (WHERE matched_master_track_count = 0) AS spotify_only_uris,
    COUNT(*) FILTER (WHERE baseline_cohort_eligible) AS baseline_eligible_uris,
    COUNT(*) FILTER (
        WHERE baseline_cohort_eligible
          AND mainstream_success_within_52_weeks
    ) AS baseline_successes,
    COUNT(*) FILTER (
        WHERE baseline_cohort_eligible
          AND NOT mainstream_success_within_52_weeks
    ) AS baseline_controls,
    COUNT(*) FILTER (WHERE primary_cohort_eligible) AS primary_eligible_uris,
    COUNT(*) FILTER (
        WHERE primary_cohort_eligible
          AND mainstream_success_within_52_weeks
    ) AS primary_successes,
    COUNT(*) FILTER (
        WHERE primary_cohort_eligible
          AND NOT mainstream_success_within_52_weeks
    ) AS primary_controls,
    COUNT(*) FILTER (WHERE pre_billboard_cohort_eligible) AS pre_billboard_eligible_uris,
    COUNT(*) FILTER (
        WHERE pre_billboard_cohort_eligible
          AND mainstream_success_within_52_weeks
    ) AS pre_billboard_successes,
    COUNT(*) FILTER (
        WHERE pre_billboard_cohort_eligible
          AND NOT mainstream_success_within_52_weeks
    ) AS pre_billboard_controls
FROM spotify_modeling_cohort;

SELECT
    COUNT(*) AS primary_modeling_tracks,
    COUNT(*) FILTER (WHERE mainstream_success_within_52_weeks)
        AS primary_modeling_successes,
    COUNT(*) FILTER (WHERE NOT mainstream_success_within_52_weeks)
        AS primary_modeling_controls
FROM spotify_primary_modeling_sample;
