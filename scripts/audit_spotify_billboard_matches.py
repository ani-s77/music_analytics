#!/usr/bin/env python3
"""Audit track matching between Spotify US weekly and Billboard Hot 100 data.

The script compares Spotify chart weeks ending Thursday with Billboard charts
dated two days later. It uses normalized title and artist text only to generate
candidate matches; it does not claim that unmatched Spotify songs are errors.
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


DEFAULT_WEEKS = ("2022-01-13", "2022-01-20", "2022-01-27", "2022-02-03")

OUTPUT_FIELDS = (
    "spotify_chart_date",
    "billboard_chart_date",
    "spotify_rank",
    "spotify_title",
    "spotify_artist",
    "spotify_uri",
    "spotify_streams",
    "billboard_rank",
    "billboard_title",
    "billboard_artist",
    "normalized_title",
    "artist_similarity",
    "title_candidates_in_billboard_week",
    "match_status",
    "review_notes",
)

SUMMARY_FIELDS = (
    "spotify_chart_date",
    "billboard_chart_date",
    "spotify_rows",
    "matched_same_title_artist",
    "probable_artist_credit_difference",
    "ambiguous_title",
    "spotify_only_no_billboard_title",
    "matched_or_probable_rate_among_spotify_top200",
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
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
        default=Path("data/processed/spotify_billboard_match_audit.csv"),
    )
    parser.add_argument(
        "--summary-output",
        type=Path,
        default=Path("data/processed/spotify_billboard_match_summary.csv"),
    )
    parser.add_argument(
        "--weeks",
        nargs="+",
        default=list(DEFAULT_WEEKS),
        help="Spotify Thursday chart dates to audit.",
    )
    return parser.parse_args()


def normalize(value: str) -> str:
    value = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode()
    value = value.casefold().replace("&", " and ")
    return re.sub(r"[^a-z0-9]+", "", value)


def artist_similarity(left: str, right: str) -> float:
    return SequenceMatcher(None, normalize(left), normalize(right)).ratio()


def read_csv(path: Path) -> list[dict]:
    with path.open("r", encoding="utf-8-sig", newline="") as source:
        return list(csv.DictReader(source))


def write_csv(path: Path, fields: tuple[str, ...], rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as target:
        writer = csv.DictWriter(target, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def main() -> int:
    args = parse_args()
    selected_weeks = set(args.weeks)
    spotify_rows = [
        row for row in read_csv(args.spotify) if row["chart_date"] in selected_weeks
    ]
    if not spotify_rows:
        raise SystemExit("No Spotify rows found for the requested weeks.")

    billboard_dates = {
        (date.fromisoformat(week) + timedelta(days=2)).isoformat()
        for week in selected_weeks
    }
    billboard_rows = [
        row
        for row in read_csv(args.billboard)
        if row["chart_date"] in billboard_dates
    ]

    billboard_by_week_title: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for row in billboard_rows:
        billboard_by_week_title[
            (row["chart_date"], normalize(row["song_title"]))
        ].append(row)

    audit_rows: list[dict] = []
    for spotify in sorted(
        spotify_rows, key=lambda row: (row["chart_date"], int(row["chart_position"]))
    ):
        billboard_date = (
            date.fromisoformat(spotify["chart_date"]) + timedelta(days=2)
        ).isoformat()
        normalized_title = normalize(spotify["song"])
        candidates = billboard_by_week_title[(billboard_date, normalized_title)]
        base = {
            "spotify_chart_date": spotify["chart_date"],
            "billboard_chart_date": billboard_date,
            "spotify_rank": spotify["chart_position"],
            "spotify_title": spotify["song"],
            "spotify_artist": spotify["performer"],
            "spotify_uri": spotify["spotify_uri"],
            "spotify_streams": spotify["streams"],
            "normalized_title": normalized_title,
            "title_candidates_in_billboard_week": len(candidates),
            "review_notes": "",
        }

        if not candidates:
            audit_rows.append(
                {
                    **base,
                    "match_status": "spotify_only_no_billboard_title",
                }
            )
            continue

        scored = sorted(
            (
                (artist_similarity(spotify["performer"], candidate["artist_credit"]), candidate)
                for candidate in candidates
            ),
            key=lambda pair: pair[0],
            reverse=True,
        )
        similarity, candidate = scored[0]
        if len(candidates) > 1 and (
            len(scored) < 2 or similarity - scored[1][0] < 0.15
        ):
            status = "ambiguous_title"
        elif normalize(spotify["performer"]) == normalize(candidate["artist_credit"]):
            status = "matched_same_title_artist"
        elif similarity >= 0.55:
            status = "probable_artist_credit_difference"
        else:
            status = "ambiguous_title"

        audit_rows.append(
            {
                **base,
                "billboard_rank": candidate["chart_position"],
                "billboard_title": candidate["song_title"],
                "billboard_artist": candidate["artist_credit"],
                "artist_similarity": round(similarity, 3),
                "match_status": status,
            }
        )

    summary_rows: list[dict] = []
    for week in sorted(selected_weeks):
        rows = [row for row in audit_rows if row["spotify_chart_date"] == week]
        counts = defaultdict(int)
        for row in rows:
            counts[row["match_status"]] += 1
        accepted = (
            counts["matched_same_title_artist"]
            + counts["probable_artist_credit_difference"]
        )
        summary_rows.append(
            {
                "spotify_chart_date": week,
                "billboard_chart_date": (
                    date.fromisoformat(week) + timedelta(days=2)
                ).isoformat(),
                "spotify_rows": len(rows),
                "matched_same_title_artist": counts["matched_same_title_artist"],
                "probable_artist_credit_difference": counts[
                    "probable_artist_credit_difference"
                ],
                "ambiguous_title": counts["ambiguous_title"],
                "spotify_only_no_billboard_title": counts[
                    "spotify_only_no_billboard_title"
                ],
                "matched_or_probable_rate_among_spotify_top200": (
                    round(accepted / len(rows), 4) if rows else ""
                ),
            }
        )

    write_csv(args.output, OUTPUT_FIELDS, audit_rows)
    write_csv(args.summary_output, SUMMARY_FIELDS, summary_rows)
    print(f"Wrote {len(audit_rows):,} Spotify rows to {args.output}")
    print(f"Wrote {len(summary_rows):,} weekly summaries to {args.summary_output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
