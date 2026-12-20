#!/usr/bin/env python3
"""
Fit each lyric line to a target box so the type is the visual.

The old renderer used one fixed font size, so a three-word line and a nine-word
line looked equally small. Here every line is measured and sized to fill the same
box: short lines become huge, long lines wrap and stay large. That is what makes
it read as a typography video rather than subtitles over a picture.

Text is measured with the real TTF through Pillow, then the chosen size is written
into the ASS line, so measurement and rendering agree.
"""

from __future__ import annotations

from functools import lru_cache
import json
import subprocess
from pathlib import Path
from PIL import ImageFont

_LOCAL = Path.home() / ".fonts"


def _pick(*candidates: str) -> str:
    """Prefer a font installed beside this tooling, else the system copy.

    The sandbox and the stream box keep these faces in different places, and
    the calibration below measures real files, so the path has to resolve on
    whichever machine is running.
    """
    for c in candidates:
        if Path(c).is_file():
            return c
        local = _LOCAL / Path(c).name
        if local.is_file():
            return str(local)
    return candidates[-1]


FONT_FILES = {
    "Anton": _pick("/usr/share/fonts/truetype/google-fonts/ofl/anton/Anton-Regular.ttf"),
    "Liberation Sans Narrow": _pick("/usr/share/fonts/truetype/liberation/LiberationSansNarrow-Regular.ttf"),
    "Archivo Black": _pick("/usr/share/fonts/truetype/google-fonts/ofl/archivoblack/ArchivoBlack-Regular.ttf"),
    "Inter Display Black": "/usr/share/fonts/opentype/inter/InterDisplay-Black.otf",
    "Inter Display Thin": "/usr/share/fonts/opentype/inter/InterDisplay-Thin.otf",
    "TeX Gyre Heros Cn": "/usr/share/texmf/fonts/opentype/public/tex-gyre/texgyreheroscn-regular.otf",
    "FreeSerif": _pick("/usr/share/fonts/truetype/freefont/FreeSerif.ttf"),
    "DejaVu Sans": "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "Caveat": _pick("/usr/local/share/fonts/hand/caveat.ttf"),
    "Permanent Marker": _pick("/usr/local/share/fonts/hand/permanent-marker.ttf"),
    "Nothing You Could Do": "/usr/local/share/fonts/hand/nothing-you-could-do.ttf",
    "Montserrat": _pick("/usr/share/fonts/truetype/google-fonts/ofl/montserrat/Montserrat[wght].ttf"),
}

# ASS applies its own line spacing; this approximates it for height fitting.
LINE_SPACING = 1.14

# ASS "Fontsize" is not the em size. libass scales it by each font's own
# ascent/descent metrics, so the same nominal size renders very differently
# per family (Anton lands at ~57% of what Pillow measures, Liberation ~88%).
# Measuring once per family and caching the ratio is the only way the box
# maths above translates into what libass actually draws.
_CAL_PATH = Path(__file__).parent / "_fontcal.json"
_PROBE = "HAMBURGEFONSIV"


def line_scale(font: str) -> float:
    """Rendered line advance per unit of ASS Fontsize, for this family.

    Calibrating width alone is not enough: the same metrics that make libass
    render Anton small horizontally make its line advance proportionally tall,
    so a two-line block overflows a box that the width maths says fits.
    Measured as the ink-height difference between a two-line and a one-line
    probe, which isolates the advance from ascender and descender overhang.
    """
    cal = _load_cal()
    key = f"{font}::line"
    if key in cal:
        return cal[key]

    def ink_h(body: str) -> float:
        ass = Path("/tmp/_cl.ass")
        ass.write_text(
            "[Script Info]\nScriptType: v4.00+\nPlayResX: 1280\nPlayResY: 720\n"
            "WrapStyle: 2\n\n[V4+ Styles]\nFormat: Name, Fontname, Fontsize, "
            "PrimaryColour, OutlineColour, BackColour, Bold, Italic, ScaleX, "
            "ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, "
            "MarginL, MarginR, MarginV, Encoding\n"
            f"Style: L,{font},100,&H00FFFFFF,&H00000000,&H00000000,0,0,100,100,"
            "0,0,1,0,0,5,10,10,10,1\n\n[Events]\nFormat: Layer, Start, End, "
            "Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
            "Dialogue: 0,0:00:00.00,0:00:10.00,L,,0,0,0,,"
            f"{{\\an5\\pos(640,360)}}{body}\n")
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi",
                        "-i", "color=c=black:s=1280x720", "-vf", f"ass={ass}",
                        "-frames:v", "1", "/tmp/_cl.png"], check=True)
        import numpy as np
        from PIL import Image
        im = np.array(Image.open("/tmp/_cl.png").convert("L"))
        rows = np.where(im.max(axis=1) > 40)[0]
        return float(rows.max() - rows.min()) if len(rows) else 0.0

    one, two = ink_h(_PROBE), ink_h(_PROBE + "\\N" + _PROBE)
    adv = (two - one) / 100.0
    if not (0.4 < adv < 3.0):
        return 1.2
    cal[key] = round(adv, 4)
    _CAL_PATH.write_text(json.dumps(cal, indent=1, sort_keys=True))
    return cal[key]


def _load_cal() -> dict:
    try:
        return json.loads(_CAL_PATH.read_text())
    except Exception:
        return {}


def ass_scale(font: str) -> float:
    """Rendered width per unit of Pillow-measured width, for this family."""
    cal = _load_cal()
    if font in cal:
        return cal[font]
    path = FONT_FILES.get(font, FONT_FILES["DejaVu Sans"])
    ass = Path("/tmp/_cal.ass")
    ass.write_text(
        "[Script Info]\nScriptType: v4.00+\nPlayResX: 1280\nPlayResY: 720\n"
        "WrapStyle: 2\n\n[V4+ Styles]\nFormat: Name, Fontname, Fontsize, "
        "PrimaryColour, OutlineColour, BackColour, Bold, Italic, ScaleX, "
        "ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, "
        "MarginL, MarginR, MarginV, Encoding\n"
        f"Style: L,{font},100,&H00FFFFFF,&H00000000,&H00000000,0,0,100,100,0,"
        "0,1,0,0,5,10,10,10,1\n\n[Events]\nFormat: Layer, Start, End, Style, "
        "Name, MarginL, MarginR, MarginV, Effect, Text\n"
        "Dialogue: 0,0:00:00.00,0:00:10.00,L,,0,0,0,,"
        f"{{\\an5\\pos(640,360)}}{_PROBE}\n")
    png = "/tmp/_cal.png"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi",
                    "-i", "color=c=black:s=1280x720", "-vf", f"ass={ass}",
                    "-frames:v", "1", png], check=True)
    import numpy as np
    from PIL import Image
    im = np.array(Image.open(png).convert("L"))
    cols = np.where(im.max(axis=0) > 40)[0]
    rendered = float(cols.max() - cols.min()) if len(cols) else 0.0
    # Compare ink extent to ink extent. measure() returns advance width,
    # which includes side bearings libass's rendered extent does not, so
    # mixing the two silently oversizes every line.
    box = ImageFont.truetype(path, 100).getbbox(_PROBE)
    measured = float(box[2] - box[0])
    ratio = rendered / measured if measured else 1.0
    if not (0.2 < ratio < 2.0):          # probe failed; don't poison the cache
        return 1.0
    cal[font] = round(ratio, 4)
    _CAL_PATH.write_text(json.dumps(cal, indent=1, sort_keys=True))
    return cal[font]


@lru_cache(maxsize=256)
def _font(path: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(path, size)


@lru_cache(maxsize=8192)
def measure(path: str, size: int, text: str) -> float:
    """Ink width, not advance width.

    The libass calibration is measured from rendered ink, so fitting against
    advance width (which carries side bearings and any trailing space) mixes
    two different measurements and leaves every line short of the box.
    """
    box = _font(path, size).getbbox(text)
    return float(box[2] - box[0])


# Words a line should not end on — breaking here reads as a stumble.
_WEAK_TAIL = {
    "a", "an", "the", "and", "or", "but", "of", "to", "in", "on", "at", "for",
    "with", "my", "your", "his", "her", "its", "our", "their", "i", "you", "we",
    "is", "was", "be", "like", "that", "this", "so", "if", "it",
}


def _break_cost(words: list[str], cut: int, target: float) -> float:
    """Lower is better. Punctuation is a gift; weak tails are a penalty."""
    left = " ".join(words[:cut])
    imbalance = abs(len(left) - target) / max(target, 1)
    cost = imbalance * 1.0
    tail = words[cut - 1].rstrip('"\u2019\')')
    if tail.endswith((",", ".", "!", "?", ":", ";", "\u2014", "-")):
        cost -= 0.55                     # strong, natural break
    if tail.lower().strip(",.!?:;") in _WEAK_TAIL:
        cost += 0.60                     # don't strand a preposition or article
    return cost


def wrap_into(words: list[str], parts: int) -> list[str]:
    """Split words into `parts` lines, breaking where the phrasing allows.

    Balance alone gives technically even lines that read badly — "I flex real /
    skin, I flex control" splits a phrase in half. Scoring candidate break points
    by punctuation and weak trailing words keeps the sense intact, which matters
    a great deal when the words are the whole visual.
    """
    if parts <= 1:
        return [" ".join(words)]
    if parts > len(words):
        parts = len(words)

    total = sum(len(w) for w in words) + len(words) - 1
    target = total / parts

    # Recursive best-split; the catalogue's lines are short so this is cheap.
    def split(ws: list[str], n: int) -> list[str]:
        if n <= 1 or len(ws) <= 1:
            return [" ".join(ws)]
        tgt = (sum(len(w) for w in ws) + len(ws) - 1) / n
        best, best_cost = None, float("inf")
        for cut in range(1, len(ws) - (n - 2)):
            if len(ws) - cut < n - 1:
                break
            c = _break_cost(ws, cut, tgt)
            if c < best_cost:
                best, best_cost = cut, c
        cut = best or max(1, len(ws) // n)
        return [" ".join(ws[:cut])] + split(ws[cut:], n - 1)

    lines = split(words, parts)
    while len(lines) < parts:
        lines.append("")
    return lines[:parts]


def fit(text: str, font: str, box_w: float, box_h: float,
        max_size: int, min_size: int = 20, max_lines: int = 3) -> tuple[list[str], int]:
    """Return (lines, font_size) that best fills the box.

    Tries each line count and keeps whichever yields the largest type.
    """
    path = FONT_FILES.get(font, FONT_FILES["DejaVu Sans"])
    words = text.split()
    if not words:
        return [text], min_size

    best_lines, best_size = [text], min_size
    for parts in range(1, min(max_lines, len(words)) + 1):
        lines = wrap_into(words, parts)
        if any(not l for l in lines):
            continue
        # Width-limited size: measure at a reference size and scale linearly.
        ref = 100
        widest = max(measure(path, ref, l) for l in lines)
        if widest <= 0:
            continue
        by_width = int(box_w / widest * ref)
        # Height limit measured in real rendered line advance, not an assumed
        # multiplier -- see line_scale().
        by_height = int(box_h * ass_scale(font) / (parts * line_scale(font)))
        size = min(by_width, by_height, max_size)
        if size > best_size:
            best_lines, best_size = lines, size

    size = max(best_size, min_size)
    return best_lines, max(int(round(size / ass_scale(font))), min_size)


def ass_block(lines: list[str]) -> str:
    return "\\N".join(lines)
