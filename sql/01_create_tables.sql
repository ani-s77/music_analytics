-- Rebuild the local DuckDB tables from the project CSV files.
-- Run from the repository root:
--   duckdb data/music_analytics.duckdb < sql/01_create_tables.sql

CREATE OR REPLACE TABLE master_tracks AS
SELECT *
FROM read_csv('data/processed/master_tracks.csv');

CREATE OR REPLACE TABLE master_track_source_bridge AS
SELECT *
FROM read_csv('data/processed/master_track_source_bridge.csv');

CREATE OR REPLACE TABLE spotify_weekly AS
SELECT *
FROM read_csv('data/raw/spotify_weekly_us_merged.csv');

CREATE OR REPLACE TABLE billboard_weekly AS
SELECT *
FROM read_csv('data/processed/billboard_chart_entries.csv');
