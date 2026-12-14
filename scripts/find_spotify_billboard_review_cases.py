#!/usr/bin/env python3
"""Find Spotify/Billboard track pairs that require human review.

Two types of review cases are emitted across every overlapping chart week:

1. Same normalized title, but artist credits differ or multiple Billboard rows
   share that title.
2. No exact normalized-title match, but a very similar title and compatible
   artist credit suggest that the exact matcher missed a real match.

Repeated weekly observations are collapsed into one row per Spotify URI and
Billboard title/artist candidate.
"""

from __future__ import annotations

import argparse
import csv
import re
import unicodedata
from collections import defaultdict
from datetime import date, timedelta
from difflib import SequenceMatcher
from pathlib import Path


OUTPUT_FIELDS = (
    "review_case_id",
    "review_reason",
    "spotify_title",
    "spotify_artist",
    "spotify_uri",
    "billboard_title",
    "billboard_artist",
    "title_similarity",
    "artist_similarity",
    "weeks_observed",
    "first_spotify_week",
    "last_spotify_week",
    "best_spotify_rank",
    "best_billboard_rank",
    "example_spotify_week",
    "example_billboard_week",
    "example_spotify_rank",
    "example_billboard_rank",
    "review_decision",
    "review_notes",
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Find ambiguous and likely missed Spotify/Billboard matches."
    )
    parser.add_argument(
        "--spotify",
        type=Path,
        default=Path("data/raw/spotify_weekly_us_merged.csv"),
    )
    parser.add_argument(
        "--billboard",
        type=Path,
        default=Path("data/processed/billboard_chart_entries.csv"),
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("data/processed/spotify_billboard_review_cases.csv"),
    )
    parser.add_argument(
        "--fuzzy-title-threshold",
        type=float,
        default=0.88,
        help="Minimum title similarity for likely missed matches.",
    )
    parser.add_argument(
        "--fuzzy-artist-threshold",
        type=float,
        default=0.55,
        help="Minimum artist similarity for likely missed matches.",
    )
    return parser.parse_args()


def normalize(value: str) -> str:
    value = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode()
    value = value.casefold().replace("&", " and ")
    return re.sub(r"[^a-z0-9]+", "", value)


def similarity(left: str, right: str) -> float:
    return SequenceMatcher(None, normalize(left), normalize(right)).ratio()


def read_csv(path: Path) -> list[dict]:
    with path.open("r", encoding="utf-8-sig", newline="") as source:
        return list(csv.DictReader(source))


def close_enough_length(left: str, right: str, threshold: float) -> bool:
    if not left or not right:
        return False
    shorter, longer = sorted((len(left), len(right)))
    return shorter / longer >= max(0.65, threshold - 0.20)


def main() -> int:
    args = parse_args()
    spotify_rows = read_csv(args.spotify)
    billboard_rows = read_csv(args.billboard)

    billboard_by_date: dict[str, list[dict]] = defaultdict(list)
    billboard_by_date_title: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for row in billboard_rows:
        billboard_by_date[row["chart_date"]].append(row)
        billboard_by_date_title[
            (row["chart_date"], normalize(row["song_title"]))
        ].append(row)

    observations: dict[tuple[str, str, str, str], list[dict]] = defaultdict(list)
    overlap_rows = 0
    exact_safe_rows = 0

    for spotify in spotify_rows:
        billboard_date = (
            date.fromisoformat(spotify["chart_date"]) + timedelta(days=2)
        ).isoformat()
        weekly_billboard = billboard_by_date.get(billboard_date, [])
        if not weekly_billboard:
            continue
        overlap_rows += 1

        spotify_title_norm = normalize(spotify["song"])
        spotify_artist_norm = normalize(spotify["performer"])
        exact_title_candidates = billboard_by_date_title.get(
            (billboard_date, spotify_title_norm), []
        )

        if exact_title_candidates:
            scored = sorted(
                (
                    (similarity(spotify["performer"], candidate["artist_credit"]), candidate)
                    for candidate in exact_title_candidates
                ),
                key=lambda pair: pair[0],
                reverse=True,
            )
            artist_score, candidate = scored[0]
            exact_artist = spotify_artist_norm == normalize(candidate["artist_credit"])
            unambiguous = len(exact_title_candidates) == 1
            if exact_artist and unambiguous:
                exact_safe_rows += 1
                continue
            reason = (
                "multiple_billboard_rows_for_title"
                if len(exact_title_candidates) > 1
                else "same_title_different_artist_credit"
            )
            selected = [(reason, 1.0, artist_score, candidate)]
        else:
            possible: list[tuple[float, float, dict]] = []
            for candidate in weekly_billboard:
                candidate_title_norm = normalize(candidate["song_title"])
                if not close_enough_length(
                    spotify_title_norm, candidate_title_norm, args.fuzzy_title_threshold
                ):
                    continue
                title_score = SequenceMatcher(
                    None, spotify_title_norm, candidate_title_norm
                ).ratio()
                if title_score < args.fuzzy_title_threshold:
                    continue
                artist_score = similarity(
                    spotify["performer"], candidate["artist_credit"]
                )
                if artist_score >= args.fuzzy_artist_threshold:
                    possible.append((title_score, artist_score, candidate))
            if not possible:
                continue
            possible.sort(key=lambda item: (item[0], item[1]), reverse=True)
            title_score, artist_score, candidate = possible[0]
            selected = [
                ("likely_missed_title_variant", title_score, artist_score, candidate)
            ]

        for reason, title_score, artist_score, candidate in selected:
            key = (
                spotify["spotify_uri"],
                candidate["song_title"],
                candidate["artist_credit"],
                reason,
            )
            observations[key].append(
                {
                    "spotify": spotify,
                    "billboard": candidate,
                    "billboard_date": billboard_date,
                    "title_similarity": title_score,
                    "artist_similarity": artist_score,
                }
            )

    output_rows: list[dict] = []
    sorted_items = sorted(
        observations.items(),
        key=lambda item: (
            item[1][0]["spotify"]["song"].casefold(),
            item[1][0]["spotify"]["performer"].casefold(),
            item[0][3],
        ),
    )
    for index, ((spotify_uri, _, _, reason), rows) in enumerate(
        sorted_items, start=1
    ):
        example = rows[0]
        spotify = example["spotify"]
        billboard = example["billboard"]
        output_rows.append(
            {
                "review_case_id": f"review_{index:04d}",
                "review_reason": reason,
                "spotify_title": spotify["song"],
                "spotify_artist": spotify["performer"],
                "spotify_uri": spotify_uri,
                "billboard_title": billboard["song_title"],
                "billboard_artist": billboard["artist_credit"],
                "title_similarity": round(example["title_similarity"], 3),
                "artist_similarity": round(example["artist_similarity"], 3),
                "weeks_observed": len(rows),
                "first_spotify_week": min(r["spotify"]["chart_date"] for r in rows),
                "last_spotify_week": max(r["spotify"]["chart_date"] for r in rows),
                "best_spotify_rank": min(
                    int(r["spotify"]["chart_position"]) for r in rows
                ),
                "best_billboard_rank": min(
                    int(r["billboard"]["chart_position"]) for r in rows
                ),
                "example_spotify_week": spotify["chart_date"],
                "example_billboard_week": example["billboard_date"],
                "example_spotify_rank": spotify["chart_position"],
                "example_billboard_rank": billboard["chart_position"],
                "review_decision": "",
                "review_notes": "",
            }
        )

    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", encoding="utf-8-sig", newline="") as target:
        writer = csv.DictWriter(target, fieldnames=OUTPUT_FIELDS)
        writer.writeheader()
        writer.writerows(output_rows)

    print(f"Spotify rows with an aligned Billboard week: {overlap_rows:,}")
    print(f"Unambiguous same-title/same-artist rows skipped: {exact_safe_rows:,}")
    print(f"Human-review cases written: {len(output_rows):,} -> {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
