-- Persist the first date on which each recording completed four Billboard Top
-- 40 appearances inside a rolling 12-week period.

CREATE OR REPLACE VIEW mainstream_success_dates AS
WITH billboard_identities AS (
    SELECT DISTINCT
        master_track_id,
        billboard_title,
        billboard_artist
    FROM master_track_source_bridge
),

weekly_billboard AS (
    -- Collapse accepted credit variants to one observation per recording/week.
    SELECT
        identities.master_track_id,
        billboard.chart_date,
        MIN(billboard.chart_position) AS chart_position
    FROM billboard_identities AS identities
    JOIN billboard_weekly AS billboard
      ON identities.billboard_title = billboard.song_title
     AND identities.billboard_artist = billboard.artist_credit
    GROUP BY
        identities.master_track_id,
        billboard.chart_date
),

rolling_top_40 AS (
    SELECT
        master_track_id,
        chart_date,
        COUNT(*) OVER (
            PARTITION BY master_track_id
            ORDER BY chart_date
            RANGE BETWEEN INTERVAL 77 DAYS PRECEDING
                      AND CURRENT ROW
        ) AS top_40_weeks_in_12
    FROM weekly_billboard
    WHERE chart_position <= 40
)

SELECT
    master_track_id,
    MIN(chart_date) AS mainstream_success_date
FROM rolling_top_40
WHERE top_40_weeks_in_12 >= 4
GROUP BY master_track_id;

-- Validation summary: the current data should return 505 successes and no
-- disagreement with the flag stored in master_tracks.
SELECT
    COUNT(success.master_track_id) AS success_dates,
    COUNT(*) FILTER (
        WHERE tracks.mainstream_success_4_in_12 = TRUE
    ) AS flagged_successes,
    COUNT(*) FILTER (
        WHERE tracks.mainstream_success_4_in_12 = TRUE
          AND success.master_track_id IS NULL
    ) AS flagged_without_date,
    COUNT(*) FILTER (
        WHERE tracks.mainstream_success_4_in_12 = FALSE
          AND success.master_track_id IS NOT NULL
    ) AS date_without_flag
FROM master_tracks AS tracks
LEFT JOIN mainstream_success_dates AS success
  ON tracks.master_track_id = success.master_track_id;
