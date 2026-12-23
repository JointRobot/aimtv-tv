#!/usr/bin/env python3
"""
Renderer for the Katha album: devotional tracks over deity artwork.

The other albums animate type over a flat ground, because type is all they
have. Katha has a painting per song, and the painting should carry the frame.
So the audio does not sit on top of the artwork as a graphic -- it is masked
into the artwork's own dark areas, so the sound reads as light moving through
the sky and water that are already there. Screen-blending the scope across
the whole frame instead washes the palette out to magenta, which is what the
first attempt did.

Lyrics come from tools/video/timings/<key>.json, produced by batch_align.py.
Where alignment placed a line only approximately the line still shows; it is
the real lyric either way, just timed by interpolation between its neighbours.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import autofit
import render_v2 as R

OUT = R.WORK / "videos"
ART = HERE / "deity"
TIMINGS = HERE / "timings"

FACE = "Montserrat"
INK = (248, 244, 236)


def art_for(key: str) -> Path | None:
    p = ART / f"{key}.png"
    return p if p.is_file() else None


def cues_for(key: str) -> list:
    p = TIMINGS / f"{key}.json"
    if not p.is_file():
        return []
    rows = json.loads(p.read_text(encoding="utf-8"))
    return [r for r in rows if r[0] is not None and r[2].strip()]


def build_ass(song: dict, cues: list, W: int, H: int, dest: Path) -> None:
    """Lyrics low in the frame, so the deity keeps the upper two thirds."""
    ink = R.ass_colour(INK)
    shadow = R.ass_colour((0, 0, 0))
    # Measure against the lower band only; the artwork owns the rest.
    box_w, box_h = int(W * 0.84), int(H * 0.17)

    head = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding
Style: L,{FACE},{int(H*0.070)},{ink},{ink},{shadow},{shadow},0,0,0,0,100,100,0,0,1,2,3,2,60,60,{int(H*0.09)},1
Style: T,{FACE},{int(H*0.050)},{ink},{ink},{shadow},{shadow},0,0,0,0,100,100,2,0,1,2,3,8,60,60,{int(H*0.07)},1

[Events]
Format: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text
"""
    ev = []
    # Title card until the first sung line.
    first = cues[0][0] if cues else 6.0
    card_end = max(1.5, min(first - 0.25, 8.0))
    ev.append(f"Dialogue: 0,{R.ass_time(0.4)},{R.ass_time(card_end)},T,,0,0,0,,"
              f"{{\\fad(500,400)}}{R.ass_escape(song['t'].upper())}")

    for start, end, text in cues:
        text = text.strip()
        lines, size = autofit.fit(text, FACE, box_w, box_h,
                                  int(H * 0.085), max_lines=2)
        body = R.ass_escape("\\N".join(lines)) if isinstance(lines, list) \
            else R.ass_escape(lines)
        shown = max(end, start + 0.7)
        ev.append(
            f"Dialogue: 1,{R.ass_time(start)},{R.ass_time(shown)},L,,0,0,0,,"
            f"{{\\fs{size}\\fad(180,220)}}{body}")
    dest.write_text(head + "\n".join(ev) + "\n", encoding="utf-8")


def render(song: dict, preset: str = "veryfast", crf: int = 23) -> Path:
    key = song["k"]
    W, H = 1280, 720
    art = art_for(key)
    if not art:
        raise SystemExit(f"no deity artwork for {key}")
    cues = cues_for(key)

    audio = R.REPO / "site" / "music" / f"{key}.mp3"
    if not audio.is_file():
        raise SystemExit(f"no audio for {key}")
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "csv=p=0", str(audio)], capture_output=True, text=True)
    dur = float(out.stdout.strip())

    OUT.mkdir(parents=True, exist_ok=True)
    ass = R.WORK / f"katha_{key}.ass"
    build_ass(song, cues, W, H, ass)

    r_, g_, b_ = R.hue_rgb(song.get("hue", 40) % 360, sat=0.55, val=1.0)
    dest = OUT / f"katha-{R.slug_of(song)}.mp4"

    # The scope is turned into a mask, tinted, and laid only where the
    # artwork is already dark -- see the module docstring.
    vf = ";".join([
        # zoompan costs minutes per render for a drift nobody notices --
        # the audio already moves light through the frame. Scale once.
        f"[0:v]scale={W}:{H},setsar=1,format=rgb24,split=2[img][mref]",
        "[mref]format=gray,negate,eq=contrast=1.6,gblur=sigma=3[dark]",
        f"[1:a]avectorscope=s={W}x{H}:rate=30:zoom=2.0:draw=line:scale=cbrt:"
        f"rc=120:gc=108:bc=34:rf=55:gf=55:bf=55,format=gray,gblur=sigma=1.0[scg]",
        "[scg][dark]blend=all_mode=multiply,format=gray,split=2[m1][m2]",
        "[m2]gblur=sigma=24[m2b]",
        f"color=c=0x{r_:02X}{g_:02X}{b_:02X}:s={W}x{H}:r=30[tintA]",
        f"color=c=0x6FE3D0:s={W}x{H}:r=30[tintB]",
        "[tintA][m1]alphamerge[lineA]",
        "[tintB][m2b]alphamerge[glowB]",
        "[img][glowB]overlay=format=auto[g1]",
        "[g1][lineA]overlay=format=auto,vignette=PI/5[lit]",
        f"[lit]ass='{ass}',"
        f"fade=t=in:st=0:d=0.8,fade=t=out:st={max(0,dur-1.2):.2f}:d=1.2[v]",
    ])

    cmd = ["ffmpeg", "-nostdin", "-loglevel", "error", "-y",
           "-loop", "1", "-framerate", "30", "-i", str(art),
           "-i", str(audio),
           "-filter_complex", vf, "-map", "[v]", "-map", "1:a",
           "-c:v", "libx264", "-preset", preset, "-crf", str(crf),
           "-pix_fmt", "yuv420p", "-r", "30", "-g", "60",
           "-maxrate", "6M", "-bufsize", "12M",
           "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
           "-movflags", "+faststart",
           "-t", f"{dur:.2f}",
           "-metadata", f"title={song['t']}", str(dest)]
    subprocess.run(cmd, check=True)
    return dest


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--key", help="render one song by key")
    ap.add_argument("--preset", default="veryfast")
    ap.add_argument("--crf", type=int, default=23)
    a = ap.parse_args()

    songs = json.loads((HERE / "songs.json").read_text())
    todo = [s for s in songs if art_for(s["k"])]
    if a.key:
        todo = [s for s in todo if s["k"].startswith(a.key)]
    if not todo:
        raise SystemExit("nothing to render: no matching deity artwork")

    for s in todo:
        n = len(cues_for(s["k"]))
        print(f"  katha {s['t'][:34]:36} {n:3} cues", flush=True)
        p = render(s, a.preset, a.crf)
        print(f"    -> {p.name}  {p.stat().st_size/1024**2:.1f} MB", flush=True)


if __name__ == "__main__":
    main()
