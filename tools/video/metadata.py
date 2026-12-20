#!/usr/bin/env python3
"""
AIMTV video metadata.

Generates the title, description, tags and hashtags for each song video.

A note on expectations, carried over from the earlier work: tags barely move
YouTube discovery. What this buys is consistency and correctness — every upload
inside YouTube's field limits, with the links, credits and lyrics actually filled
in, every time, with no human effort. The things that genuinely drive views are
the thumbnail, the title and retention; those are handled elsewhere.

Putting the full lyrics in the description is deliberate: it is the one place
where text genuinely helps a lyric video, because people search for lines.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

WORK = Path("/home/claude/work")

# YouTube's documented field limits.
TITLE_MAX = 100
DESC_MAX = 5000
TAGS_TOTAL_MAX = 500
HASHTAG_MAX = 15

CHANNEL = "AIMTV"
SITE = "https://aimtv.pages.dev"
LIVE = "https://www.youtube.com/@AIMTVasia/live"
HANDLE = "@AIMTVasia"

LORE = (
    "AIMTV broadcasts around the clock from Bombai, Hindia, 2041 — satire, news, "
    "teleshopping and new music, from a future that remembers us."
)


def strip_invalid(text: str) -> str:
    """YouTube rejects < and > in titles and descriptions."""
    return re.sub(r"[<>]", "", str(text)).strip()


def hard_truncate(text: str, limit: int) -> str:
    """Titles must not break on a word boundary.

    'Artist - Title' has its only spaces around the separator, so word-boundary
    truncation throws away the song name and leaves just the artist. Learned the
    hard way last time.
    """
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def to_hashtag(text: str) -> str | None:
    cleaned = re.sub(r"[^A-Za-z0-9 ]", "", str(text)).split()
    if not cleaned:
        return None
    word = cleaned[0].lower() + "".join(w.capitalize() for w in cleaned[1:])
    return None if not word or word[0].isdigit() else "#" + word


def build_title(song: dict, kind: str = "lyrics") -> str:
    suffix = {"lyrics": " (Lyrics)", "visualizer": " (Visualizer)", "audio": " (Official Audio)"}[kind]
    artist, title = strip_invalid(song["ar"]), strip_invalid(song["t"])
    full = f"{artist} – {title}{suffix} | {CHANNEL}"
    if len(full) <= TITLE_MAX:
        return full
    # Shed the least important parts first: channel tag, then the suffix.
    shorter = f"{artist} – {title}{suffix}"
    if len(shorter) <= TITLE_MAX:
        return shorter
    plain = f"{artist} – {title}"
    return plain if len(plain) <= TITLE_MAX else hard_truncate(plain, TITLE_MAX)


def build_tags(song: dict) -> list[str]:
    raw = [
        song["ar"], song["t"], f"{song['ar']} {song['t']}",
        *[g.strip() for g in str(song.get("s", "")).replace(",", " ,").split(",") if g.strip()],
        "AIMTV", "AI music", "lyric video", "AI generated music", "Bombai 2041",
    ]
    tags, seen, budget = [], set(), TAGS_TOTAL_MAX
    for value in raw:
        tag = strip_invalid(value).lower()
        if not tag or tag in seen:
            continue
        if len(tag) + 1 > budget:
            continue
        seen.add(tag)
        tags.append(tag)
        budget -= len(tag) + 1
    return tags


def build_hashtags(song: dict) -> list[str]:
    out, seen = [], set()
    for value in [CHANNEL, song["ar"], str(song.get("s", "")).split(",")[0], "aiMusic", "lyrics"]:
        tag = to_hashtag(value)
        if tag and tag.lower() not in seen:
            seen.add(tag.lower())
            out.append(tag)
    return out[:HASHTAG_MAX]


def format_lyrics(song: dict, limit: int) -> str:
    """Lyrics as plain lines, trimmed to fit the remaining description budget."""
    lines, last = [], None
    for entry in song["lyrics"]:
        text = str(entry[2]).strip()
        if text and text != last:      # the aligner repeats held lines
            lines.append(text)
            last = text
    body, total = [], 0
    for line in lines:
        if total + len(line) + 1 > limit:
            body.append("…")
            break
        body.append(line)
        total += len(line) + 1
    return "\n".join(body)


def build_description(song: dict) -> str:
    head = [
        f"{strip_invalid(song['t'])} — {strip_invalid(song['ar'])}",
        LORE,
        f"Genre: {strip_invalid(song.get('s',''))}\nRuntime: {song['d']}",
        f"Watch AIMTV live, 24/7: {LIVE}\nThe channel: {SITE}",
    ]
    tail = [
        f"All music on AIMTV is original and AI-produced for the channel.\n© {CHANNEL}. All rights reserved.",
        f"Subscribe for new releases: {HANDLE}",
        " ".join(build_hashtags(song)),
    ]
    fixed = "\n\n".join(head) + "\n\n" + "\n\n".join(tail)
    room = DESC_MAX - len(fixed) - len("\n\nLYRICS\n\n") - 40
    lyrics = format_lyrics(song, room) if song["lyrics"] else ""
    middle = f"\n\nLYRICS\n\n{lyrics}" if lyrics else ""
    full = "\n\n".join(head) + middle + "\n\n" + "\n\n".join(tail)
    return full[:DESC_MAX]


def validate(meta: dict) -> list[str]:
    problems = []
    if len(meta["title"]) > TITLE_MAX:
        problems.append(f"title {len(meta['title'])} > {TITLE_MAX}")
    if len(meta["description"]) > DESC_MAX:
        problems.append(f"description {len(meta['description'])} > {DESC_MAX}")
    if re.search(r"[<>]", meta["title"] + meta["description"]):
        problems.append("contains < or >")
    chars = sum(len(t) + 1 for t in meta["tags"])
    if chars > TAGS_TOTAL_MAX:
        problems.append(f"tags {chars} > {TAGS_TOTAL_MAX}")
    if len(meta["hashtags"]) > HASHTAG_MAX:
        problems.append(f"{len(meta['hashtags'])} hashtags > {HASHTAG_MAX}")
    return problems


def main() -> None:
    songs = json.load(open(WORK / "songs.json", encoding="utf-8"))
    out, bad = [], 0
    for song in songs:
        kind = "lyrics" if song["nlines"] else "visualizer"
        meta = {
            "key": song["k"],
            "kind": kind,
            "title": build_title(song, kind),
            "description": build_description(song),
            "tags": build_tags(song),
            "hashtags": build_hashtags(song),
            "categoryId": "10",          # Music
            "privacyStatus": "private",  # never public without a decision
        }
        problems = validate(meta)
        if problems:
            bad += 1
            print(f"  !! {song['t']}: {'; '.join(problems)}")
        out.append(meta)

    json.dump(out, open(WORK / "metadata.json", "w"), ensure_ascii=False, indent=1)
    print(f"{len(out)} videos; {bad} with problems")
    print(f"title length: max {max(len(m['title']) for m in out)}")
    print(f"description length: max {max(len(m['description']) for m in out)}")
    print("\n--- sample ---")
    s = out[17]
    print("TITLE:", s["title"])
    print("TAGS :", ", ".join(s["tags"])[:160])
    print("HASH :", " ".join(s["hashtags"]))
    print("DESC :\n" + s["description"][:620] + "\n…")


if __name__ == "__main__":
    main()
