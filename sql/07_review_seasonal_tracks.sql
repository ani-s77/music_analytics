-- Prerequisite:
--   .read sql/06_identify_seasonal_tracks.sql
--
-- Review only the tracks classified as recurring seasonal.

SELECT *
FROM track_seasonality
WHERE is_recurring_seasonal = TRUE
ORDER BY
    holiday_seasons DESC,
    winter_week_share DESC,
    track_title;

-- Quick classification summary for validation.
SELECT
    is_recurring_seasonal,
    COUNT(*) AS track_count
FROM track_seasonality
GROUP BY is_recurring_seasonal
ORDER BY is_recurring_seasonal DESC;
