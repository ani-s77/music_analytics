#!/usr/bin/env python3
"""Download Billboard Hot 100 history and create analysis-ready CSV files.

The source archive is maintained by mhollingshead on GitHub and contains one
record per song per weekly chart. This script uses only the Python standard
library so it can run without installing packages.
"""

from __future__ import annotations

import argparse
import csv
import json
import random
import shutil
import sys
import urllib.error
import urllib.request
from collections import defaultdict
from datetime import date
from pathlib import Path


SOURCE_URL = (
    "https://raw.githubusercontent.com/"
    "mhollingshead/billboard-hot-100/main/all.json"
)
SOURCE_PAGE = "https://github.com/mhollingshead/billboard-hot-100"
USER_AGENT = "billboard-sleeper-hit-audit/0.1"

ERAS = (
    ("1958-1969", 1958, 1969),
    ("1970-1979", 1970, 1979),
    ("1980-1989", 1980, 1989),
    ("1990-1999", 1990, 1999),
    ("2000-2009", 2000, 2009),
    ("2010-2014", 2010, 2014),
    ("2015-2019", 2015, 2019),
    ("2020-present", 2020, 9999),
)

ENTRY_FIELDS = (
    "chart_date",
    "chart_year",
    "song_title",
    "artist_credit",
    "chart_position",
    "previous_position",
    "peak_position_to_date",
    "weeks_on_chart_to_date",
)

SONG_FIELDS = (
    "song_id",
    "song_title",
    "artist_credit",
    "first_billboard_date",
    "first_top40_date",
    "first_top10_date",
    "peak_rank",
    "chart_appearances",
    "top40_appearances",
    "top10_appearances",
    "last_billboard_date",
)

AUDIT_EXTRA_FIELDS = (
    "sample_era",
    "sample_peak_group",
    "candidate_title",
    "candidate_artist",
    "musicbrainz_recording_id",
    "recording_first_release_date",
    "single_release_date",
    "date_precision",
    "release_type",
    "genre_raw",
    "match_status",
    "match_confidence",
    "date_confidence",
    "issue_type",
    "evidence_url",
    "review_notes",
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Download Billboard Hot 100 history and write CSV files."
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("data/processed"),
        help="Directory for generated CSV files (default: data/processed).",
    )
    parser.add_argument(
        "--cache-dir",
        type=Path,
        default=Path("data/raw"),
        help="Directory for the downloaded JSON archive (default: data/raw).",
    )
    parser.add_argument(
        "--refresh",
        action="store_true",
        help="Download the source again even if a cached copy exists.",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=20261123,
        help="Random seed for the reproducible audit sample.",
    )
    return parser.parse_args()


def download(url: str, destination: Path, refresh: bool) -> None:
    if destination.exists() and not refresh:
        print(f"Using cached source: {destination}")
        return

    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_suffix(destination.suffix + ".part")
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    print(f"Downloading {url}")
    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            with temporary.open("wb") as target:
                shutil.copyfileobj(response, target)
        temporary.replace(destination)
    except (urllib.error.URLError, TimeoutError) as exc:
        temporary.unlink(missing_ok=True)
        raise RuntimeError(f"Could not download Billboard archive: {exc}") from exc


def load_charts(source_path: Path) -> list[dict]:
    try:
        with source_path.open("r", encoding="utf-8") as source:
            charts = json.load(source)
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"Could not read {source_path}: {exc}") from exc

    if not isinstance(charts, list) or not charts:
        raise RuntimeError("The source archive did not contain a non-empty chart list.")
    return charts


def make_song_id(index: int) -> str:
    return f"song_{index:06d}"


def build_rows(charts: list[dict]) -> tuple[list[dict], list[dict]]:
    entries: list[dict] = []
    appearances: dict[tuple[str, str], list[dict]] = defaultdict(list)

    for chart in charts:
        chart_date = chart.get("date")
        try:
            chart_year = date.fromisoformat(chart_date).year
        except (TypeError, ValueError) as exc:
            raise RuntimeError(f"Invalid chart date: {chart_date!r}") from exc

        chart_data = chart.get("data")
        if not isinstance(chart_data, list):
            raise RuntimeError(f"Chart {chart_date} has no data list.")

        for item in chart_data:
            title = str(item.get("song", "")).strip()
            artist = str(item.get("artist", "")).strip()
            position = item.get("this_week")
            if not title or not artist or not isinstance(position, int):
                raise RuntimeError(f"Invalid chart row on {chart_date}: {item!r}")

            row = {
                "chart_date": chart_date,
                "chart_year": chart_year,
                "song_title": title,
                "artist_credit": artist,
                "chart_position": position,
                "previous_position": item.get("last_week"),
                "peak_position_to_date": item.get("peak_position"),
                "weeks_on_chart_to_date": item.get("weeks_on_chart"),
            }
            entries.append(row)
            appearances[(title, artist)].append(row)

    songs: list[dict] = []
    for index, ((title, artist), rows) in enumerate(
        sorted(appearances.items(), key=lambda value: value[0]), start=1
    ):
        rows.sort(key=lambda row: row["chart_date"])
        top40_dates = [r["chart_date"] for r in rows if r["chart_position"] <= 40]
        top10_dates = [r["chart_date"] for r in rows if r["chart_position"] <= 10]
        songs.append(
            {
                "song_id": make_song_id(index),
                "song_title": title,
                "artist_credit": artist,
                "first_billboard_date": rows[0]["chart_date"],
                "first_top40_date": top40_dates[0] if top40_dates else "",
                "first_top10_date": top10_dates[0] if top10_dates else "",
                "peak_rank": min(r["chart_position"] for r in rows),
                "chart_appearances": len(rows),
                "top40_appearances": len(top40_dates),
                "top10_appearances": len(top10_dates),
                "last_billboard_date": rows[-1]["chart_date"],
            }
        )
    return entries, songs


def era_for_year(year: int) -> str | None:
    for label, first_year, last_year in ERAS:
        if first_year <= year <= last_year:
            return label
    return None


def peak_group(peak_rank: int) -> str:
    if peak_rank <= 10:
        return "Top 10"
    if peak_rank <= 40:
        return "11-40"
    return "41-100"


def choose_sample(songs: list[dict], seed: int) -> list[dict]:
    """Choose five songs per era: one Top 10, two 11-40, and two 41-100."""
    randomizer = random.Random(seed)
    candidates: dict[tuple[str, str], list[dict]] = defaultdict(list)

    for song in songs:
        first_year = date.fromisoformat(song["first_billboard_date"]).year
        era = era_for_year(first_year)
        if era:
            candidates[(era, peak_group(song["peak_rank"]))].append(song)

    requested = (("Top 10", 1), ("11-40", 2), ("41-100", 2))
    selected: list[dict] = []
    for era, _, _ in ERAS:
        for group, count in requested:
            pool = candidates[(era, group)]
            if len(pool) < count:
                raise RuntimeError(
                    f"Not enough songs to sample {count} from {era} / {group}."
                )
            for song in randomizer.sample(pool, count):
                audit_row = dict(song)
                audit_row["sample_era"] = era
                audit_row["sample_peak_group"] = group
                for field in AUDIT_EXTRA_FIELDS[2:]:
                    audit_row[field] = ""
                selected.append(audit_row)
    return selected


def write_csv(path: Path, fields: tuple[str, ...], rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as target:
        writer = csv.DictWriter(target, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def validate(entries: list[dict], songs: list[dict], sample: list[dict]) -> None:
    if len(sample) != 40:
        raise RuntimeError(f"Expected 40 sampled songs, found {len(sample)}.")
    if any(not 1 <= row["chart_position"] <= 100 for row in entries):
        raise RuntimeError("At least one weekly chart position is outside 1-100.")
    if any(not 1 <= row["peak_rank"] <= 100 for row in songs):
        raise RuntimeError("At least one song peak rank is outside 1-100.")
    if len({row["song_id"] for row in songs}) != len(songs):
        raise RuntimeError("Generated song IDs are not unique.")


def main() -> int:
    args = parse_args()
    source_path = args.cache_dir / "billboard_hot_100_all.json"
    try:
        download(SOURCE_URL, source_path, args.refresh)
        charts = load_charts(source_path)
        entries, songs = build_rows(charts)
        sample = choose_sample(songs, args.seed)
        validate(entries, songs, sample)

        entries_path = args.output_dir / "billboard_chart_entries.csv"
        songs_path = args.output_dir / "billboard_songs.csv"
        audit_path = args.output_dir / "billboard_manual_audit_sample.csv"
        write_csv(entries_path, ENTRY_FIELDS, entries)
        write_csv(songs_path, SONG_FIELDS, songs)
        write_csv(audit_path, SONG_FIELDS + AUDIT_EXTRA_FIELDS, sample)
    except RuntimeError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    print(f"Source: {SOURCE_PAGE}")
    print(f"Charts: {len(charts):,}")
    print(f"Weekly chart rows: {len(entries):,} -> {entries_path}")
    print(f"Unique title/artist rows: {len(songs):,} -> {songs_path}")
    print(f"Manual audit rows: {len(sample):,} -> {audit_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
