#!/usr/bin/env python3
"""
Build a thumbnail per track, in that track's own style.

Left alone, YouTube picks a frame at random, which on a lyric video means a
half-faded word on a dark plate -- the worst possible advert for the thing.

These are deliberately not lyric frames. A thumbnail is read at about 210px
wide in a sidebar, so it carries the song title at a size that survives being
shrunk, in the album's type treatment, and nothing else competing with it.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import autofit
import render_v2 as R

W, H = 1280, 720
OUT = HERE / "thumbs"


def build(song: dict, style_name: str) -> Path:
    st = R.STYLES[style_name]
    OUT.mkdir(exist_ok=True)
    slug = R.slug_of(song) if hasattr(R, "slug_of") else song["k"]
    dest = OUT / f"{slug}.jpg"

    latin = R.is_latin(song["t"])
    font = st["font"] if latin else "FreeSerif"
    accent = R.hue_rgb(song["hue"], sat=0.55, val=1.0)

    # Bigger than the in-video treatment: this gets shrunk to a sidebar.
    lines, size = autofit.fit(R.ass_escape(song["t"]), font,
                              W * 0.90, H * 0.60, int(H * 0.40), max_lines=2)
    block = autofit.ass_block(lines)
    if st.get("wordcolour") and latin:
        pal, n, out = st["wordcolour"], 0, []
        for ln in lines:
            out.append(" ".join(
                "{\\c&H%s%s%s&}%s" % (c[5:7], c[3:5], c[1:3], w)
                for w, c in ((w, pal[(n + j) % len(pal)])
                             for j, w in enumerate(ln.split(" ")))))
            n += len(ln.split(" "))
        block = "\\N".join(out)
    sub_sz = int(H * 0.070)

    ass = HERE / f"_thumb_{song['k']}.ass"
    ass.write_text(f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: T,{font},{size},{R.ass_colour(st['ink'])},{R.ass_colour(st['ink'])},{R.ass_colour((0,0,0),20)},{R.ass_colour((0,0,0),60)},0,0,0,0,100,100,0,0,1,0,{st.get('shadow',0)},5,20,20,20,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
Dialogue: 0,0:00:00.00,0:00:10.00,T,,0,0,0,,{{\\an5\\pos({W//2},{int(H*0.44)})}}{block}
Dialogue: 0,0:00:00.00,0:00:10.00,T,,0,0,0,,{{\\an5\\pos({W//2},{int(H*0.82)})\\fs{sub_sz}\\fsp8\\bord0\\shad0\\c{R.ass_colour(st['ink'])}}}{R.ass_escape(song['ar']).upper()}
""", encoding="utf-8")

    args = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y"]
    chains = []
    if st["compose"] == "flat":
        args += ["-f", "lavfi", "-i", f"color=c={st['ground']}:s={W}x{H}"]
        chains.append("[0:v]format=rgba[bg]")
    else:
        bd = R.build_backdrop(song["plate"], song["hue"], W, H, style_name)
        args += ["-i", str(bd)]
        vf = st.get("plate_vf", "")
        if st["compose"] == "cutout":
            vf = "eq=saturation=0.70:contrast=2.0:brightness=0.46"
        chains.append("[0:v]" + (vf + "," if vf else "") + "format=rgba[bg]")
    stage = "bg"
    if st["compose"] == "cutout":
        chains.append(f"color=c=black:s={W}x{H}[bk]")
        chains.append(f"[bk]ass='{ass}',format=gray[m]")
        chains.append(f"[{stage}]format=rgba[cp]")
        chains.append("[cp][m]alphamerge[fg]")
        chains.append(f"color=c=0x080604:s={W}x{H}[gr]")
        chains.append("[gr][fg]overlay,vignette=PI/4.2[o]")
    else:
        chains.append(f"[{stage}]ass='{ass}'[o]")

    logo = R.REPO / "site" / "yt" / "watermark.png"
    last = "o"
    if logo.is_file():
        args += ["-i", str(logo)]
        idx = 1
        chains.append(f"[{idx}:v]scale=-1:{int(H*0.095)},format=rgba,"
                      f"colorchannelmixer=aa=0.80[lg]")
        chains.append(f"[{last}][lg]overlay=W-w-{int(W*0.035)}:{int(H*0.045)}[wm]")
        last = "wm"
    tail = f"noise=alls={st['grain']}," if st.get("grain") else ""
    chains.append(f"[{last}]{tail}format=yuvj420p[v]")

    args += ["-filter_complex", ";".join(chains), "-map", "[v]",
             "-frames:v", "1", "-q:v", "2", str(dest)]
    r = subprocess.run(args, capture_output=True, text=True)
    ass.unlink(missing_ok=True)
    if r.returncode != 0:
        print("\n".join(r.stderr.strip().splitlines()[-8:]))
        raise SystemExit(f"thumbnail failed: {song['t']}")
    return dest


def main() -> None:
    songs = json.loads((HERE / "songs.json").read_text())
    albums = json.loads((HERE / "albums.json").read_text())

    def album_of(title):
        for k, v in albums.items():
            if title in v:
                return k
        return "guards"

    for s in songs:
        style = R.ALBUM_STYLE.get(album_of(s["t"]), "SLAB")
        p = build(s, style)
        kb = p.stat().st_size / 1024
        flag = "  OVER 2MB" if kb > 2048 else ""
        print(f"  {style:7} {p.name:38} {kb:6.0f} KB{flag}")


if __name__ == "__main__":
    main()
