-- Older Billboard hits that appeared much later in the Spotify chart data.
-- A large positive value is evidence of a catalog resurgence, not a sleeper hit.
SELECT
    track_title,
    artist_credit,
    spotify_first_week,
    billboard_first_week,
    spotify_peak_rank,
    billboard_peak_rank,
    DATE_DIFF(
        'day',
        billboard_first_week,
        spotify_first_week
    ) AS days_from_billboard_to_spotify
FROM master_tracks
WHERE spotify_peak_rank > 50
  AND billboard_peak_rank <= 10
ORDER BY days_from_billboard_to_spotify DESC
LIMIT 20;
