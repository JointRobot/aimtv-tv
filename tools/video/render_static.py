#!/usr/bin/env python3
"""
Visualizer renderer for the Static album (the JR-3 score).

These have no lyrics, so the typographic system has nothing to animate. A
title card held for three minutes is not a video. What makes an instrumental
watchable is the picture responding to the sound, so the composition is a
waveform driven by the track itself, with the title set in the album's face
above it.

showwaves emits premultiplied alpha that peaks around alpha 50; composited
naively it reads as a dark smear rather than a bright line, so draw=full is
required. That is the single non-obvious thing in this file.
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
CACHE = R.CACHE

FACE = "Archivo Black"
INK = (236, 236, 236)
GROUND = "0x0D0D0F"


def accent(key: str) -> tuple[int, int, int]:
    """A per-track hue so eleven instrumentals don't look like one video."""
    return R.hue_rgb(R.h32(key, "static") % 360, sat=0.62, val=1.0)


def backdrop(W: int, H: int, rgb: tuple[int, int, int]) -> Path:
    """Flat ground with a soft off-centre glow in the track's colour."""
    CACHE.mkdir(parents=True, exist_ok=True)
    dest = CACHE / f"static_{W}x{H}_{rgb[0]:02x}{rgb[1]:02x}{rgb[2]:02x}.jpg"
    if dest.is_file():
        return dest
    import numpy as np
    from PIL import Image
    yy, xx = np.mgrid[0:H, 0:W].astype("float32")
    cx, cy = W * 0.5, H * 0.62
    d = np.sqrt(((xx - cx) / (W * 0.65)) ** 2 + ((yy - cy) / (H * 0.80)) ** 2)
    glow = np.clip(1.0 - d, 0, 1) ** 2.4
    base = np.zeros((H, W, 3), dtype="float32")
    for i, c in enumerate(rgb):
        base[:, :, i] = 13 + glow * c * 0.22
    Image.fromarray(base.clip(0, 255).astype("uint8")).save(dest, quality=92)
    return dest


def build_ass(title: str, W: int, H: int, dur: float, rgb, dest: Path) -> None:
    lines, size = autofit.fit(R.ass_escape(title), FACE,
                              W * 0.80, H * 0.17, int(H * 0.115), max_lines=2)
    sub = int(H * 0.028)
    dest.write_text(f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: T,{FACE},{size},{R.ass_colour(INK)},{R.ass_colour(INK)},{R.ass_colour((0,0,0),40)},{R.ass_colour((0,0,0),80)},0,0,0,0,100,100,0,0,1,0,0,5,40,40,40,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
Dialogue: 0,0:00:00.00,{R.ass_time(dur)},T,,0,0,0,,{{\\an5\\pos({W//2},{int(H*0.115)})\\fad(900,900)}}{autofit.ass_block(lines)}
Dialogue: 0,0:00:00.00,{R.ass_time(dur)},T,,0,0,0,,{{\\an5\\pos({W//2},{int(H*0.93)})\\fs{sub}\\fsp10\\fad(900,900)\\c{R.ass_colour(rgb)}}}STATIC  \u00b7  AIMTV
""", encoding="utf-8")


def render(track: dict, W: int, H: int, preset: str, crf: int,
           seconds: float | None = None) -> Path:
    OUT.mkdir(parents=True, exist_ok=True)
    key, title = track["key"], track["title"]
    slug = "".join(c for c in title.lower() if c.isalnum() or c == " ").strip().replace(" ", "-")
    dest = OUT / f"static-{slug}.mp4"
    audio = R.REPO / "site" / "music" / f"{key}.mp3"
    if not audio.is_file():
        raise SystemExit(f"audio missing: {audio}")

    rgb = accent(key)
    bg = backdrop(W, H, rgb)
    ass_path = R.WORK / f"static_{key}.ass"
    dur = seconds or track["secs"]
    build_ass(title, W, H, dur, rgb, ass_path)

    r_, g_, b_ = rgb
    args = [
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
        "-loop", "1", "-framerate", "30", "-i", str(bg),
        "-i", str(audio),
        "-loop", "1", "-framerate", "30", "-i",
        str(R.REPO / "site" / "yt" / "watermark.png"),
    ]
    chains = [
        f"[0:v]scale={W}:{H},format=rgba[bg]",
        # The vectorscope plots left against right, so the picture IS the
        # stereo field -- it cannot repeat the way a loop would, and the
        # per-track colour keeps eleven instrumentals from looking like one.
        f"[1:a]avectorscope=s={W}x{H}:rate=30:zoom=3.0:draw=line:scale=cbrt:"
        f"rc={r_}:gc={g_}:bc={b_}:rf={max(6,r_//14)}:"
        f"gf={max(6,g_//14)}:bf={max(6,b_//14)},"
        f"eq=saturation=1.5:contrast=1.15,format=rgba,"
        f"colorchannelmixer=aa=0.90[vs]",
        # A blurred copy underneath turns hard scope lines into glow.
        f"[1:a]avectorscope=s={W}x{H}:rate=30:zoom=3.0:draw=line:scale=cbrt:"
        f"rc={r_}:gc={g_}:bc={b_}:rf=3:gf=3:bf=3,"
        f"gblur=sigma=26,format=rgba,colorchannelmixer=aa=0.70[gl]",
        f"[bg][gl]overlay=0:0[b1]",
        f"[b1][vs]overlay=0:0,vignette=PI/4.5[b2]",
        f"[2:v]scale=-1:{int(H*0.075)},format=rgba,colorchannelmixer=aa=0.65[lg]",
        f"[b2][lg]overlay=W-w-{int(W*0.035)}:{int(H*0.045)}[b3]",
        f"[b3]ass='{ass_path}',format=yuv420p,"
        f"fade=t=in:st=0:d=1.2,fade=t=out:st={max(0,dur-2.5):.2f}:d=2.5[v]",
    ]
    args += ["-filter_complex", ";".join(chains), "-map", "[v]", "-map", "1:a",
             "-c:v", "libx264", "-preset", preset, "-crf", str(crf),
             "-pix_fmt", "yuv420p", "-r", "30", "-g", "60",
             "-maxrate", "7M", "-bufsize", "14M",
             "-c:a", "aac", "-b:a", "256k", "-ar", "48000",
             "-t", f"{dur:.2f}", "-movflags", "+faststart",
             "-metadata", f"title={title}", "-metadata", "artist=Joint Robot",
             str(dest)]
    print(f"  static  {title:24} {int(dur)//60}:{int(dur)%60:02d}  hue {rgb}", flush=True)
    r = subprocess.run(args, capture_output=True, text=True)
    if r.returncode != 0:
        print("\n".join(r.stderr.strip().splitlines()[-14:]), file=sys.stderr)
        raise SystemExit(f"ffmpeg failed for {title}")
    return dest


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--index", type=int)
    ap.add_argument("--width", type=int, default=1920)
    ap.add_argument("--height", type=int, default=1080)
    ap.add_argument("--preset", default="veryfast")
    ap.add_argument("--crf", type=int, default=26)
    ap.add_argument("--seconds", type=float)
    a = ap.parse_args()

    tracks = json.loads((HERE / "static_album.json").read_text())
    todo = [tracks[a.index]] if a.index is not None else tracks
    for t in todo:
        out = render(t, a.width, a.height, a.preset, a.crf, a.seconds)
        print(f"      -> {out.name}  {out.stat().st_size/1024**2:.1f} MB")


if __name__ == "__main__":
    main()
