#!/usr/bin/env python3
"""Fetch MusicBrainz recording candidates for a Billboard audit CSV.

This script does not decide which recording is correct. It creates a reviewable
candidate table containing the highest-scoring MusicBrainz search results for
each Billboard song.
"""

from __future__ import annotations

import argparse
import csv
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path


API_URL = "https://musicbrainz.org/ws/2/recording/"
USER_AGENT = "music-analytics-learning-project/0.1 (metadata audit)"

OUTPUT_FIELDS = (
    "song_id",
    "billboard_title",
    "billboard_artist",
    "candidate_rank",
    "musicbrainz_score",
    "candidate_title",
    "candidate_artist",
    "musicbrainz_recording_id",
    "first_release_date",
    "release_titles",
    "release_countries",
    "recording_length_ms",
    "is_video",
    "musicbrainz_url",
    "review_decision",
    "review_notes",
)

SUMMARY_FIELDS = (
    "song_id",
    "billboard_title",
    "billboard_artist",
    "musicbrainz_result_count",
    "candidates_downloaded",
    "results_truncated",
    "search_query",
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Fetch MusicBrainz candidates for Billboard audit songs."
    )
    parser.add_argument(
        "--input",
        type=Path,
        default=Path("data/processed/billboard_manual_audit_sample.csv"),
        help="Billboard audit CSV.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("data/processed/musicbrainz_candidates.csv"),
        help="Candidate review CSV.",
    )
    parser.add_argument(
        "--summary-output",
        type=Path,
        default=Path("data/processed/musicbrainz_match_counts.csv"),
        help="One-row-per-song result count CSV.",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=5,
        choices=range(1, 11),
        metavar="1-10",
        help="Candidates retained per song (default: 5).",
    )
    parser.add_argument(
        "--all",
        action="store_true",
        help="Download every candidate by following MusicBrainz result pages.",
    )
    parser.add_argument(
        "--max-songs",
        type=int,
        help="Only query the first N input songs, useful for a small trial.",
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=1.1,
        help="Seconds between requests (default: 1.1).",
    )
    return parser.parse_args()


def search_query(title: str, artist: str) -> str:
    escaped_title = title.replace('"', r'\"')
    escaped_artist = artist.replace('"', r'\"')
    return f'recording:"{escaped_title}" AND artist:"{escaped_artist}"'


def request_json(params: dict[str, str | int], attempts: int = 4) -> dict:
    url = f"{API_URL}?{urllib.parse.urlencode(params)}"
    request = urllib.request.Request(
        url,
        headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
    )
    for attempt in range(1, attempts + 1):
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                return json.load(response)
        except urllib.error.HTTPError as exc:
            if exc.code not in {429, 500, 502, 503, 504} or attempt == attempts:
                raise
        except urllib.error.URLError:
            if attempt == attempts:
                raise
        time.sleep(2**attempt)
    raise RuntimeError("MusicBrainz request failed without an exception.")


def artist_credit(recording: dict) -> str:
    parts: list[str] = []
    for credit in recording.get("artist-credit", []):
        if isinstance(credit, str):
            parts.append(credit)
            continue
        parts.append(credit.get("name", ""))
        parts.append(credit.get("joinphrase", ""))
    return "".join(parts).strip()


def compact_unique(values: list[str], maximum: int = 5) -> str:
    unique: list[str] = []
    for value in values:
        if value and value not in unique:
            unique.append(value)
    return " | ".join(unique[:maximum])


def candidate_row(song: dict, recording: dict, rank: int) -> dict:
    releases = recording.get("releases", []) or []
    recording_id = recording.get("id", "")
    return {
        "song_id": song["song_id"],
        "billboard_title": song["song_title"],
        "billboard_artist": song["artist_credit"],
        "candidate_rank": rank,
        "musicbrainz_score": recording.get("score", ""),
        "candidate_title": recording.get("title", ""),
        "candidate_artist": artist_credit(recording),
        "musicbrainz_recording_id": recording_id,
        "first_release_date": recording.get("first-release-date", ""),
        "release_titles": compact_unique(
            [str(release.get("title", "")) for release in releases]
        ),
        "release_countries": compact_unique(
            [str(release.get("country", "")) for release in releases]
        ),
        "recording_length_ms": recording.get("length", ""),
        "is_video": recording.get("video", ""),
        "musicbrainz_url": (
            f"https://musicbrainz.org/recording/{recording_id}"
            if recording_id
            else ""
        ),
        "review_decision": "",
        "review_notes": "",
    }


def search_recordings(
    query: str, limit: int, fetch_all: bool, delay: float
) -> tuple[list[dict], int]:
    """Return downloaded recordings and the total count reported by MusicBrainz."""
    page_size = 100 if fetch_all else limit
    offset = 0
    recordings: list[dict] = []
    total_count = 0

    while True:
        result = request_json(
            {
                "query": query,
                "fmt": "json",
                "limit": page_size,
                "offset": offset,
            }
        )
        page = result.get("recordings", []) or []
        total_count = int(result.get("count", len(page)))
        recordings.extend(page)

        if not fetch_all or not page or len(recordings) >= total_count:
            break
        offset += len(page)
        time.sleep(delay)

    return recordings, total_count


def main() -> int:
    args = parse_args()
    with args.input.open("r", encoding="utf-8-sig", newline="") as source:
        songs = list(csv.DictReader(source))
    if args.max_songs is not None:
        songs = songs[: args.max_songs]

    output_rows: list[dict] = []
    summary_rows: list[dict] = []
    for index, song in enumerate(songs, start=1):
        print(
            f"[{index}/{len(songs)}] {song['song_title']} — {song['artist_credit']}",
            flush=True,
        )
        query = search_query(song["song_title"], song["artist_credit"])
        recordings, total_count = search_recordings(
            query=query,
            limit=args.limit,
            fetch_all=args.all,
            delay=args.delay,
        )
        output_rows.extend(
            candidate_row(song, recording, rank)
            for rank, recording in enumerate(recordings, start=1)
        )
        summary_rows.append(
            {
                "song_id": song["song_id"],
                "billboard_title": song["song_title"],
                "billboard_artist": song["artist_credit"],
                "musicbrainz_result_count": total_count,
                "candidates_downloaded": len(recordings),
                "results_truncated": len(recordings) < total_count,
                "search_query": query,
            }
        )
        print(
            f"  {len(recordings):,} downloaded / {total_count:,} reported",
            flush=True,
        )
        if index < len(songs):
            time.sleep(args.delay)

    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", encoding="utf-8-sig", newline="") as target:
        writer = csv.DictWriter(
            target, fieldnames=OUTPUT_FIELDS, extrasaction="ignore"
        )
        writer.writeheader()
        writer.writerows(output_rows)

    args.summary_output.parent.mkdir(parents=True, exist_ok=True)
    with args.summary_output.open(
        "w", encoding="utf-8-sig", newline=""
    ) as target:
        writer = csv.DictWriter(target, fieldnames=SUMMARY_FIELDS)
        writer.writeheader()
        writer.writerows(summary_rows)

    print(f"Wrote {len(output_rows):,} candidate rows to {args.output}")
    print(f"Wrote {len(summary_rows):,} song counts to {args.summary_output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
