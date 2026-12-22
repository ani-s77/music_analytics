-- Prerequisites:
--   .read sql/06_identify_seasonal_tracks.sql
--   .read sql/08_mainstream_success_dates.sql
--   .read sql/09_refined_sleeper_hit_candidates.sql
--
-- Export the 18 proxy candidates for manual release-date verification.

COPY (
    SELECT
        master_track_id,
        track_title,
        artist_credit,
        candidate_tier,
        spotify_first_week,
        billboard_first_week,
        mainstream_success_date,
        days_to_billboard_debut,
        days_to_mainstream_success,
        spotify_weeks_before_billboard,
        best_spotify_rank_before_billboard,
        billboard_peak_rank,
        billboard_top_40_weeks,
        CAST(NULL AS DATE) AS release_date,
        CAST(NULL AS VARCHAR) AS release_date_source,
        CAST(NULL AS VARCHAR) AS source_url,
        'pending' AS verification_status,
        CAST(NULL AS VARCHAR) AS review_notes
    FROM sleeper_hit_candidates
    ORDER BY
        days_to_billboard_debut DESC,
        days_to_mainstream_success DESC
)
TO 'data/processed/release_date_review.csv'
WITH (HEADER, DELIMITER ',');
