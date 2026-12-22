-- Prerequisite:
--   .read sql/11_build_spotify_modeling_cohort.sql
--
-- Every query should return zero failing rows unless it is explicitly labeled
-- as a distribution summary.

-- Identity and row-grain checks.
SELECT
    COUNT(*) AS cohort_rows,
    COUNT(DISTINCT spotify_uri) AS distinct_spotify_uris,
    COUNT(*) - COUNT(DISTINCT spotify_uri) AS duplicate_uri_rows
FROM spotify_modeling_cohort;

-- Feature-window invariants.
SELECT COUNT(*) AS invalid_feature_window_rows
FROM spotify_modeling_cohort
WHERE weeks_charted_first_8 NOT BETWEEN 1 AND 8
   OR weeks_missing_first_8 <> 8 - weeks_charted_first_8
   OR last_chart_week_in_first_8 >= prediction_date
   OR spotify_first_week + INTERVAL 56 DAY <> prediction_date;

-- Outcome-window and label invariants.
SELECT COUNT(*) AS invalid_outcome_rows
FROM spotify_modeling_cohort
WHERE outcome_window_end <> prediction_date + INTERVAL 364 DAY
   OR (
       mainstream_success_within_52_weeks
       AND NOT (
           mainstream_success_date >= prediction_date
           AND mainstream_success_date < outcome_window_end
       )
   )
   OR (
       mainstream_success_within_52_weeks
       AND outcome_group <> 'sustained_top40_success_within_52_weeks'
   );

-- Eligibility prevents known Billboard activity from leaking into the primary
-- pre-Billboard cohort.
SELECT COUNT(*) AS pre_billboard_leakage_rows
FROM spotify_modeling_cohort
WHERE pre_billboard_cohort_eligible
  AND (
      COALESCE(billboard_entry_before_prediction, FALSE)
      OR COALESCE(mainstream_success_before_prediction, FALSE)
  );

-- The recommended primary cohort excludes catalog tracks whose Billboard
-- history predates their first observed Spotify week.
SELECT COUNT(*) AS primary_catalog_leakage_rows
FROM spotify_modeling_cohort
WHERE primary_cohort_eligible
  AND COALESCE(billboard_history_before_spotify_observation, FALSE);

-- The analysis-ready sample has exactly one row per recording group.
SELECT
    COUNT(*) AS modeling_rows,
    COUNT(DISTINCT model_group_id) AS distinct_model_groups,
    COUNT(*) - COUNT(DISTINCT model_group_id) AS duplicate_model_groups
FROM spotify_primary_modeling_sample;

-- Primary outcome distribution used to assess class imbalance.
SELECT
    outcome_group,
    COUNT(*) AS tracks,
    ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (), 2) AS pct
FROM spotify_primary_modeling_sample
GROUP BY outcome_group
ORDER BY tracks DESC;

-- Stricter sensitivity cohort with no Billboard entry before prediction.
SELECT
    mainstream_success_within_52_weeks,
    COUNT(*) AS tracks
FROM spotify_modeling_cohort
WHERE pre_billboard_cohort_eligible
GROUP BY mainstream_success_within_52_weeks
ORDER BY mainstream_success_within_52_weeks DESC;

-- Persistence distribution confirms that missing chart weeks are retained as
-- signal instead of being replaced by later observations.
SELECT
    weeks_charted_first_8,
    COUNT(*) AS tracks
FROM spotify_primary_modeling_sample
GROUP BY weeks_charted_first_8
ORDER BY weeks_charted_first_8;

-- Tracks with multiple master matches require identity review before modeling.
SELECT
    spotify_uri,
    track_title,
    artist_name,
    master_track_ids,
    matched_master_track_count,
    identity_methods
FROM spotify_modeling_cohort
WHERE matched_master_track_count > 1
ORDER BY matched_master_track_count DESC, track_title;
