#!/usr/bin/env python3
"""
Vertical Shorts cut from the hook of each track.

Deliberately a different texture from the lyric videos: those are type on a
plate, these are type over an audio-driven vectorscope. A viewer who sees both
should feel they belong to one channel without feeling they watched the same
video twice -- and the Short exists to send them to the full one.

The window is chosen around the hook: the most-repeated line in the song. That
is the part a listener already half-remembers, so it is the part worth putting
in front of a stranger.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import autofit
import render_v2 as R

W, H = 1080, 1920
MAX_SECS = 58          # keep clear of the 60s boundary
OUT = R.WORK / "shorts"

# Vertical beats: the frame is tall, so lines stack rather than scatter.
BEATS = [
    (5, 0.50, 0.46, 0.92, 1.00),
    (5, 0.50, 0.38, 0.88, 0.92),
    (5, 0.50, 0.55, 0.88, 0.92),
    (5, 0.50, 0.46, 0.94, 1.12),
]


def hook_window(song: dict) -> tuple[float, float, str]:
    """Find the hook and a window around it that fits inside MAX_SECS."""
    lyrics = [l for l in song["lyrics"] if str(l[2]).strip()]
    if not lyrics:
        return 0.0, min(MAX_SECS, song["secs"]), ""
    counts = Counter(str(l[2]).strip() for l in lyrics)
    hook, n = counts.most_common(1)[0]
    if n < 2:
        # No repeated line: take the loudest-looking middle instead of the top.
        start_i = len(lyrics) // 3
    else:
        start_i = next(i for i, l in enumerate(lyrics) if str(l[2]).strip() == hook)

    # Back up a line or two so the hook lands a beat in, not on frame one.
    start_i = max(0, start_i - 1)
    start = max(0.0, float(lyrics[start_i][0]) - 0.6)
    end = start
    for l in lyrics[start_i:]:
        if float(l[1]) - start > MAX_SECS:
            break
        end = float(l[1])
    if end - start < 12:
        end = min(song["secs"], start + MAX_SECS)
    return start, min(end + 0.8, song["secs"]), hook


def build_ass(song: dict, start: float, end: float, dest: Path) -> int:
    latin = R.is_latin(song["t"] + "".join(str(l[2]) for l in song["lyrics"][:40]))
    font = "Anton" if latin else "FreeSerif"
    accent = R.hue_rgb(song["hue"], sat=0.55, val=1.0)
    head = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: L,{font},80,{R.ass_colour((245,245,245))},{R.ass_colour(accent)},{R.ass_colour((0,0,0),25)},{R.ass_colour((0,0,0),60)},0,0,0,0,100,100,0,0,1,0,3,5,30,30,30,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    ev = []
    inside = [l for l in song["lyrics"]
              if str(l[2]).strip() and float(l[1]) > start and float(l[0]) < end]
    for i, l in enumerate(inside):
        s0 = max(0.0, float(l[0]) - start)
        s1 = max(s0 + 0.4, min(float(l[1]) - start, end - start))
        nxt = inside[i + 1] if i + 1 < len(inside) else None
        hold = (float(nxt[0]) - start - 0.05) if nxt else (end - start)
        shown = max(s1, min(hold, s1 + 2.0))

        an, fx, fy, wfrac, mult = BEATS[R.h32(song["k"], i) % len(BEATS)]
        text = R.ass_escape(str(l[2]))
        lines, size = autofit.fit(text, font, W * wfrac, H * 0.34,
                                  int(H * 0.115 * mult), max_lines=3)
        blk_h = len(lines) * size
        y = int(min(max(H * fy, blk_h / 2 + H * 0.06), H - blk_h / 2 - H * 0.06))
        ev.append(f"Dialogue: 1,{R.ass_time(s0)},{R.ass_time(shown)},L,,0,0,0,,"
                  f"{{\\an{an}\\pos({W//2},{y})\\fs{size}\\fad(140,160)"
                  f"\\fscx88\\fscy88\\t(0,150,\\fscx100\\fscy100)}}"
                  f"{autofit.ass_block(lines)}")

    # Standing credit: the Short's whole job is to point at the full video.
    ev.append(f"Dialogue: 0,0:00:00.00,{R.ass_time(end - start)},L,,0,0,0,,"
              f"{{\\an2\\pos({W//2},{int(H*0.94)})\\fs{int(H*0.022)}\\fsp6"
              f"\\alpha&H40&}}{R.ass_escape(song['ar']).upper()}  \u00b7  "
              f"FULL VIDEO ON AIMTV")
    dest.write_text(head + "\n".join(ev) + "\n", encoding="utf-8")
    return len(ev)


def render(song: dict, preset: str, crf: int) -> Path:
    OUT.mkdir(parents=True, exist_ok=True)
    start, end, hook = hook_window(song)
    dur = end - start
    dest = OUT / f"{R.slug_of(song)}-short.mp4"
    audio = R.REPO / "site" / "music" / f"{song['k']}.mp3"
    if not audio.is_file():
        raise SystemExit(f"audio missing: {audio}")

    ass_path = R.WORK / f"short_{song['k']}.ass"
    n = build_ass(song, start, end, ass_path)
    r_, g_, b_ = R.hue_rgb(song["hue"], sat=0.62, val=1.0)

    chains = [
        # d= is mandatory: a color source without it never ends, and because it
        # is the overlay base the whole graph never ends either. The -t on the
        # audio input does not bound a filter-graph source.
        f"color=c=0x0B0B0D:s={W}x{H}:r=30:d={dur:.2f}[bg]",
        # Full-frame, not a centred square: a square scope leaves hard visible
        # edges against the background. Stretching the Lissajous vertically
        # fills the tall frame and the distortion reads as intentional.
        # Trails fade much faster here than in the 720p landscape version --
        # the same sample density in a narrower frame blows out to white.
        f"[0:a]avectorscope=s={W}x{H}:rate=30:zoom=2.4:draw=line:scale=cbrt:"
        f"rc={r_}:gc={g_}:bc={b_}:rf=22:gf=22:bf=22,"
        f"eq=saturation=1.6:contrast=1.1,format=rgba,"
        f"colorchannelmixer=aa=0.60[vs]",
        f"[0:a]avectorscope=s={W}x{H}:rate=30:zoom=2.4:draw=line:scale=cbrt:"
        f"rc={r_}:gc={g_}:bc={b_}:rf=10:gf=10:bf=10,"
        f"gblur=sigma=34,format=rgba,colorchannelmixer=aa=0.32[gl]",
        f"[bg][gl]overlay=0:0[b1]",
        f"[b1][vs]overlay=0:0,vignette=PI/4[b2]",
        f"[b2]ass='{ass_path}',format=yuv420p,"
        f"fade=t=in:st=0:d=0.5,fade=t=out:st={max(0,dur-0.8):.2f}:d=0.8[v]",
    ]
    args = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
            "-ss", f"{start:.2f}", "-t", f"{dur:.2f}", "-i", str(audio),
            "-filter_complex", ";".join(chains), "-map", "[v]", "-map", "0:a",
            "-c:v", "libx264", "-preset", preset, "-crf", str(crf),
            "-pix_fmt", "yuv420p", "-r", "30", "-g", "60",
            "-maxrate", "7M", "-bufsize", "14M",
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
            "-movflags", "+faststart",
            # Belt and braces: bound the OUTPUT too, so no filter can run away.
            "-t", f"{dur:.2f}",
            "-metadata", f"title={song['t']}", str(dest)]
    print(f"  short  {song['t'][:28]:30} {start:5.0f}s +{dur:4.0f}s  "
          f"{n:2} cues  hook: {hook[:30]}", flush=True)
    r = subprocess.run(args, capture_output=True, text=True)
    if r.returncode != 0:
        print("\n".join(r.stderr.strip().splitlines()[-12:]), file=sys.stderr)
        raise SystemExit(f"ffmpeg failed for {song['t']}")
    return dest


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--key")
    ap.add_argument("--index", type=int)
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--preset", default="veryfast")
    ap.add_argument("--crf", type=int, default=24)
    a = ap.parse_args()

    songs = json.loads((HERE / "songs.json").read_text())
    for s in songs:
        mm, ss = s["d"].split(":")
        s["secs"] = int(mm) * 60 + int(ss)
    if a.all:
        todo = [s for s in songs if s["lyrics"]]
    elif a.key:
        todo = [next(s for s in songs if s["k"] == a.key)]
    else:
        todo = [songs[a.index or 0]]

    for s in todo:
        out = render(s, a.preset, a.crf)
        print(f"      -> {out.name}  {out.stat().st_size/1024**2:.1f} MB")


if __name__ == "__main__":
    main()
