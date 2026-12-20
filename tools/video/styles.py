"""Visual style presets for AIMTV lyric videos.

Each preset is a backdrop recipe (FFmpeg) plus a type treatment (ASS), so a
style is data, not a separate renderer -- the production pipeline stays one
code path and a song just names the style its album uses.

Renders one sample frame per preset and tiles them into a contact sheet.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import autofit

W, H = 1280, 720
WORK = Path("/home/claude/work")
PLATES = Path("/home/claude/aimtv/site/plates")
OUT = WORK / "options"
OUT.mkdir(exist_ok=True)
TMP = WORK / "_sty"
TMP.mkdir(exist_ok=True)

FONTDIR = "/home/claude/work:/usr/local/share/fonts/hand"


def ass_colour(rgb: str, alpha: int = 0) -> str:
    """#RRGGBB -> &HAABBGGRR. ASS stores BGR, and alpha is inverted."""
    r, g, b = rgb[1:3], rgb[3:5], rgb[5:7]
    return f"&H{alpha:02X}{b}{g}{r}".upper()


def header(font: str, size: int, primary: str, outline: str, back: str,
           bord: float, shadow: float, spacing: float = 0, blur: float = 0,
           italic: int = 0, bold: int = 0) -> str:
    return f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: L,{font},{size},{primary},{primary},{outline},{back},{bold},{italic},0,0,100,100,{spacing},0,1,{bord},{shadow},5,40,40,40,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


def ev(text: str, x: int = W // 2, y: int = H // 2, an: int = 5,
       extra: str = "") -> str:
    return (f"Dialogue: 0,0:00:00.00,0:00:10.00,L,,0,0,0,,"
            f"{{\\an{an}\\pos({x},{y}){extra}}}{text}\n")


def plate(name: str) -> str:
    for ext in (".jpg", ".png", ".jpeg", ".webp"):
        p = PLATES / f"{name}{ext}"
        if p.exists():
            return str(p)
    cands = sorted(PLATES.glob("*"))
    if not cands:
        raise SystemExit(f"no plates found in {PLATES}")
    return str(cands[0])


def run(args: list[str]) -> None:
    r = subprocess.run(args, capture_output=True, text=True)
    if r.returncode != 0:
        print(r.stderr[-1800:])
        raise SystemExit(f"ffmpeg failed: {args[-1]}")


def fit(text: str, font: str, bw: float, bh: float, mx: int, lines: int = 2):
    return autofit.fit(text, font, W * bw, H * bh, mx, max_lines=lines)


# --------------------------------------------------------------------------
# Presets. Each returns the path of a rendered sample frame.
# --------------------------------------------------------------------------

def slab(dst: Path) -> None:
    """Flat, blunt, no image at all. Attitude tracks."""
    lines, size = fit("I built this throne from stone and fear",
                      "Anton", 0.90, 0.56, int(H * 0.34), lines=3)
    a = TMP / "slab.ass"
    a.write_text(
        header("Anton", size, ass_colour("#C9A227"), ass_colour("#000000"),
               ass_colour("#000000"), 0, 0)
        + ev(autofit.ass_block(lines))
        + f"Dialogue: 0,0:00:00.00,0:00:10.00,L,,0,0,0,,"
          f"{{\\an1\\pos(46,{H-34})\\fs22\\c{ass_colour('#5A4A14')}}}AIMTV\n")
    run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi",
         "-i", f"color=c=0x0A0A0A:s={W}x{H}",
         "-vf", f"ass={a}", "-frames:v", "1", str(dst)])


def cutout(dst: Path) -> None:
    """The image lives only inside the letterforms."""
    lines, size = fit("Mitti se bani hai", "Anton", 0.90, 0.50,
                      int(H * 0.34), lines=2)
    a = TMP / "cut.ass"
    a.write_text(header("Anton", size, ass_colour("#FFFFFF"),
                        ass_colour("#000000"), ass_colour("#000000"), 0, 0)
                 + ev(autofit.ass_block(lines)))
    # White type on black becomes the alpha mask; the graded plate shows
    # through it. Karaoke later rides this for free: an unsung word is a
    # dimmer mask, so it sits half-visible until the line reaches it.
    fc = (f"[0:v]scale={W}:{H}:force_original_aspect_ratio=increase,"
          f"crop={W}:{H},eq=saturation=0.62:contrast=1.9:brightness=0.34,"
          f"colorchannelmixer=rr=1.08:gg=0.96:bb=0.72[p];"
          f"color=c=black:s={W}x{H}[bk];"
          f"[bk]ass={a},format=gray[m];"
          f"[p][m]alphamerge[fg];"
          f"color=c=0x080604:s={W}x{H}[bg];"
          f"[bg][fg]overlay,vignette=PI/4.2")
    run(["ffmpeg", "-y", "-v", "error", "-i", plate("skyline"),
         "-filter_complex", fc, "-frames:v", "1", str(dst)])


def tape(dst: Path) -> None:
    """VHS grit: scanlines, chroma shift, grain. Screens and devices."""
    lines, size = fit("You play my heart like YouTube",
                      "Liberation Sans Narrow", 0.89, 0.46,
                      int(H * 0.31), lines=2)
    a = TMP / "tape.ass"
    a.write_text(
        header("Liberation Sans Narrow", size, ass_colour("#F2F2F2"),
               ass_colour("#000000"), ass_colour("#000000"), 0, 3.4, bold=1)
        + ev(autofit.ass_block(lines))
        + f"Dialogue: 0,0:00:00.00,0:00:10.00,L,,0,0,0,,"
          f"{{\\an7\\pos(44,34)\\fs26\\bord0\\shad0"
          f"\\c{ass_colour('#C9C9C9')}\\fsp6}}PLAY\n")
    fc = (f"[0:v]scale={W}:{H}:force_original_aspect_ratio=increase,"
          f"crop={W}:{H},eq=saturation=0.25:contrast=1.35:brightness=-0.30,"
          f"rgbashift=rh=-5:bh=5,noise=alls=22:allf=t+u[p];"
          # 2px scanlines, cheap: a generated line pattern multiplied down
          f"color=c=black:s={W}x{H}[sl0];"
          f"[sl0]geq=lum='if(mod(Y\\,3)\\,255\\,0)':cb=128:cr=128,"
          f"format=gray,scale={W}:{H}[sl];"
          f"[p][sl]blend=all_mode=multiply:all_opacity=0.22[g];"
          f"[g]ass={a}")
    run(["ffmpeg", "-y", "-v", "error", "-i", plate("market"),
         "-filter_complex", fc, "-frames:v", "1", str(dst)])


def ink(dst: Path) -> None:
    """Flat ground, handwriting, one continuous line. The intimate album."""
    import cairo
    import math

    motif = TMP / "motif.png"
    s = cairo.ImageSurface(cairo.FORMAT_ARGB32, W, H)
    c = cairo.Context(s)
    c.set_source_rgba(0, 0, 0, 0)
    c.paint()
    c.set_source_rgb(0.09, 0.09, 0.09)
    c.set_line_width(5.0)
    c.set_line_cap(cairo.LINE_CAP_ROUND)
    # Two interlocking open loops drawn as one unbroken stroke -- abstract
    # enough to carry any lyric, specific enough to read as deliberate.
    cx, cy, r = W / 2, H / 2 + 10, 96.0
    c.move_to(cx - r * 1.5, cy + r * 0.2)
    c.curve_to(cx - r * 1.9, cy - r * 1.1, cx - r * 0.1, cy - r * 1.3,
               cx - r * 0.2, cy - r * 0.1)
    c.curve_to(cx - r * 0.3, cy + r * 1.0, cx - r * 1.4, cy + r * 1.1,
               cx - r * 0.1, cy + r * 0.55)
    c.curve_to(cx + r * 1.0, cy + r * 0.1, cx + r * 0.3, cy - r * 1.2,
               cx + r * 0.6, cy - r * 0.2)
    c.curve_to(cx + r * 0.9, cy + r * 0.8, cx + r * 1.8, cy + r * 0.3,
               cx + r * 1.6, cy - r * 0.45)
    c.stroke()
    s.write_to_png(str(motif))

    a = TMP / "ink.ass"
    top, tsz = fit("Boots by the door,", "Caveat", 0.52, 0.22,
                   int(H * 0.23), lines=1)
    bot, bsz = fit("tiny shoes in a row", "Caveat", 0.52, 0.22,
                   int(H * 0.23), lines=1)
    body = (header("Caveat", tsz, ass_colour("#141414"),
                   ass_colour("#141414"), ass_colour("#141414"), 0, 0)
            + ev(autofit.ass_block(top), x=70, y=96, an=7)
            + f"Dialogue: 0,0:00:00.00,0:00:10.00,L,,0,0,0,,"
              f"{{\\an3\\pos({W-70},{H-80})\\fs{bsz}}}"
              f"{autofit.ass_block(bot)}\n")
    a.write_text(body)
    run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi",
         "-i", f"color=c=0xB9B6B0:s={W}x{H}",
         "-vf", f"noise=alls=5:allf=t,ass={a}", "-frames:v", "1", str(dst)])


def haze(dst: Path) -> None:
    """Warm, soft, drifting. Low contrast, glowing type."""
    lines, size = fit("Rolled up the anger, let the ember slow",
                      "Montserrat", 0.85, 0.40, int(H * 0.23), lines=2)
    a = TMP / "haze.ass"
    a.write_text(header("Montserrat", size, ass_colour("#FFE9C9"),
                        ass_colour("#2A1403"), ass_colour("#000000"),
                        0, 0, spacing=size * 0.06)
                 + ev(autofit.ass_block(lines), extra="\\blur3"))
    fc = (f"[0:v]scale={W}:{H}:force_original_aspect_ratio=increase,"
          f"crop={W}:{H},gblur=sigma=13,"
          f"eq=saturation=0.78:contrast=0.92:brightness=-0.04,"
          f"colorchannelmixer=rr=1.18:gg=0.98:bb=0.62,"
          f"vignette=PI/3.4,noise=alls=7:allf=t[g];"
          f"[g]ass={a}")
    run(["ffmpeg", "-y", "-v", "error", "-i", plate("street_faking"),
         "-filter_complex", fc, "-frames:v", "1", str(dst)])


def pop(dst: Path) -> None:
    """Fat type, one colour per word, grain. Loud and young."""
    palette = ["#FF4D4D", "#FFC247", "#7FE3B8", "#5B9DFF"]
    lines, size = fit("Chennai namma oor", "Archivo Black", 0.89, 0.50,
                      int(H * 0.34), lines=2)
    # Colour per word, not per letter: an inline tag between words leaves
    # shaping untouched, which matters the moment a line is Tamil or Hindi.
    coloured, n = [], 0
    for ln in lines:
        parts = []
        for w in ln.split(" "):
            parts.append(f"{{\\c{ass_colour(palette[n % len(palette)])}}}{w}")
            n += 1
        coloured.append(" ".join(parts))
    a = TMP / "pop.ass"
    a.write_text(header("Archivo Black", size, ass_colour("#FFFFFF"),
                        ass_colour("#000000"), ass_colour("#000000"), 0, 0)
                 + ev("\\N".join(coloured)))
    run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi",
         "-i", f"color=c=0x121212:s={W}x{H}",
         "-vf", f"noise=alls=16:allf=t+u,ass={a}",
         "-frames:v", "1", str(dst)])


PRESETS = [
    ("SLAB", "guards \u00b7 attitude tracks", slab),
    ("CUTOUT", "devotional \u00b7 hindi", cutout),
    ("TAPE", "love and technology", tape),
    ("INK", "69 \u00b7 relationships", ink),
    ("HAZE", "leaf and let leaf", haze),
    ("POP", "tamil \u00b7 loud and young", pop),
]


def sheet(frames: list[tuple[str, str, Path]]) -> Path:
    from PIL import Image, ImageDraw, ImageFont
    cw, ch, bar, gap = 640, 360, 34, 10
    cols, rows = 2, 3
    sw = cols * cw + (cols + 1) * gap
    sh = rows * (ch + bar) + (rows + 1) * gap
    out = Image.new("RGB", (sw, sh), (14, 14, 14))
    d = ImageDraw.Draw(out)
    bold = ImageFont.truetype(autofit.FONT_FILES["Archivo Black"], 19)
    small = ImageFont.truetype(autofit.FONT_FILES["DejaVu Sans"], 14)
    for i, (name, use, path) in enumerate(frames):
        x = gap + (i % cols) * (cw + gap)
        y = gap + (i // cols) * (ch + bar + gap)
        d.text((x + 2, y + 6), name, font=bold, fill=(255, 255, 255))
        d.text((x + 10 + d.textlength(name, font=bold), y + 11), use,
               font=small, fill=(150, 150, 150))
        out.paste(Image.open(path).convert("RGB").resize((cw, ch)),
                  (x, y + bar))
    p = OUT / "STYLES.jpg"
    out.save(p, quality=92)
    return p


if __name__ == "__main__":
    frames = []
    for name, use, fn in PRESETS:
        dst = TMP / f"{name.lower()}.png"
        fn(dst)
        print(f"  {name:8} {use}")
        frames.append((name, use, dst))
    p = sheet(frames)
    from PIL import Image
    print(p, Image.open(p).size)
