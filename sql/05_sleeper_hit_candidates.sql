-- Successful recordings whose first observed Spotify chart week preceded their
-- first Billboard week. This is a candidate list, not a final classification:
-- release dates and seasonal behavior still need to be incorporated.
SELECT
    track_title,
    artist_credit,
    spotify_first_week,
    billboard_first_week,
    spotify_peak_rank,
    billboard_peak_rank,
    DATE_DIFF(
        'day',
        spotify_first_week,
        billboard_first_week
    ) AS days_to_billboard
FROM master_tracks
WHERE mainstream_success_4_in_12 = TRUE
  AND spotify_first_week < billboard_first_week
ORDER BY days_to_billboard DESC
LIMIT 25;

-- Exploratory non-extreme candidate window. The 60-to-730-day range is a
-- temporary filter and should not replace a proper seasonal-song flag.
WITH sleeper_candidates AS (
    SELECT
        track_title,
        artist_credit,
        spotify_first_week,
        billboard_first_week,
        spotify_peak_rank,
        billboard_peak_rank,
        DATE_DIFF(
            'day',
            spotify_first_week,
            billboard_first_week
        ) AS days_to_billboard
    FROM master_tracks
    WHERE mainstream_success_4_in_12 = TRUE
      AND spotify_first_week < billboard_first_week
)
SELECT *
FROM sleeper_candidates
WHERE days_to_billboard BETWEEN 60 AND 730
ORDER BY days_to_billboard DESC;
