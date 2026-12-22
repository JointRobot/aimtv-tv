#!/usr/bin/env python3
"""
AIMTV album / playlist definitions and cover art.

Albums are assigned by explicit song key, not by keyword guessing — the catalogue
is small enough that a wrong auto-match costs more than it saves, and Karthik
named most of these groupings himself.

A song may sit in more than one playlist (a Hindi devotional track belongs in
both Hindi and Devotional), which is how YouTube playlists work anyway.
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

WORK = Path("/home/claude/work")
REPO = Path("/home/claude/aimtv")
OUT = WORK / "albums"

# title -> (album keys)
ASSIGN = {
    # Love and Technology — apps, platforms, devices
    "Midnight Tabs": ["tech"],
    "Swipe Into Love": ["tech"],
    "LinkedIn to You": ["tech"],
    "Tender on Tinder": ["tech"],
    "Bee Sting Right Now": ["tech"],
    "Headset Halo": ["tech"],
    "Skip My Heart": ["tech"],
    "Love Is Facebook's Fault": ["tech"],
    "Love Is Facebook’s Fault": ["tech"],

    # Leaf and Let Leaf — the Dhuan Dada / Hara Bhara material
    "Greenest Side": ["leaf"],
    "Smoke and Peace": ["leaf"],
    "Green Crown": ["leaf"],
    "Smoke Circle Verdict": ["leaf"],

    # 69 — relationships
    "Contemporary Or Temporary": ["69"],
    "Good Back": ["69"],
    "Anamika's Number": ["69"],
    "Anamika’s Number": ["69"],
    "Heartless": ["69"],
    "Half of me": ["69"],
    "second hand lovers": ["69"],
    "second hand bachelor": ["69"],
    "boots by the door": ["69"],
    "Better way": ["69"],

    # Old Guards — the outsider / generational-defiance cluster
    "Boomer Back": ["guards"],
    "Firmware Anthem": ["guards"],
    "Crooked Van Days": ["guards"],
    "She Dog": ["guards"],
    "beast battle brains": ["guards"],

    # Language
    "Naamardon Ki Baat": ["hindi"],
    "Sita Ki Kahani": ["hindi", "devotional"],
    "சென்னை நம்ம ஊர்": ["tamil"],
}

ALBUMS = {
    "tech": dict(title="LOVE AND\nTECHNOLOGY", sub="swipes, feeds and firmware",
                 plate="studio_window", hue=205, accent=(90, 200, 255)),
    "leaf": dict(title="LEAF AND\nLET LEAF", sub="smoke, slow and green",
                 plate="chai_stall", hue=110, accent=(120, 230, 130)),
    "69": dict(title="69", sub="love, and the wreckage of it",
               plate="chawl_night", hue=340, accent=(255, 90, 150)),
    "guards": dict(title="OLD\nGUARDS", sub="wait your turn, they said",
                   plate="street_faking", hue=28, accent=(255, 160, 60)),
    "hindi": dict(title="HINDI", sub="AIMTV ke gaane",
                  plate="market", hue=45, accent=(255, 200, 70)),
    "devotional": dict(title="KATHA", sub="devotional and mythological",
                       plate="skyline", hue=15, accent=(255, 120, 60)),
    "regional": dict(title="REGIONAL", sub="சென்னை முதல் பம்பாய் வரை",
                     plate="street_crossing", hue=280, accent=(200, 130, 255)),
    "score": dict(title="SCORE", sub="no words, just the machine",
                  plate="skyline", hue=150, accent=(120, 255, 190)),
}

SIZE = 1400
# Fonts that carry Indic scripts, used only where the text needs them.
INDIC = "FreeSerif"
DISPLAY = "Anton"


def is_latin(text: str) -> bool:
    return all(ord(c) < 0x250 or c in "\u2018\u2019\u201c\u201d\u2013\u2014\u2026\n" for c in text)


def cover(key: str, spec: dict, count: int, dest: Path) -> None:
    """Build one cover with FFmpeg, in the album's own video style."""
    import render_v2 as R
    style = R.STYLES[R.ALBUM_STYLE.get(key, "SLAB")]
    face = style["font"]

    plate = REPO / "site" / "plates" / f"{spec['plate']}.jpg"
    r, g, b = spec["accent"]
    title_font = face if is_latin(spec["title"]) else INDIC
    sub_font = face if is_latin(spec["sub"]) else INDIC
    ink = "&H00%02X%02X%02X" % tuple(reversed(style["ink"]))
    light = (style["compose"] == "flat"
             and sum(int(style["ground"][2:][i:i+2], 16) for i in (0, 2, 4)) > 330)
    sub_col = ink if light else "&H00%02X%02X%02X" % (b, g, r)

    # Fit the title rather than guessing a size: "LOVE AND TECHNOLOGY" and
    # "69" cannot share one number, and a hand-tuned constant per album is a
    # thing that rots the moment an album is renamed.
    import autofit
    lines, big = autofit.fit(spec["title"].replace("\n", " "), title_font,
                             SIZE * 0.86, SIZE * 0.42,
                             int(SIZE * 0.44), max_lines=2)
    # Border and shadow depend on the fitted size, so they are settled here.
    t_bord = 0 if light else max(3, big // 30)
    t_shad = 0 if light else max(4, big // 18)

    # Letter-spacing destroys Indic shaping (the marks detach and libass draws
    # dotted-circle placeholders), so it is applied only to Latin text.
    t_sp = int(big * 0.02) if is_latin(spec["title"]) else 0
    s_sp = int(SIZE * 0.003) if is_latin(spec["sub"]) else 0

    ass = WORK / f"_cov_{key}.ass"
    events = []
    # Title block, stacked and tight.
    y0 = int(SIZE * (0.42 if len(lines) > 1 else 0.46))
    for n, line in enumerate(lines):
        events.append(
            f"Dialogue: 1,0:00:00.00,0:00:05.00,T,,0,0,0,,"
            f"{{\\an5\\pos({SIZE//2},{y0 + n*int(big*1.02)})}}{line}"
        )
    events.append(
        f"Dialogue: 0,0:00:00.00,0:00:05.00,S,,0,0,0,,"
        f"{{\\an5\\pos({SIZE//2},{min(y0 + len(lines)*int(big*1.02) + int(SIZE*0.055), int(SIZE*0.78))})}}{spec['sub']}"
    )
    # Station bar and track count.
    events.append(
        f"Dialogue: 0,0:00:00.00,0:00:05.00,M,,0,0,0,,"
        f"{{\\an5\\pos({SIZE//2},{int(SIZE*0.13)})}}A I M T V"
    )
    events.append(
        f"Dialogue: 0,0:00:00.00,0:00:05.00,M,,0,0,0,,"
        f"{{\\an5\\pos({SIZE//2},{int(SIZE*0.91)})}}{count} TRACK{"S" if count != 1 else ""}"
    )

    ass.write_text(f"""[Script Info]
ScriptType: v4.00+
PlayResX: {SIZE}
PlayResY: {SIZE}
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: T,{title_font},{big},{ink},{ink},&H40000000,&H90000000,0,0,0,0,100,100,{t_sp},0,1,{t_bord},{t_shad},5,60,60,0,1
Style: S,{sub_font},{int(SIZE*0.040)},{sub_col},&H00FFFFFF,&H50000000,&H80000000,0,0,0,0,100,100,{s_sp},0,1,{0 if light else 2},{0 if light else 3},5,60,60,0,1
Style: M,{face if is_latin('A') else DISPLAY},{int(SIZE*0.022)},&H60FFFFFF,&H60FFFFFF,&H40000000,&H60000000,0,0,0,0,100,100,{int(SIZE*0.010)},0,1,2,2,5,60,60,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
""" + "\n".join(events) + "\n", encoding="utf-8")

    if style["compose"] == "flat":
        subprocess.run([
            "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
            "-f", "lavfi", "-i", f"color=c={style['ground']}:s={SIZE}x{SIZE}",
            "-vf", f"noise=alls={max(4, style.get('grain', 6))}:allf=t+u,"
                   f"ass='{ass}'",
            "-frames:v", "1", str(dest),
        ], check=True, capture_output=True)
        return

    vf = (
        f"scale={SIZE*2}:{SIZE*2}:force_original_aspect_ratio=increase,"
        f"crop={SIZE*2}:{SIZE*2},scale={SIZE}:{SIZE},"
        f"gblur=sigma={SIZE*0.006:.1f},"
        f"eq=brightness=-0.26:saturation=0.35:contrast=1.25,"
        # Duotone wash toward the album accent, then a vignette for weight.
        f"colorchannelmixer="
        f"rr={r/255*0.75:.3f}:rg={r/255*0.45:.3f}:rb={r/255*0.25:.3f}:"
        f"gr={g/255*0.70:.3f}:gg={g/255*0.45:.3f}:gb={g/255*0.25:.3f}:"
        f"br={b/255*0.70:.3f}:bg={b/255*0.45:.3f}:bb={b/255*0.30:.3f},"
        f"vignette=angle=PI/4.2,"
        f"noise=alls=9:allf=t+u,"
        f"ass='{ass}'"
    )
    subprocess.run([
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
        "-i", str(plate), "-vf", vf, "-frames:v", "1", str(dest),
    ], check=True, capture_output=True)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    songs = json.load(open(WORK / "songs.json", encoding="utf-8"))

    members: dict[str, list[str]] = {k: [] for k in ALBUMS}
    unplaced = []
    for s in songs:
        keys = ASSIGN.get(s["t"])
        if not keys:
            unplaced.append(s["t"])
            continue
        for k in keys:
            members[k].append(s["t"])

    for key, spec in ALBUMS.items():
        dest = OUT / f"{key}.jpg"
        cover(key, spec, len(members[key]), dest)
        flat = spec["title"].replace("\n", " ")
        print(f"{flat:<22} {len(members[key]):>2} tracks  -> {dest.name}")
        for t in members[key]:
            print(f"      · {t}")

    if unplaced:
        print(f"\nUNPLACED ({len(unplaced)}): {', '.join(unplaced)}")
    total = sum(len(v) for v in members.values())
    print(f"\n{total} placements across {len(ALBUMS)} albums "
          f"({len(songs)} songs; some appear in two)")
    json.dump(members, open(WORK / "albums.json", "w"), ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
