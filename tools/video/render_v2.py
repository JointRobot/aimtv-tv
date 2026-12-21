#!/usr/bin/env python3
"""
AIMTV lyric-video renderer, style-driven.

Two things changed from v1.

1. A song's album picks a *style* -- backdrop recipe plus type treatment. Six
   styles, one per album, so Love and Technology does not look like 69.

2. Every lyric line picks a *beat*: where it sits, how big it is, how it
   arrives. This is where monotony actually lives. A single style with every
   line centred at the same size for four minutes is dull no matter how good
   the style is; the same style with the type moving around the frame reads as
   designed. Beats are chosen from a hash of the song key and line number, so a
   song looks the same every time it is rendered but no two songs share a
   rhythm.

The karaoke sweep from v1 is kept only for emphasis lines. At 300px a colour
wash crossing the whole frame every three seconds is strobe, not texture.
"""

from __future__ import annotations

import argparse
import colorsys
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageEnhance, ImageFilter

sys.path.insert(0, str(Path(__file__).parent))
import autofit

HERE = Path(__file__).resolve().parent
# tools/video/ -> repo root. Overridable for a checkout laid out differently.
REPO = Path(os.environ.get("AIMTV_REPO", HERE.parent.parent))
WORK = Path(os.environ.get("AIMTV_WORK", HERE))
OUT = WORK / "videos"
CACHE = WORK / "cache"

SUPERSAMPLE = 1.15
ZOOM_RANGE = 0.12


# ---------------------------------------------------------------- helpers

def ass_time(seconds: float) -> str:
    seconds = max(0.0, seconds)
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    return f"{h}:{m:02d}:{seconds % 60:05.2f}"


# Hyphens the lyrics use to force a sung stress, which on screen at 300px
# read as typos. Deliberately a short explicit list, NOT a rule: almost every
# other hyphen in the catalogue is an ordinary compound -- "split-screen",
# "hand-dyed", "might-have-beens" -- and stripping those would be vandalism.
DISPLAY_FIXES = {
    "ad-vertisement": "advertisement",
    "con-verse": "converse",
}


def display_text(raw: str) -> str:
    for wrong, right in DISPLAY_FIXES.items():
        raw = raw.replace(wrong, right).replace(wrong.title(), right.title())
    return raw


def ass_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("{", "(").replace("}", ")").strip()


def hue_rgb(hue: int, sat: float = 0.85, val: float = 0.55):
    r, g, b = colorsys.hsv_to_rgb((hue % 360) / 360.0, sat, val)
    return int(r * 255), int(g * 255), int(b * 255)


def ass_colour(rgb, alpha: int = 0) -> str:
    r, g, b = rgb
    return f"&H{alpha:02X}{b:02X}{g:02X}{r:02X}"


def hx(rgb) -> str:
    return "#%02X%02X%02X" % tuple(rgb)


def h32(*parts) -> int:
    return int(hashlib.sha1("|".join(map(str, parts)).encode()).hexdigest()[:8], 16)


def slug_of(song: dict) -> str:
    """File-safe name for a song. Falls back to the key when the title has no
    usable ASCII at all, which is the case for the Tamil and Hindi titles."""
    at = "".join(c for c in song["t"]
                 if c.isascii() and (c.isalnum() or c in "-_ "))
    sl = at.strip().replace(" ", "-").lower().strip("-")
    return sl if len(sl) >= 3 else song["k"]


def is_latin(text: str) -> bool:
    return not any(ord(c) > 0x24F and c not in "\u2018\u2019\u201c\u201d\u2013\u2014\u2026"
                   for c in text)


# ---------------------------------------------------------------- styles

# compose: "over"   -- type drawn on the backdrop
#          "cutout" -- type is a window onto the backdrop, rest is black
#          "flat"   -- no plate at all, solid ground
STYLES = {
    "SLAB": dict(
        compose="flat", ground="0x0A0A0A", font="Anton",
        box=(0.90, 0.72), maxs=0.34, lines=3,
        ink=(201, 162, 39), alt=(236, 236, 236), grain=0,
    ),
    "CUTOUT": dict(
        compose="cutout", font="Anton",
        box=(0.90, 0.64), maxs=0.34, lines=2,
        ink=(255, 255, 255), alt=(255, 255, 255), grain=0,
        plate_vf="eq=saturation=0.62:contrast=1.9:brightness=0.34",
    ),
    "TAPE": dict(
        compose="over", font="Liberation Sans Narrow",
        box=(0.89, 0.58), maxs=0.31, lines=2,
        ink=(242, 242, 242), alt=(255, 92, 92), shadow=3.4, grain=9,
        plate_vf=("eq=saturation=0.25:contrast=1.35:brightness=-0.30,"
                  "rgbashift=rh=-5:bh=5"),
        scanlines=True, tag="PLAY",
    ),
    "INK": dict(
        compose="flat", ground="0xB9B6B0", font="Caveat",
        box=(0.78, 0.46), maxs=0.30, lines=2,
        ink=(20, 20, 20), alt=(120, 40, 40), grain=4,
    ),
    "HAZE": dict(
        compose="over", font="Montserrat",
        box=(0.85, 0.52), maxs=0.23, lines=2,
        ink=(255, 233, 201), alt=(255, 196, 120), blur=3, grain=5,
        plate_vf=("gblur=sigma=13,eq=saturation=0.78:contrast=0.92:"
                  "brightness=-0.04,colorchannelmixer=rr=1.18:gg=0.98:bb=0.62,"
                  "vignette=PI/3.4"),
    ),
    "POP": dict(
        compose="flat", ground="0x121212", font="Archivo Black",
        box=(0.89, 0.64), maxs=0.34, lines=2,
        ink=(255, 255, 255), alt=(255, 77, 77), grain=7,
        wordcolour=["#FF4D4D", "#FFC247", "#7FE3B8", "#5B9DFF"],
    ),
}

ALBUM_STYLE = {
    "guards": "SLAB", "devotional": "CUTOUT", "hindi": "CUTOUT",
    "tech": "TAPE", "69": "INK", "leaf": "HAZE", "tamil": "POP",
}

# (anchor, x-fraction, y-fraction, width-fraction, size multiplier)
BEATS = [
    (5, 0.500, 0.480, 1.00, 1.00),   # dead centre, full size
    (5, 0.500, 0.380, 0.94, 0.92),   # high centre
    (5, 0.500, 0.620, 0.94, 0.92),   # low centre
    (7, 0.075, 0.300, 0.82, 0.86),   # upper left
    (3, 0.925, 0.700, 0.82, 0.86),   # lower right
    (5, 0.500, 0.500, 1.00, 1.14),   # centre, oversized
    (7, 0.075, 0.620, 0.82, 0.86),   # lower left
    (3, 0.925, 0.330, 0.82, 0.86),   # upper right
]

ENTRANCES = ["fade", "rise", "pop", "blurin"]


def beat_for(key: str, index: int) -> tuple:
    """Deterministic per-line variation, with no two neighbours alike."""
    h = h32(key, index)
    b = h % len(BEATS)
    prev = h32(key, index - 1) % len(BEATS) if index else -1
    if b == prev:                      # never repeat the previous position
        b = (b + 1 + (h >> 8) % (len(BEATS) - 1)) % len(BEATS)
    return BEATS[b], ENTRANCES[(h >> 16) % len(ENTRANCES)]


# ---------------------------------------------------------------- backdrop

def build_backdrop(plate: str, hue: int, w: int, h: int, style: str) -> Path:
    CACHE.mkdir(parents=True, exist_ok=True)
    dest = CACHE / f"bg2_{style}_{plate}_{hue}_{w}x{h}.jpg"
    if dest.is_file():
        return dest
    src = REPO / "site" / "plates" / f"{plate}.jpg"
    with Image.open(src) as opened:
        im = opened.convert("RGB")
        scale = max(w / im.width, h / im.height)
        im = im.resize((max(w, int(im.width * scale)),
                        max(h, int(im.height * scale))), Image.LANCZOS)
        l, t = (im.width - w) // 2, (im.height - h) // 2
        im = im.crop((l, t, l + w, t + h))
        if STYLES[style].get("plate_vf") or style == "CUTOUT":
            # The image is only ever seen through letterforms, so it must stay
            # sharp and bright -- the v1 blur-and-darken would turn it to mud.
            im = ImageEnhance.Color(im).enhance(0.75)
            im = ImageEnhance.Brightness(im).enhance(1.05)
        else:
            im = im.filter(ImageFilter.GaussianBlur(radius=h * 0.006))
            im = ImageEnhance.Color(im).enhance(0.80)
            im = ImageEnhance.Brightness(im).enhance(0.60)
            wash = Image.new("RGB", im.size, hue_rgb(hue))
            im = Image.blend(im, wash, 0.10)
        im.save(dest, "JPEG", quality=92, subsampling=0)
    return dest


def scanline_png(w: int, h: int) -> Path:
    p = CACHE / f"scan_{w}x{h}.png"
    if p.is_file():
        return p
    import numpy as np
    a = np.zeros((h, w, 4), dtype="uint8")
    a[::3, :, 3] = 90
    Image.fromarray(a, "RGBA").save(p)
    return p


# ---------------------------------------------------------------- subtitles

def build_ass(song: dict, W: int, H: int, style_name: str, dest: Path) -> int:
    st = STYLES[style_name]
    font = st["font"]
    latin = is_latin(song["t"] + "".join(str(l[2]) for l in song["lyrics"][:40]))
    if not latin:
        font = "FreeSerif"             # the only face here that shapes Indic
    accent = hue_rgb(song["hue"], sat=0.55, val=1.0)

    head = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: L,{font},80,{ass_colour(st['ink'])},{ass_colour(accent)},{ass_colour((0,0,0),30)},{ass_colour((0,0,0),60)},0,0,0,0,100,100,0,0,1,0,{st.get('shadow',0)},5,20,20,20,1
Style: C,{font},{int(H*0.05)},{ass_colour((245,245,245))},{ass_colour(accent)},{ass_colour((0,0,0),40)},{ass_colour((0,0,0),80)},0,0,0,0,100,100,2,0,1,0,2,5,60,60,60,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""

    ev: list[str] = []
    lyrics = song["lyrics"]
    dur = song["seconds"]
    key = song["k"]

    # Title card over the intro.
    first_at = float(lyrics[0][0]) if lyrics else 6.0
    card_end = max(3.0, min(first_at - 0.4, 12.0))
    tl, tsz = autofit.fit(ass_escape(song["t"]), font if latin else "FreeSerif",
                          W * 0.82, H * 0.30, int(H * 0.20), max_lines=2)
    ev.append(
        f"Dialogue: 0,{ass_time(0.3)},{ass_time(card_end)},C,,0,0,0,,"
        f"{{\\an5\\pos({W//2},{int(H*0.44)})\\fad(700,500)\\fs{tsz}"
        f"\\c{ass_colour(st['ink'])}}}{autofit.ass_block(tl)}")
    ev.append(
        f"Dialogue: 0,{ass_time(0.8)},{ass_time(card_end)},C,,0,0,0,,"
        f"{{\\an5\\pos({W//2},{int(H*0.68)})\\fad(700,500)\\fs{int(H*0.034)}"
        f"\\fsp8\\c{ass_colour(accent)}}}{ass_escape(song['ar']).upper()}")

    for i, entry in enumerate(lyrics):
        start, end, raw = float(entry[0]), float(entry[1]), str(entry[2])
        if not raw.strip():
            continue
        nxt = lyrics[i + 1] if i + 1 < len(lyrics) else None
        hold = float(nxt[0]) - 0.05 if nxt else min(end + 2.0, dur)
        shown = max(end, min(hold, end + 2.5))

        (an, fx, fy, wfrac, mult), entrance = beat_for(key, i)
        # Every seventh line lands as a hook: biggest type, accent colour and
        # the karaoke sweep. Used sparingly it reads as emphasis; used on every
        # line it reads as a strobe.
        hook = (h32(key, i) % 7 == 0)

        body_txt = ass_escape(display_text(raw))
        lines, size = autofit.fit(
            body_txt, font,
            W * st["box"][0] * wfrac, H * st["box"][1],
            int(H * st["maxs"] * (1.14 if hook else mult)),
            max_lines=st["lines"])
        block = autofit.ass_block(lines)

        if st.get("wordcolour") and latin:
            pal, n, outl = st["wordcolour"], h32(key, i) % 4, []
            for ln in lines:
                outl.append(" ".join(
                    f"{{\\c&H%s&}}%s" % (
                        pal[(n + j) % len(pal)][5:7] + pal[(n + j) % len(pal)][3:5]
                        + pal[(n + j) % len(pal)][1:3], w)
                    for j, w in enumerate(ln.split(" "))))
                n += len(ln.split(" "))
            block = "\\N".join(outl)

        # Keep the block on screen. A beat is a wish, not a coordinate: a
        # bottom-anchored line carrying three big lines will run off the top
        # unless the anchor is pulled back by the block's real height.
        # Rendered line advance equals the ASS size exactly (measured), so
        # block height is simply lines x size.
        blk_h = len(lines) * size
        blk_w = max(autofit.measure(autofit.FONT_FILES.get(
            font, autofit.FONT_FILES["DejaVu Sans"]),
            max(8, int(size * autofit.ass_scale(font))), l) for l in lines)
        mx, my = W * 0.035, H * 0.055
        if an in (3, 6, 9):      # right side: stay clear of the logo
            my = H * 0.15
        x, y = int(W * fx), int(H * fy)
        if an in (7, 8, 9):
            y = int(min(max(y, my), H - blk_h - my))
        elif an in (1, 2, 3):
            y = int(min(max(y, blk_h + my), H - my))
        else:
            y = int(min(max(y, blk_h / 2 + my), H - blk_h / 2 - my))
        if an in (7, 4, 1):
            x = int(min(max(x, mx), W - blk_w - mx))
        elif an in (9, 6, 3):
            x = int(min(max(x, blk_w + mx), W - mx))
        else:
            x = int(min(max(x, blk_w / 2 + mx), W - blk_w / 2 - mx))
        tags = [f"\\an{an}", f"\\fs{size}"]
        if st.get("blur"):
            tags.append(f"\\blur{st['blur']}")
        if hook and not st.get("wordcolour"):
            tags.append(f"\\c{ass_colour(accent)}")

        if entrance == "rise":
            tags.append(f"\\move({x},{y + int(H*0.045)},{x},{y},0,260)\\fad(200,220)")
        elif entrance == "pop":
            tags.append(f"\\pos({x},{y})\\fscx82\\fscy82"
                        f"\\t(0,170,\\fscx100\\fscy100)\\fad(120,220)")
        elif entrance == "blurin":
            tags.append(f"\\pos({x},{y})\\blur9\\t(0,240,\\blur"
                        f"{st.get('blur',0)})\\fad(140,220)")
        else:
            tags.append(f"\\pos({x},{y})\\fad(200,220)")

        sweep = ""
        if hook and not st.get("wordcolour"):
            k = max(1, int((end - start) * 100))
            sweep = f"{{\\k0}}{{\\kf{k}}}"
        ev.append(f"Dialogue: 1,{ass_time(start)},{ass_time(shown)},L,,0,0,0,,"
                  f"{{{''.join(tags)}}}{sweep}{block}")

    ev.append(
        f"Dialogue: 0,{ass_time(card_end)},{ass_time(dur)},C,,0,0,0,,"
        f"{{\\an1\\pos({int(W*0.040)},{int(H*0.945)})\\fs{int(H*0.023)}"
        f"\\fsp4\\alpha&H70&}}AIMTV  \u00b7  {ass_escape(song['t'])}")

    if st.get("tag"):
        ev.append(
            f"Dialogue: 0,{ass_time(card_end)},{ass_time(dur)},C,,0,0,0,,"
            f"{{\\an7\\pos({int(W*0.040)},{int(H*0.045)})\\fs{int(H*0.026)}"
            f"\\fsp7\\alpha&H60&}}{st['tag']}")

    dest.write_text(head + "\n".join(ev) + "\n", encoding="utf-8")
    return len(ev)


# ---------------------------------------------------------------- render

def render(song: dict, style_name: str, W: int, H: int, preset: str,
           crf: int, seconds: float | None = None) -> Path:
    OUT.mkdir(parents=True, exist_ok=True)
    st = STYLES[style_name]
    dest = OUT / f"{slug_of(song)}.mp4"

    audio = REPO / "site" / "music" / f"{song['k']}.mp3"
    if not audio.is_file():
        raise SystemExit(f"audio missing: {audio}")

    ass_path = WORK / f"v2_{song['k']}.ass"
    events = build_ass(song, W, H, style_name, ass_path)
    dur = seconds or song["seconds"]
    frames = max(1, int(dur * 30))

    args = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-y"]
    chains: list[str] = []

    if st["compose"] == "flat":
        args += ["-f", "lavfi", "-i",
                 f"color=c={st['ground']}:s={W}x{H}:r=30", "-i", str(audio)]
        chains.append(f"[0:v]format=rgba[bg]")
        nin = 2
    else:
        ssw, ssh = int(W * SUPERSAMPLE) // 2 * 2, int(H * SUPERSAMPLE) // 2 * 2
        bd = build_backdrop(song["plate"], song["hue"], ssw, ssh, style_name)
        args += ["-loop", "1", "-framerate", "30", "-i", str(bd), "-i", str(audio)]
        # Alternate the drift direction per song so neighbouring videos in a
        # playlist do not breathe in unison.
        zin = h32(song["k"], "zoom") % 2 == 0
        zr = ZOOM_RANGE / frames
        z = (f"min(1+{zr:.8f}*on\\,{1+ZOOM_RANGE:.4f})" if zin
             else f"max({1+ZOOM_RANGE:.4f}-{zr:.8f}*on\\,1)")
        chains.append(
            f"[0:v]zoompan=z='{z}':d=1:x='iw/2-(iw/zoom/2)':"
            f"y='ih/2-(ih/zoom/2)':s={W}x{H}:fps=30,setsar=1,"
            + (st.get("plate_vf", "") + "," if st.get("plate_vf") else "")
            + "format=rgba[bg]")
        nin = 2

    stage = "bg"
    if st.get("scanlines"):
        args += ["-loop", "1", "-framerate", "30", "-i", str(scanline_png(W, H))]
        chains.append(f"[{nin}:v]format=rgba[sl]")
        chains.append(f"[{stage}][sl]overlay[sc]")
        stage, nin = "sc", nin + 1

    if st["compose"] == "cutout":
        chains.append(f"color=c=black:s={W}x{H}:r=30[bk]")
        chains.append(f"[bk]ass='{ass_path}',format=gray[m]")
        chains.append(f"[{stage}]format=rgba[cp]")
        chains.append(f"[cp][m]alphamerge[fg]")
        chains.append(f"color=c=0x080604:s={W}x{H}:r=30[gr]")
        chains.append(f"[gr][fg]overlay,vignette=PI/4.2[comp]")
        stage = "comp"
    else:
        chains.append(f"[{stage}]ass='{ass_path}'[comp]")
        stage = "comp"

    logo = REPO / "site" / "yt" / "watermark.png"
    if logo.is_file():
        args += ["-loop", "1", "-framerate", "30", "-i", str(logo)]
        lh = int(H * 0.085)
        chains.append(f"[{nin}:v]scale=-1:{lh},format=rgba,"
                      f"colorchannelmixer=aa=0.72[lg]")
        chains.append(f"[{stage}][lg]overlay=W-w-{int(W*0.035)}:{int(H*0.045)}"
                      f"[wm]")
        stage, nin = "wm", nin + 1

    tail = "format=yuv420p"
    if st.get("grain"):
        tail = f"noise=alls={st['grain']}:allf=t+u,{tail}"
    chains.append(f"[{stage}]{tail},fade=t=in:st=0:d=1.0,"
                  f"fade=t=out:st={max(0,dur-2.5):.2f}:d=2.5[v]")

    args += ["-filter_complex", ";".join(chains), "-map", "[v]", "-map", "1:a",
             "-c:v", "libx264", "-preset", preset, "-crf", str(crf),
             "-pix_fmt", "yuv420p", "-r", "30", "-g", "60", "-keyint_min", "60",
             "-sc_threshold", "0", "-c:a", "aac", "-b:a", "256k", "-ar", "48000",
             "-t", f"{dur:.2f}", "-movflags", "+faststart",
             "-metadata", f"title={song['t']}",
             "-metadata", f"artist={song['ar']}", str(dest)]

    print(f"  style={style_name} plate={song['plate']} hue={song['hue']} "
          f"events={events} dur={dur:.0f}s", flush=True)
    r = subprocess.run(args, capture_output=True, text=True)
    if r.returncode != 0:
        print("\n".join(r.stderr.strip().splitlines()[-14:]), file=sys.stderr)
        raise SystemExit(f"ffmpeg failed for {song['t']}")
    return dest


def album_of(title: str) -> str:
    albums = json.load(open(WORK / "albums.json", encoding="utf-8"))
    for key, titles in albums.items():
        if title in titles:
            return key
    return "guards"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--key")
    ap.add_argument("--index", type=int)
    ap.add_argument("--style")
    ap.add_argument("--width", type=int, default=1920)
    ap.add_argument("--height", type=int, default=1080)
    ap.add_argument("--preset", default="veryfast")
    ap.add_argument("--crf", type=int, default=20)
    ap.add_argument("--seconds", type=float)
    a = ap.parse_args()

    songs = json.load(open(WORK / "songs.json", encoding="utf-8"))
    for s in songs:
        mm, ss = s["d"].split(":")
        s["seconds"] = int(mm) * 60 + int(ss)
    song = (next(s for s in songs if s["k"] == a.key) if a.key
            else songs[a.index or 0])
    style = a.style or ALBUM_STYLE.get(album_of(song["t"]), "SLAB")

    print(f"Rendering: {song['t']} — {song['ar']}")
    out = render(song, style, a.width, a.height, a.preset, a.crf, a.seconds)
    print(f"  -> {out}  ({out.stat().st_size / 1024**2:.1f} MB)")


if __name__ == "__main__":
    main()
