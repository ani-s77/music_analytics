#!/usr/bin/env python3
"""Build a recording-level Spotify/Billboard master table.

Exact normalized title/artist identities may be established anywhere in the two
archives, which preserves sleeper hits whose Billboard and Spotify activity is
years apart. Aligned weekly charts and manually reviewed ``y`` pairs resolve
credit differences. ``d`` and ``n`` candidate pairs are never joined.
After identity is established, the full available history from both sources is
aggregated for each recording.
"""

from __future__ import annotations

import argparse
import csv
import re
import unicodedata
from collections import Counter, defaultdict
from datetime import date, timedelta
from pathlib import Path


MASTER_FIELDS = (
    "master_track_id", "track_title", "artist_credit", "spotify_uris",
    "spotify_uri_count", "spotify_first_week", "spotify_last_week",
    "spotify_chart_weeks", "spotify_peak_rank", "spotify_total_weekly_streams",
    "billboard_first_week", "billboard_last_week", "billboard_chart_weeks",
    "billboard_peak_rank", "billboard_top_40_weeks",
    "billboard_max_top_40_weeks_in_12", "mainstream_success_4_in_12",
    "identity_method",
)

BRIDGE_FIELDS = (
    "master_track_id", "spotify_uri", "spotify_title", "spotify_artist",
    "billboard_title", "billboard_artist", "identity_method",
)


def normalize(value: str) -> str:
    value = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode()
    value = value.casefold().replace("&", " and ")
    return re.sub(r"[^a-z0-9]+", "", value)


def read_csv(path: Path) -> list[dict]:
    with path.open(newline="", encoding="utf-8-sig") as handle:
        return list(csv.DictReader(handle))


def write_csv(path: Path, fields: tuple[str, ...], rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def billboard_key(row: dict) -> tuple[str, str]:
    return normalize(row["song_title"]), normalize(row["artist_credit"])


def max_top40_in_12_weeks(chart_rows: list[dict]) -> int:
    # Multiple accepted Billboard credit variants can point to the same master
    # recording. Count a chart date once so one week cannot inflate the window.
    weeks = sorted({
        date.fromisoformat(row["chart_date"])
        for row in chart_rows
        if int(row["chart_position"]) <= 40
    })
    best = left = 0
    for right, week in enumerate(weeks):
        while week - weeks[left] > timedelta(weeks=11):
            left += 1
        best = max(best, right - left + 1)
    return best


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--spotify", type=Path, default=Path("data/raw/spotify_weekly_us_merged.csv"))
    parser.add_argument("--billboard", type=Path, default=Path("data/processed/billboard_chart_entries.csv"))
    parser.add_argument("--decisions", type=Path, default=Path("data/processed/spotify_billboard_review_cases_completed.csv"))
    parser.add_argument("--output", type=Path, default=Path("data/processed/master_tracks.csv"))
    parser.add_argument("--bridge-output", type=Path, default=Path("data/processed/master_track_source_bridge.csv"))
    args = parser.parse_args()

    spotify = read_csv(args.spotify)
    billboard = read_csv(args.billboard)
    decisions = read_csv(args.decisions)

    billboard_by_week: dict[str, list[dict]] = defaultdict(list)
    billboard_history: dict[tuple[str, str], list[dict]] = defaultdict(list)
    billboard_labels: dict[tuple[str, str], Counter] = defaultdict(Counter)
    for row in billboard:
        billboard_by_week[row["chart_date"]].append(row)
        key = billboard_key(row)
        billboard_history[key].append(row)
        billboard_labels[key][(row["song_title"], row["artist_credit"])] += 1

    approved: dict[str, set[tuple[str, str]]] = defaultdict(set)
    rejected: dict[str, set[tuple[str, str]]] = defaultdict(set)
    reviewed_method: dict[tuple[str, tuple[str, str]], str] = {}
    for row in decisions:
        key = (normalize(row["billboard_title"]), normalize(row["billboard_artist"]))
        decision = row["review_decision"].strip().lower()
        if decision == "y":
            approved[row["spotify_uri"]].add(key)
            reviewed_method[(row["spotify_uri"], key)] = "reviewed_y"
        elif decision in {"d", "n"}:
            rejected[row["spotify_uri"]].add(key)

    spotify_all_history: dict[str, list[dict]] = defaultdict(list)
    spotify_all_labels: dict[str, Counter] = defaultdict(Counter)
    for row in spotify:
        uri = row["spotify_uri"]
        spotify_all_history[uri].append(row)
        spotify_all_labels[uri][(row["song"], row["performer"])] += 1

    # One URI may match one or more equivalent Billboard credit variants.
    links: dict[str, set[tuple[str, str]]] = defaultdict(set)
    methods: dict[tuple[str, tuple[str, str]], set[str]] = defaultdict(set)

    # Exact identities are safe across different eras. This is essential for
    # sleeper hits whose Billboard run predates their Spotify resurgence.
    for uri, labels in spotify_all_labels.items():
        for (title, artist), _ in labels.items():
            key = (normalize(title), normalize(artist))
            if key in billboard_history and key not in rejected.get(uri, set()):
                links[uri].add(key)
                methods[(uri, key)].add("exact_title_artist_global")

    # Human-approved credit/title variants also establish a global identity.
    for uri, keys in approved.items():
        for key in keys:
            if key in billboard_history and key not in rejected.get(uri, set()):
                links[uri].add(key)
                methods[(uri, key)].add(reviewed_method[(uri, key)])

    for row in spotify:
        billboard_date = (date.fromisoformat(row["chart_date"]) + timedelta(days=2)).isoformat()
        weekly = billboard_by_week.get(billboard_date, [])
        if not weekly:
            continue
        uri = row["spotify_uri"]
        spotify_title = normalize(row["song"])
        spotify_artist = normalize(row["performer"])
        for candidate in weekly:
            key = billboard_key(candidate)
            if key in rejected.get(uri, set()):
                continue
            method = None
            if key in approved.get(uri, set()):
                method = reviewed_method[(uri, key)]
            elif spotify_title == key[0] and spotify_artist == key[1]:
                method = "exact_title_artist"
            if method:
                links[uri].add(key)
                methods[(uri, key)].add(method)

    spotify_history = {uri: spotify_all_history[uri] for uri in links}
    spotify_labels = {uri: spotify_all_labels[uri] for uri in links}

    # Connected components combine multiple Spotify URIs/credit variants only
    # when the accepted links show they represent the same recording.
    adjacency: dict[tuple[str, object], set[tuple[str, object]]] = defaultdict(set)
    for uri, keys in links.items():
        u_node = ("s", uri)
        for key in keys:
            b_node = ("b", key)
            adjacency[u_node].add(b_node)
            adjacency[b_node].add(u_node)

    components = []
    seen = set()
    for node in adjacency:
        if node in seen:
            continue
        stack, nodes = [node], set()
        while stack:
            current = stack.pop()
            if current in nodes:
                continue
            nodes.add(current)
            stack.extend(adjacency[current] - nodes)
        seen.update(nodes)
        components.append(nodes)

    sortable = []
    for nodes in components:
        uris = sorted(value for kind, value in nodes if kind == "s")
        bkeys = sorted(value for kind, value in nodes if kind == "b")
        labels = Counter()
        for key in bkeys:
            labels.update(billboard_labels[key])
        title, artist = labels.most_common(1)[0][0]
        sortable.append((normalize(title), normalize(artist), title, artist, uris, bkeys))
    sortable.sort()

    master_rows, bridge_rows = [], []
    for index, (_, _, title, artist, uris, bkeys) in enumerate(sortable, 1):
        master_id = f"track_{index:05d}"
        sp_rows = [row for uri in uris for row in spotify_history[uri]]
        bb_rows = [row for key in bkeys for row in billboard_history[key]]
        top40_window = max_top40_in_12_weeks(bb_rows)
        component_methods = sorted({
            method
            for uri in uris for key in bkeys
            for method in methods.get((uri, key), set())
        })
        master_rows.append({
            "master_track_id": master_id,
            "track_title": title,
            "artist_credit": artist,
            "spotify_uris": "|".join(uris),
            "spotify_uri_count": len(uris),
            "spotify_first_week": min(r["chart_date"] for r in sp_rows),
            "spotify_last_week": max(r["chart_date"] for r in sp_rows),
            "spotify_chart_weeks": len({r["chart_date"] for r in sp_rows}),
            "spotify_peak_rank": min(int(r["chart_position"]) for r in sp_rows),
            "spotify_total_weekly_streams": sum(int(r["streams"]) for r in sp_rows),
            "billboard_first_week": min(r["chart_date"] for r in bb_rows),
            "billboard_last_week": max(r["chart_date"] for r in bb_rows),
            "billboard_chart_weeks": len({r["chart_date"] for r in bb_rows}),
            "billboard_peak_rank": min(int(r["chart_position"]) for r in bb_rows),
            "billboard_top_40_weeks": len({r["chart_date"] for r in bb_rows if int(r["chart_position"]) <= 40}),
            "billboard_max_top_40_weeks_in_12": top40_window,
            "mainstream_success_4_in_12": "true" if top40_window >= 4 else "false",
            "identity_method": "|".join(component_methods),
        })
        for uri in uris:
            sp_title, sp_artist = spotify_labels[uri].most_common(1)[0][0]
            for key in sorted(links[uri] & set(bkeys)):
                bb_title, bb_artist = billboard_labels[key].most_common(1)[0][0]
                bridge_rows.append({
                    "master_track_id": master_id,
                    "spotify_uri": uri,
                    "spotify_title": sp_title,
                    "spotify_artist": sp_artist,
                    "billboard_title": bb_title,
                    "billboard_artist": bb_artist,
                    "identity_method": "|".join(sorted(methods[(uri, key)])),
                })

    write_csv(args.output, MASTER_FIELDS, master_rows)
    write_csv(args.bridge_output, BRIDGE_FIELDS, bridge_rows)
    print(f"Master recordings written: {len(master_rows):,} -> {args.output}")
    print(f"Source identity links written: {len(bridge_rows):,} -> {args.bridge_output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
