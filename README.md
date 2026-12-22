# Predicting Billboard Success from Early Spotify Performance

Can a song's first eight calendar weeks on the US Spotify chart predict whether
it will later achieve sustained mainstream success?

This project combines weekly Spotify and Billboard Hot 100 chart histories to
build a leakage-controlled prediction cohort. It treats the problem as a music
product-analytics decision: given limited promotional resources, which tracks
show early evidence that they may cross over into sustained mainstream success?

The project is in active development. The data pipeline and analytical cohort
are complete. Exploratory analysis, predictive modeling, and a Tableau dashboard
are the next deliverables.

## Current results

The primary analysis sample contains 4,807 recording groups observed from 2017
through 2021:

| Metric | Result |
| --- | ---: |
| Eligible recordings | 4,807 |
| Sustained Billboard successes | 129 |
| Control recordings | 4,678 |
| Baseline success rate | 2.68% |

Early momentum and persistence show the strongest preliminary relationships
with later success:

| Early Spotify behavior | Sustained-success rate |
| --- | ---: |
| Charted in 1–2 of the first 8 weeks | 1.12% |
| Charted in 7–8 of the first 8 weeks | 7.24% |
| Improving rank trajectory | 13.43% |
| Weekly streams grew at least 20% | 16.00% |
| Persistent and improving rank | 18.07% |

These are descriptive associations, not causal effects. The planned model will
test whether the signals remain useful on later, unseen time periods.

## Research design

### Outcome

**Sustained mainstream success** means that a recording appears in the
Billboard Top 40 during at least four weeks in a rolling 12-week period.

The binary modeling outcome is whether the recording first completes this
condition during the 52 weeks following the Spotify observation window.

### Observation and outcome windows

For each Spotify URI:

```text
First Spotify week
        |
        |<------ 8 calendar weeks ------>|<-------- 52 weeks -------->|
        |       feature window            |        outcome window      |
        |                                 |
        +------------------------- prediction date
```

The windows are half-open:

- Feature window: `[spotify_first_week, spotify_first_week + 56 days)`
- Outcome window: `[prediction_date, prediction_date + 364 days)`

This prevents week nine from entering the early Spotify features and ensures
that the feature and outcome windows do not overlap.

### Control group

The cohort begins with **every Spotify URI**, then left-joins Billboard outcomes.
This retains two valid control types:

1. Tracks that entered Billboard but did not achieve sustained Top 40 success.
2. Tracks with no Billboard debut during the 52-week outcome window.

Starting with the Spotify population is important. An inner join would remove
Spotify-only tracks and create a control group containing only songs that had
already reached Billboard.

### Eligibility and leakage controls

The primary cohort:

- Requires a complete eight-week Spotify feature window.
- Requires a complete 52-week Billboard outcome window.
- Excludes tracks first observed on the first date of the Spotify archive.
- Excludes recordings that had already achieved the outcome before prediction.
- Excludes catalog tracks with Billboard history before their first observed
  Spotify week.
- Keeps only the earliest eligible Spotify URI for each matched recording group.

The full cohort retains additional flags for baseline and stricter pre-Billboard
sensitivity analyses.

## Early Spotify features

The pipeline calculates features using only information available before the
prediction date:

- Weeks charted and weeks missing during the first eight calendar weeks
- Initial, final, best, worst, average, and median Spotify rank
- Rank improvement and rank slope
- Initial, final, total, average, and maximum weekly streams
- Stream change, percentage growth, and stream slope
- Active chart span and recording identity metadata

Billboard outcomes, future chart performance, eligibility flags, and cohort
labels must not be used as model inputs.

## Data pipeline

```mermaid
flowchart LR
    A["Weekly Spotify chart data"] --> C["Identity matching and review"]
    B["Billboard Hot 100 archive"] --> C
    C --> D["Recording master and source bridge"]
    D --> E["8-week Spotify feature windows"]
    D --> F["Rolling 4-in-12 Billboard outcome"]
    E --> G["Modeling cohort"]
    F --> G
    G --> H["Exploratory analysis and model"]
    G --> I["Tableau dashboard"]
```

### Recording identity

Spotify URIs identify platform recordings, while Billboard data contains song
titles and artist credits. The matching workflow combines:

- Normalized exact title and artist matches
- Human-reviewed title and credit variants
- Explicit keep-separate decisions for covers and unrelated same-title songs
- A source bridge that preserves the evidence behind every accepted match

Multiple Spotify URIs connected to the same Billboard recording receive one
`model_group_id`. The primary modeling sample keeps the earliest URI per group,
preventing rereleases or alternate platform URIs from becoming duplicate
training examples.

## Repository structure

```text
music_analytics/
├── data/
│   ├── raw/                         # Downloaded inputs; not committed
│   ├── processed/                   # Audit and analysis-ready CSVs
│   └── music_analytics.duckdb       # Local analytical database; not committed
├── scripts/
│   ├── ingest_billboard.py
│   ├── find_spotify_billboard_review_cases.py
│   ├── apply_spotify_billboard_review_decisions.py
│   ├── audit_spotify_billboard_matches.py
│   └── build_master_tracks.py
├── sql/
│   ├── 01_create_tables.sql
│   ├── 06_identify_seasonal_tracks.sql
│   ├── 08_mainstream_success_dates.sql
│   ├── 11_build_spotify_modeling_cohort.sql
│   └── 12_validate_spotify_modeling_cohort.sql
└── README.md
```

The numbered SQL directory also contains exploratory queries for chart longevity,
catalog resurgences, sleeper-hit candidates, seasonality, and release-date review.

## Key outputs

| File | Grain and purpose |
| --- | --- |
| `master_tracks.csv` | One row per matched recording with Spotify and Billboard lifecycle metrics |
| `master_track_source_bridge.csv` | Accepted Spotify URI-to-Billboard identity links |
| `spotify_modeling_cohort.csv` | All 5,994 URI-level rows with eligibility and audit fields |
| `spotify_primary_modeling_sample.csv` | Analysis-ready sample with one row per recording group |
| `release_date_review.csv` | Manually reviewed release dates for sleeper-hit investigation |

## Reproducing the cohort

### Requirements

- Python 3.10 or later
- DuckDB CLI
- Weekly US Spotify chart data saved as
  `data/raw/spotify_weekly_us_merged.csv`

The Python ingestion and identity scripts use the standard library.

### 1. Download and prepare Billboard history

```bash
python3 scripts/ingest_billboard.py
```

This downloads the public Billboard archive and creates the weekly chart-entry
file used by the matching and SQL pipelines.

### 2. Build the recording master

The repository includes the completed review decisions. After the Spotify and
Billboard weekly files are available, run:

```bash
python3 scripts/build_master_tracks.py
```

To regenerate ambiguous matching cases before building the master:

```bash
python3 scripts/find_spotify_billboard_review_cases.py
```

### 3. Build the DuckDB cohort

From the repository root:

```bash
duckdb data/music_analytics.duckdb
```

Then execute:

```sql
.read sql/01_create_tables.sql
.read sql/06_identify_seasonal_tracks.sql
.read sql/08_mainstream_success_dates.sql
.read sql/11_build_spotify_modeling_cohort.sql
.read sql/12_validate_spotify_modeling_cohort.sql
```

The build exports both the full audit cohort and the deduplicated primary sample
to `data/processed/`.

### 4. Explore the cohort

```sql
SELECT
    mainstream_success_within_52_weeks AS successful,
    COUNT(*) AS tracks,
    ROUND(AVG(weeks_charted_first_8), 2) AS avg_weeks_charted,
    ROUND(AVG(best_rank_first_8), 2) AS avg_best_rank,
    ROUND(AVG(rank_improvement_first_to_last), 2) AS avg_rank_improvement
FROM spotify_primary_modeling_sample
GROUP BY mainstream_success_within_52_weeks;
```

## Validation

`12_validate_spotify_modeling_cohort.sql` verifies:

- One cohort row per Spotify URI
- One analysis row per recording group
- Correct eight-week and 52-week window boundaries
- No duplicate recording groups
- No pre-prediction outcome leakage
- No catalog-history leakage in the primary cohort
- Expected class and persistence distributions
- No Spotify URI linked to multiple master recordings

The current build returns zero failures for these checks.

## Project roadmap

- [x] Ingest and normalize Billboard chart history
- [x] Audit Spotify-to-Billboard identity matches
- [x] Build a recording master and source bridge
- [x] Define rolling sustained-success outcomes
- [x] Construct leakage-controlled feature and outcome windows
- [x] Build and validate the control cohort
- [ ] Publish an exploratory-analysis notebook
- [ ] Train interpretable and tree-based baseline models
- [ ] Evaluate with time-based splits, PR-AUC, precision, recall, and lift
- [ ] Export model scores for Tableau
- [ ] Publish an interactive Tableau dashboard

## Planned model evaluation

Because only 2.68% of the primary cohort reaches the outcome, ordinary accuracy
would be misleading. Model evaluation will emphasize:

- Precision-recall AUC
- Precision and recall among the highest-scored 5% and 10% of tracks
- Lift over the baseline success rate
- Calibration of predicted probabilities
- Performance on later time periods not used for training

## Limitations

- `spotify_first_week` is the first appearance in the available chart archive,
  not necessarily the recording's release date or first availability on Spotify.
- Spotify data contains only tracks that entered the weekly US Top 200. The
  project cannot observe listening behavior below that threshold.
- Spotify stream totals cover observed chart weeks, not lifetime streams.
- Identity review reduces, but cannot eliminate, errors involving remasters,
  rereleases, changing artist credits, and similarly named songs.
- Raw stream counts may not be directly comparable across years as Spotify usage
  and chart methodology change.
- Seasonal detection requires repeated Billboard activity and may miss a new
  holiday release observed during only one season.
- Predictive relationships do not establish that Spotify momentum causes
  Billboard success. Promotion, radio, social media, release strategy, and
  external events may affect both.

## Data sources

- Billboard Hot 100 history: [mhollingshead/billboard-hot-100](https://github.com/mhollingshead/billboard-hot-100)
- Weekly US Spotify chart export covering December 2016 through February 2022
- MusicBrainz API for limited release-date and recording-identity investigation

Raw source files are excluded from Git. Review the original providers' terms
before redistributing source or derived chart data.
