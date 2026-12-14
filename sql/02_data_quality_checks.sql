-- Confirm that the master table has one row per ID and title/artist pair.
SELECT
    COUNT(*) AS total_rows,
    COUNT(DISTINCT master_track_id) AS unique_track_ids,
    COUNT(
        DISTINCT LOWER(TRIM(track_title))
        || '||'
        || LOWER(TRIM(artist_credit))
    ) AS unique_title_artist_pairs
FROM master_tracks;

-- Calculate the share of recordings that achieved four Top 40 weeks in a
-- rolling 12-week period.
SELECT
    COUNT(*) AS total_tracks,
    SUM(
        CASE
        WHEN mainstream_success_4_in_12 = TRUE THEN 1
        ELSE 0
        END
    ) AS successful_tracks,
    ROUND(100.0 * successful_tracks / total_tracks, 2) AS success_pct
FROM master_tracks;
