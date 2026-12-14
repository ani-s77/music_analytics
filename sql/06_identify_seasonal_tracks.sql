-- Create a reusable track-level seasonality view without labeling every song
-- that happened to chart briefly during winter as seasonal.

CREATE OR REPLACE VIEW track_seasonality AS

WITH billboard_identities AS (
    -- A master track can have multiple Spotify URIs pointing to the same
    -- Billboard identity, so deduplicate before joining to weekly observations.
    SELECT DISTINCT
        master_track_id,
        billboard_title,
        billboard_artist
    FROM master_track_source_bridge
),

weekly_activity AS (
    SELECT DISTINCT
        identities.master_track_id,
        billboard.chart_date,
        EXTRACT(MONTH FROM billboard.chart_date) AS chart_month,
        CASE
            -- Treat January as part of the holiday season that began during the
            -- preceding calendar year.
            WHEN EXTRACT(MONTH FROM billboard.chart_date) = 1
                THEN EXTRACT(YEAR FROM billboard.chart_date) - 1
            ELSE EXTRACT(YEAR FROM billboard.chart_date)
        END AS holiday_season_year
    FROM billboard_identities AS identities
    JOIN billboard_weekly AS billboard
      ON identities.billboard_title = billboard.song_title
     AND identities.billboard_artist = billboard.artist_credit
),

seasonal_counts AS (
    SELECT
        master_track_id,
        COUNT(DISTINCT chart_date) AS total_billboard_weeks,
        COUNT(
            DISTINCT CASE
                WHEN chart_month IN (11, 12, 1) THEN chart_date
            END
        ) AS winter_chart_weeks,
        COUNT(
            DISTINCT CASE
                WHEN chart_month IN (11, 12, 1) THEN holiday_season_year
            END
        ) AS holiday_seasons
    FROM weekly_activity
    GROUP BY master_track_id
),

seasonality_features AS (
    SELECT
        master_track_id,
        total_billboard_weeks,
        winter_chart_weeks,
        holiday_seasons,
        ROUND(
            1.0 * winter_chart_weeks / NULLIF(total_billboard_weeks, 0),
            3
        ) AS winter_week_share
    FROM seasonal_counts
)

SELECT
    tracks.master_track_id,
    tracks.track_title,
    tracks.artist_credit,
    features.total_billboard_weeks,
    features.winter_chart_weeks,
    features.holiday_seasons,
    features.winter_week_share,
    CASE
        WHEN features.winter_week_share >= 0.75
         AND features.holiday_seasons >= 2
        THEN TRUE
        ELSE FALSE
    END AS is_recurring_seasonal
FROM seasonality_features AS features
JOIN master_tracks AS tracks
  ON features.master_track_id = tracks.master_track_id
;
