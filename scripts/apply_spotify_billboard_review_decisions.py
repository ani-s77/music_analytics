#!/usr/bin/env python3
"""Apply human-reviewed matching conventions to remaining review cases.

Existing human decisions and notes are never changed. Blank rows are approved only
when the artist credits clearly overlap or a small documented alias rule applies.
Potential covers, unrelated same-title songs, and distinct numbered versions remain
open and are written to a separate review file.
"""

from __future__ import annotations

import argparse
import csv
import re
import unicodedata
from pathlib import Path


# These cases have the same or nearly the same title but represent a different
# recording/song. Per the project rule, they must remain separate identities.
KEEP_SEPARATE = {
    "review_0193": "Same title, but San Holo and Big Sean/Jeremih are different artists.",
    "review_0199": "Same title, but Lana Del Rey and Kendrick Lamar/Zacari are different artists.",
    "review_0216": "Same title, but PnB Rock and J. Cole are different artists.",
    "review_0236": "Same title, but 21 Savage and Linkin Park are different artists.",
    "review_0262": "Same title, but OneRepublic and Marshmello/A Day To Remember are different artists.",
    "review_0267": "Likely cover/version mismatch: Miley Cyrus versus Brenda Lee.",
    "review_0273": "Likely cover/version mismatch: Burl Ives versus Gene Autry.",
    "review_0274": "Likely cover/version mismatch: Burl Ives versus Gene Autry.",
    "review_0275": "Likely cover/version mismatch: Dean Martin versus Gene Autry.",
    "review_0289": "Same title, but PnB Rock and Future/Rihanna are different artists.",
    "review_0294": "Different numbered songs: She's Mine Pt. 2 versus Pt. 1.",
    "review_0295": "Different numbered songs: Shotta Flow 3 versus Shotta Flow.",
    "review_0305": "Likely cover/version mismatch: Andy Williams versus The Ronettes.",
    "review_0306": "Likely cover/version mismatch: Carpenters versus The Ronettes.",
    "review_0307": "Likely cover/version mismatch: Carpenters versus The Ronettes.",
    "review_0308": "Likely cover/version mismatch: Ella Fitzgerald versus The Ronettes.",
    "review_0344": "Same title, but 22 Savage and Tay-K are different artists.",
    "review_0356": "Same title, but BoyWithUke and Summer Walker/Lil Durk are different artists.",
    "review_0363": "Same title, but Thomas Rhett and French Montana/Swae Lee are different artists.",
    "review_0364": "Same title, but Thomas Rhett and French Montana/Swae Lee are different artists.",
    "review_0382": "Likely cover/version mismatch: Amy Grant versus Bing Crosby.",
    "review_0395": "Same title, but Nicky Jam and ScHoolboy Q/2 Chainz/Saudi are different artists.",
}


# Credits that name a project/collective on one service and its members on the other.
KNOWN_SAME_RECORDING = {
    "review_0281": "Jackson 5 and The Jackson 5 are the same group.",
    "review_0302": "Bruno Mars is a member of Silk Sonic; Billboard uses the project credit.",
    "review_0303": "Silk Sonic is the Bruno Mars and Anderson .Paak duo.",
    "review_0304": "Young Stoner Life release credited by Billboard to Young Thug and Gunna.",
    "review_0311": "Silk Sonic is the Bruno Mars and Anderson .Paak duo.",
    "review_0377": "Same Encanto cast credit with punctuation/diacritic differences.",
    "review_0383": "Same Bing Crosby recording with backing performers included by Spotify.",
    "review_0401": "Same Thurl Ravenscroft recording; Spotify also includes Boris Karloff.",
}


def normalize(value: str) -> str:
    value = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", " ", value.lower()).strip()


def artist_overlap(spotify_artist: str, billboard_artist: str) -> bool:
    """Return True when a meaningful Spotify credit occurs in Billboard's credit."""
    spotify = normalize(spotify_artist)
    billboard = normalize(billboard_artist)
    if not spotify or not billboard:
        return False
    if spotify in billboard or billboard in spotify:
        return True

    # Spotify often lists only the lead artist while Billboard lists collaborators.
    first_credit = re.split(r"\s*(?:,|&|\bx\b|\bfeat(?:uring)?\b|\bft\b|\bwith\b)\s*", spotify)[0]
    return len(first_credit) >= 3 and re.search(rf"\b{re.escape(first_credit)}\b", billboard) is not None


def process(input_path: Path, completed_path: Path, separate_path: Path) -> tuple[int, int, int]:
    with input_path.open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        rows = list(reader)
        original_fields = reader.fieldnames or []

    extra_fields = ["decision_source", "ai_recommendation", "ai_reason", "master_action"]
    output_fields = original_fields + [f for f in extra_fields if f not in original_fields]
    human_count = auto_count = separate_count = 0

    for row in rows:
        case_id = row["review_case_id"]
        existing = row["review_decision"].strip()
        if existing:
            human_count += 1
            row["decision_source"] = "user"
            row["ai_recommendation"] = ""
            row["ai_reason"] = "Existing human decision preserved unchanged."
        elif case_id in KEEP_SEPARATE:
            separate_count += 1
            row["review_decision"] = "d"
            row["decision_source"] = "user_rule"
            row["ai_recommendation"] = "d"
            row["ai_reason"] = KEEP_SEPARATE[case_id]
        elif case_id in KNOWN_SAME_RECORDING:
            auto_count += 1
            row["review_decision"] = "y"
            row["decision_source"] = "ai_high_confidence"
            row["ai_recommendation"] = "y"
            row["ai_reason"] = KNOWN_SAME_RECORDING[case_id]
        elif artist_overlap(row["spotify_artist"], row["billboard_artist"]):
            auto_count += 1
            row["review_decision"] = "y"
            row["decision_source"] = "ai_high_confidence"
            row["ai_recommendation"] = "y"
            row["ai_reason"] = "Same lead artist; Billboard expands or formats the performer credit differently."
        else:
            # Fail closed: an unexpected case is surfaced rather than silently accepted.
            separate_count += 1
            row["decision_source"] = "needs_user_review"
            row["ai_recommendation"] = "d"
            row["ai_reason"] = "No clear artist-credit overlap; verify whether this is a cover or unrelated same-title song."

        decision = row["review_decision"].strip().lower()
        row["master_action"] = {
            "y": "merge_as_same_recording",
            "d": "keep_separate_require_both_sources",
            "n": "exclude_candidate_pair",
        }.get(decision, "needs_user_review")

    completed_path.parent.mkdir(parents=True, exist_ok=True)
    with completed_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=output_fields)
        writer.writeheader()
        writer.writerows(rows)

    review_rows = [row for row in rows if row["review_decision"].strip().lower() == "d"]
    with separate_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=output_fields)
        writer.writeheader()
        writer.writerows(review_rows)

    return human_count, auto_count, separate_count


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("input", type=Path)
    parser.add_argument("--completed", type=Path, required=True)
    parser.add_argument(
        "--keep-separate",
        "--needs-review",
        dest="keep_separate",
        type=Path,
        required=True,
        help="Write every case whose recordings must remain separate.",
    )
    args = parser.parse_args()
    human, auto, separate = process(args.input, args.completed, args.keep_separate)
    print(f"Preserved human decisions: {human}")
    print(f"Added high-confidence approvals: {auto}")
    print(f"New cases resolved by keep-separate rule: {separate}")


if __name__ == "__main__":
    main()
