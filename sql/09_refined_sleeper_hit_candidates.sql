-- Prerequisites:
--   .read sql/06_identify_seasonal_tracks.sql
--   .read sql/08_mainstream_success_dates.sql
--
-- Create a reusable candidate view using sustained Billboard success rather
-- than first Billboard appearance as the endpoint.

CREATE OR REPLACE VIEW sleeper_hit_candidates AS
WITH spotify_identities AS (
    SELECT DISTINCT
        master_track_id,
        spotify_uri
    FROM master_track_source_bridge
),

pre_billboard_activity AS (
    SELECT
        tracks.master_track_id,
        COUNT(
            DISTINCT CASE
                WHEN spotify.chart_date < tracks.billboard_first_week
                THEN spotify.chart_date
            END
        ) AS spotify_weeks_before_billboard,
        MIN(
            CASE
                WHEN spotify.chart_date < tracks.billboard_first_week
                THEN spotify.chart_position
            END
        ) AS best_spotify_rank_before_billboard,
        SUM(
            CASE
                WHEN spotify.chart_date < tracks.billboard_first_week
                THEN spotify.streams
                ELSE 0
            END
        ) AS streams_before_billboard
    FROM master_tracks AS tracks
    JOIN spotify_identities AS identities
      ON tracks.master_track_id = identities.master_track_id
    JOIN spotify_weekly AS spotify
      ON identities.spotify_uri = spotify.spotify_uri
    GROUP BY tracks.master_track_id
),

candidate_features AS (
    SELECT
        tracks.master_track_id,
        tracks.track_title,
        tracks.artist_credit,
        tracks.spotify_first_week,
        tracks.billboard_first_week,
        success.mainstream_success_date,
        DATE_DIFF(
            'day',
            tracks.spotify_first_week,
            tracks.billboard_first_week
        ) AS days_to_billboard_debut,
        DATE_DIFF(
            'day',
            tracks.spotify_first_week,
            success.mainstream_success_date
        ) AS days_to_mainstream_success,
        activity.spotify_weeks_before_billboard,
        activity.best_spotify_rank_before_billboard,
        activity.streams_before_billboard,
        tracks.spotify_peak_rank,
        tracks.billboard_peak_rank,
        tracks.billboard_top_40_weeks,
        seasonality.is_recurring_seasonal
    FROM master_tracks AS tracks
    JOIN mainstream_success_dates AS success
      ON tracks.master_track_id = success.master_track_id
    JOIN track_seasonality AS seasonality
      ON tracks.master_track_id = seasonality.master_track_id
    JOIN pre_billboard_activity AS activity
      ON tracks.master_track_id = activity.master_track_id
)

SELECT
    *,
    CASE
        WHEN days_to_billboard_debut >= 90
            THEN 'high_confidence_90_plus_days_to_debut'
        ELSE 'broad_60_to_89_days'
    END AS candidate_tier
FROM candidate_features
WHERE is_recurring_seasonal = FALSE
  AND spotify_weeks_before_billboard >= 4
  AND days_to_billboard_debut >= 60;

-- Review candidates and compare the sensitivity tiers.
SELECT *
FROM sleeper_hit_candidates
ORDER BY
    days_to_billboard_debut DESC,
    days_to_mainstream_success DESC;

SELECT
    candidate_tier,
    COUNT(*) AS candidate_count
FROM sleeper_hit_candidates
GROUP BY candidate_tier
ORDER BY candidate_tier;
