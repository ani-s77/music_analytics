-- Recordings with the most total Billboard Top 40 weeks.
SELECT
    track_title,
    artist_credit,
    billboard_top_40_weeks,
    billboard_peak_rank,
    spotify_peak_rank
FROM master_tracks
ORDER BY billboard_top_40_weeks DESC
LIMIT 20;
