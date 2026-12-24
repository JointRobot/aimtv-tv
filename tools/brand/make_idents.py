#!/usr/bin/env python3
"""Generate the AIMTV brand idents: Facebook profile, cover, and feed cards.

The marks are the site's own: the wordmark is lifted verbatim from
site/index.html as vector paths, so it is the real logo rather than a
lookalike set in whatever font happened to be installed. Colours come from the
:root block of the same file. Supporting text uses Anton, which is the nearest
installed relative of the site's Big Shoulders Display 900.
"""
import re
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
SITE = HERE.parent.parent / "site"
OUT = HERE / "out"
OUT.mkdir(exist_ok=True)

# --- palette, straight from the site's custom properties -------------------
CABINET = "#16110c"
PANEL = "#211913"
BRASS = "#c8962e"
PADMINI = "#f2c230"
DUSK = "#3b2450"
SAFFRON = "#e8622c"
CRT = "#7fd6a0"
PAPER = "#f3e9d2"
DIM = "#a89a80"

DISPLAY = "Anton"
MONO = "DejaVu Sans Mono"
# DejaVu has no Devanagari and renders it as tofu. FreeSans is the only
# installed face that forms the conjuncts correctly (न्द in हिन्दी).
DEVA = "FreeSans"


def has_deva(s: str) -> bool:
    return any("\u0900" <= ch <= "\u097f" for ch in s)


def wordmark() -> str:
    """The AIMTV logo group from the live site. Drawn in a 312x100 box."""
    s = (SITE / "index.html").read_text()
    i = s.find('<g class="logo">')
    depth, j = 0, i
    while True:
        m = re.compile(r"</?g\b").search(s, j)
        if not m:
            break
        if s[m.start():m.start() + 2] == "<g":
            depth += 1
        else:
            depth -= 1
            if depth == 0:
                j = m.end() + 1
                break
        j = m.end()
    return s[i:j]


LOGO = wordmark()


def logo_at(x, y, scale, fill=PADMINI, opacity=1.0) -> str:
    """Place the wordmark, recoloured. The source paths carry their own fill,
    so it is overridden on the group and stripped from the paths."""
    body = re.sub(r'fill="#[0-9a-fA-F]{6}"', "", LOGO)
    body = body.replace('<g class="logo">', "").replace("</g>", "")
    return (f'<g transform="translate({x},{y}) scale({scale})" '
            f'fill="{fill}" opacity="{opacity}">{body}</g>')


def scanlines(w, h, step=4, opacity=0.055) -> str:
    """The CRT texture the site leans on. A pattern, not thousands of rects."""
    return (
        f'<defs><pattern id="scan" width="{step}" height="{step}" '
        f'patternUnits="userSpaceOnUse">'
        f'<rect width="{step}" height="{step / 2}" fill="#000"/></pattern></defs>'
        f'<rect width="{w}" height="{h}" fill="url(#scan)" opacity="{opacity}"/>')


def glow_defs() -> str:
    return (
        '<defs>'
        '<radialGradient id="warm" cx="50%" cy="-8%" r="95%">'
        f'<stop offset="0%" stop-color="#2f2015"/>'
        f'<stop offset="62%" stop-color="{CABINET}"/>'
        f'<stop offset="100%" stop-color="#0d0906"/></radialGradient>'
        '<filter id="soft" x="-40%" y="-40%" width="180%" height="180%">'
        '<feGaussianBlur stdDeviation="14"/></filter>'
        '</defs>')


def render(name: str, svg: str, w: int, h: int) -> Path:
    src = OUT / f"{name}.svg"
    png = OUT / f"{name}.png"
    src.write_text(
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" '
        f'viewBox="0 0 {w} {h}">{svg}</svg>')
    subprocess.run(["rsvg-convert", "-w", str(w), "-h", str(h),
                    "-o", str(png), str(src)], check=True)
    src.unlink()
    return png


def mono(x, y, text, size, fill=DIM, anchor="middle", spacing=0.22, weight=400):
    if has_deva(text):
        # Devanagari needs the shaping font, and letter-spacing breaks the
        # conjuncts apart, so it is set solid.
        return (f'<text x="{x}" y="{y}" font-family="{DEVA}" '
                f'font-size="{size * 1.15}" fill="{fill}" '
                f'text-anchor="{anchor}">{text}</text>')
    return (f'<text x="{x}" y="{y}" font-family="{MONO}" font-size="{size}" '
            f'font-weight="{weight}" fill="{fill}" text-anchor="{anchor}" '
            f'letter-spacing="{size * spacing:.2f}">{text}</text>')


def display(x, y, text, size, fill=PAPER, anchor="middle", spacing=0.01):
    return (f'<text x="{x}" y="{y}" font-family="{DISPLAY}" font-size="{size}" '
            f'fill="{fill}" text-anchor="{anchor}" '
            f'letter-spacing="{size * spacing:.2f}">{text}</text>')


# --------------------------------------------------------------- profile
def profile(size=1024):
    c = size / 2
    r = size * 0.44
    lw = size * 0.52                      # wordmark target width
    s = lw / 312
    g = []
    g.append(glow_defs())
    g.append(f'<rect width="{size}" height="{size}" fill="url(#warm)"/>')
    # brass ring, with a soft inner glow so it reads at 40px as well as 400
    g.append(f'<circle cx="{c}" cy="{c}" r="{r}" fill="none" '
             f'stroke="{BRASS}" stroke-width="{size * 0.012}" opacity="0.9"/>')
    g.append(f'<circle cx="{c}" cy="{c}" r="{r * 0.93}" fill="none" '
             f'stroke="{BRASS}" stroke-width="{size * 0.003}" opacity="0.45"/>')
    g.append(f'<circle cx="{c}" cy="{c}" r="{r}" fill="none" stroke="{PADMINI}" '
             f'stroke-width="{size * 0.02}" opacity="0.18" filter="url(#soft)"/>')
    g.append(logo_at(c - lw / 2, c - (100 * s) / 2 - size * 0.03, s))
    # Sized to clear the ring: at 0.042 the final glyph kissed the stroke.
    g.append(mono(c, c + size * 0.17, "BOMBAI · HINDIA · 2041", size * 0.034, BRASS))
    # on-air pip
    g.append(f'<circle cx="{c}" cy="{c + size * 0.255}" r="{size * 0.011}" '
             f'fill="{SAFFRON}"/>')
    g.append(scanlines(size, size))
    return render("fb-profile", "".join(g), size, size)


# ----------------------------------------------------------------- cover
def cover(w=1640, h=856):
    """Facebook crops this hard on mobile; everything that must survive sits
    inside the centre 820x312 safe box."""
    lw = w * 0.30
    s = lw / 312
    cx = w / 2
    g = [glow_defs(), f'<rect width="{w}" height="{h}" fill="url(#warm)"/>']
    # brass rail, the site's organising line
    g.append(f'<rect x="0" y="{h * 0.70}" width="{w}" height="2" fill="{BRASS}" '
             f'opacity="0.55"/>')
    g.append(f'<rect x="0" y="{h * 0.70 + 6}" width="{w}" height="1" '
             f'fill="{BRASS}" opacity="0.25"/>')
    g.append(logo_at(cx - lw / 2, h * 0.30, s))
    g.append(display(cx, h * 0.60, "TELEVISION FROM A FUTURE THAT REMEMBERS US",
                     h * 0.055, PAPER))
    g.append(mono(cx, h * 0.79, "LIVE 24/7   ·   AIMTV.PAGES.DEV", h * 0.035, PADMINI))
    g.append(f'<circle cx="{cx - w * 0.138}" cy="{h * 0.783}" r="5" fill="{SAFFRON}"/>')
    g.append(scanlines(w, h))
    return render("fb-cover", "".join(g), w, h)


# ------------------------------------------------------------ feed cards
def card(name, kicker, title, sub, accent, size=1080):
    lw = size * 0.22
    s = lw / 312
    g = [glow_defs(), f'<rect width="{size}" height="{size}" fill="url(#warm)"/>']
    # A wash of the accent so each album reads as its own channel. A blurred
    # ellipse showed its own edge as a grey oval; a gradient that fades to
    # nothing has no edge to show.
    g.append(f'<defs><radialGradient id="wash" cx="50%" cy="44%" r="62%">'
             f'<stop offset="0%" stop-color="{accent}" stop-opacity="0.30"/>'
             f'<stop offset="55%" stop-color="{accent}" stop-opacity="0.10"/>'
             f'<stop offset="100%" stop-color="{accent}" stop-opacity="0"/>'
             f'</radialGradient></defs>'
             f'<rect width="{size}" height="{size}" fill="url(#wash)"/>')
    g.append(f'<rect x="{size * 0.07}" y="{size * 0.07}" '
             f'width="{size * 0.86}" height="{size * 0.86}" fill="none" '
             f'stroke="{BRASS}" stroke-width="1.5" opacity="0.4"/>')
    g.append(logo_at(size * 0.5 - lw / 2, size * 0.135, s, PADMINI))
    g.append(mono(size * 0.5, size * 0.325, kicker, size * 0.028, BRASS))

    words = title.split()
    lines, cur = [], ""
    for wd in words:
        if len((cur + " " + wd).strip()) <= 15:
            cur = (cur + " " + wd).strip()
        else:
            lines.append(cur)
            cur = wd
    lines.append(cur)
    fs = size * (0.125 if len(lines) <= 2 else 0.095)
    y = size * 0.52 - (len(lines) - 1) * fs * 0.45
    for ln in lines:
        g.append(display(size * 0.5, y, ln.upper(), fs, PAPER))
        y += fs * 0.95

    g.append(mono(size * 0.5, size * 0.775, sub, size * 0.027, DIM))
    g.append(f'<rect x="{size * 0.38}" y="{size * 0.83}" width="{size * 0.24}" '
             f'height="1.5" fill="{accent}" opacity="0.8"/>')
    g.append(mono(size * 0.5, size * 0.895, "AIMTV.PAGES.DEV", size * 0.026, PADMINI))
    g.append(scanlines(size, size))
    return render(name, "".join(g), size, size)


CARDS = [
    ("ident-channel", "CHANNEL IDENT", "Television from a future that remembers us",
     "LIVE 24/7 FROM BOMBAI, HINDIA", BRASS),
    ("ident-score", "ALBUM · SCORE", "Score",
     "INSTRUMENTALS AND SOUNDTRACK CUES", CRT),
    ("ident-katha", "ALBUM · KATHA", "Katha",
     "DEVOTIONAL STORIES, TOLD IN SONG", SAFFRON),
    ("ident-69", "ALBUM · 69", "69", "A REAL WORLD STORY", DUSK),
    ("ident-leaf", "ALBUM · LEAF AND LET LEAF", "Leaf and Let Leaf",
     "GREEN SONGS FOR A GREY CITY", CRT),
    ("ident-guards", "ALBUM · OLD GUARDS", "Old Guards",
     "THE ONES WHO WERE HERE FIRST", BRASS),
    ("ident-regional", "ALBUM · REGIONAL", "Regional",
     "TAMIL AND THE LANGUAGES OF HOME", SAFFRON),
    ("ident-love", "ALBUM · LOVE AND TECHNOLOGY", "Love and Technology",
     "MACHINES THAT LEARNED TO WANT", DUSK),
    ("ident-hindi", "ALBUM · HINDI", "Hindi", "हिन्दी में, भविष्य से", PADMINI),
]


if __name__ == "__main__":
    made = [profile(), cover()]
    for args in CARDS:
        made.append(card(*args))
    for p in made:
        print(f"  {p.name:22} {p.stat().st_size // 1024:5d} KB")
