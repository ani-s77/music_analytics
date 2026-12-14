# Billboard sleeper-hit analysis

This repository begins with a reproducible ingestion and manual metadata-audit
workflow for studying delayed Billboard Hot 100 success.

## Generate the CSV files

Python 3 is the only requirement.

```bash
python3 scripts/ingest_billboard.py
```

The command downloads the complete public chart archive and creates:

- `data/processed/billboard_chart_entries.csv`: one row per song per chart week.
- `data/processed/billboard_songs.csv`: one row per exact title/artist pair with
  Billboard lifecycle fields.
- `data/processed/billboard_manual_audit_sample.csv`: 40 reproducibly sampled
  songs, stratified across eight eras and three peak-position groups. Blank
  columns are included for manual MusicBrainz review.

To download a fresh source archive instead of using the cached JSON:

```bash
python3 scripts/ingest_billboard.py --refresh
```

To write the files elsewhere:

```bash
python3 scripts/ingest_billboard.py --output-dir path/to/output
```

## Fetch MusicBrainz candidates

You do not need to download the MusicBrainz database. After creating the
Billboard audit sample, query the public MusicBrainz API for candidate recordings:

```bash
python3 scripts/fetch_musicbrainz_candidates.py --max-songs 10
```

This creates `data/processed/musicbrainz_candidates.csv`. Each Billboard song
can have several candidate rows. Review the title, artist, first release date,
release names and linked MusicBrainz page, then enter `accept`, `reject` or
`uncertain` in `review_decision`.

MusicBrainz asks API clients to send a meaningful user agent and limit request
frequency. The script identifies itself and waits 1.1 seconds between searches.
Once the trial looks useful, omit `--max-songs 10` to process all 40 audit songs.

To download every MusicBrainz search result for all audit songs and create a
separate match-count file:

```bash
python3 scripts/fetch_musicbrainz_candidates.py \
  --all \
  --output data/processed/musicbrainz_all_matches.csv \
  --summary-output data/processed/musicbrainz_match_counts.csv
```

`musicbrainz_result_count` is the number of search candidates reported by
MusicBrainz. It is not the number of candidates confirmed to be the correct
recording. The candidate file must still be reviewed or passed through a later
matching rule.

To find deduplicated Spotify/Billboard pairs that require human review across
the complete overlapping archive:

```bash
python3 scripts/find_spotify_billboard_review_cases.py
```

The output includes same-title records with different artist credits, titles
shared by multiple Billboard rows in a week, and likely title variants missed
by exact normalization. `review_decision` and `review_notes` are intentionally
blank for manual music-domain review.

## Audit Spotify-to-Billboard matching

After downloading the US weekly Spotify archive to
`data/raw/spotify_weekly_us_merged.csv`, compare four Spotify weeks with the
Billboard charts dated two days later:

```bash
python3 scripts/audit_spotify_billboard_matches.py
```

The detailed output preserves the Spotify URI and labels title/artist matches,
artist-credit differences, ambiguous titles and songs that simply did not
appear on Billboard that week. The summary file reports counts by week. A
Spotify-only row is not a failed identity match; it means there was no same-title
Billboard record to match during that paired week.

## Build the recording master table

After completing `spotify_billboard_review_cases_completed.csv`, generate the
analysis-ready recording table and its source bridge:

```bash
python3 scripts/build_master_tracks.py
```

This creates:

- `data/processed/master_tracks.csv`: one row per recording observed in both
  Spotify and Billboard, with chart-history aggregates and a `4 in 12` Top 40
  success flag.
- `data/processed/master_track_source_bridge.csv`: the Spotify URI-to-Billboard
  identity links supporting each master record.

Exact title/artist matches can link across different eras, allowing older
Billboard songs with later Spotify resurgences to remain in the analysis.
Reviewed `y` cases merge alternate credits. Reviewed `d` cases remain separate,
and a separate version is included only if that version occurs in both sources.

## Run the SQL analysis

Install DuckDB, open a persistent local database from the repository root, and
load the analysis tables:

```bash
duckdb data/music_analytics.duckdb
```

```text
.read sql/01_create_tables.sql
```

The SQL analysis is organized in execution order:

1. `01_create_tables.sql` imports the CSV sources.
2. `02_data_quality_checks.sql` validates identity uniqueness and success counts.
3. `03_longest_top_40_runs.sql` explores Billboard longevity.
4. `04_catalog_resurgences.sql` separates older hits with later Spotify activity.
5. `05_sleeper_hit_candidates.sql` preserves the initial debut-based exploration.
6. `06_identify_seasonal_tracks.sql` creates the `track_seasonality` view.
7. `07_review_seasonal_tracks.sql` audits the recurring seasonal classifications.
8. `08_mainstream_success_dates.sql` creates the `mainstream_success_dates` view.
9. `09_refined_sleeper_hit_candidates.sql` creates the current proxy candidate view.

For the refined analysis, run the dependent views in order:

```text
.read sql/06_identify_seasonal_tracks.sql
.read sql/08_mainstream_success_dates.sql
.read sql/09_refined_sleeper_hit_candidates.sql
```

## Current analytical definitions

**Sustained mainstream success** means at least four Billboard Top 40 appearances
inside a rolling 12-week period. `mainstream_success_date` is the first week in
which a recording completes that condition.

**Recurring seasonal** means at least 75% of a recording's Billboard weeks occur
in November, December, or January across at least two holiday seasons. December
and the following January are treated as one season.

**Proxy sleeper-hit candidate** currently means a nonseasonal recording with at
least four observed Spotify chart weeks before its Billboard debut and at least
60 days between its first observed Spotify week and Billboard debut. Candidates
at 90 days or more are labeled high-confidence; 60–89 days form the broader
sensitivity group. The analysis also retains the later sustained-success date
and the total delay from first Spotify observation to sustained success.

This is still a proxy definition. The next enrichment step is adding release
dates so the final delay can begin at release rather than the first observation
in the available Spotify chart archive.

## Open the audit sample in Google Sheets

1. Open Google Sheets and create a blank spreadsheet.
2. Select **File > Import > Upload**.
3. Upload `data/processed/billboard_manual_audit_sample.csv`.
4. Choose **Replace spreadsheet** or **Insert new sheet**.

The CSV is UTF-8 with a byte-order mark so names and punctuation import cleanly
into common spreadsheet applications.

## Important limitations

- `spotify_first_week` is the first observation in the available Spotify chart
  archive, not a release date or first availability on Spotify.
- Spotify stream totals sum the observed weekly chart values and are not lifetime
  platform totals.
- Exact title/artist matching is supplemented by reviewed identity decisions,
  but unusual remasters or unreviewed credit changes can still require auditing.
- The seasonality rule detects recurring seasonal behavior; a new holiday song
  observed in only one season may not be flagged.
- Release dates and genre metadata have not yet been added, so predictive
  modeling would be premature.

## Data source

The chart archive is maintained at
<https://github.com/mhollingshead/billboard-hot-100>. It contains weekly Hot 100
chart records from 1958 onward and is updated regularly. Review the source and
Billboard's applicable terms before redistributing raw or derived data.
