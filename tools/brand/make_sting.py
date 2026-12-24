#!/usr/bin/env python3
"""Build the AIMTV animated idents -- the stings that top and tail videos.

Two 2.5s films at 1920x1080: an opener that powers the receiver on and lands
the logo, and a closer that lands the logo and the address. Both carry a
synthesised sonic signature (a brass swell over a CRT thump) so the channel
has a sound of its own without spending song credits on one.

Frames are drawn as SVG and rasterised, which keeps the wordmark vector all
the way to the pixel and means the ident can be re-cut at any size later.
"""
import math
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from make_idents import (BRASS, CABINET, DIM, PADMINI, PAPER, SAFFRON,  # noqa
                         DISPLAY, MONO, logo_at)

HERE = Path(__file__).resolve().parent
OUT = HERE / "out"
OUT.mkdir(exist_ok=True)
W, H, FPS, DUR = 1920, 1080, 30, 2.5
N = int(FPS * DUR)


def ease(x: float) -> float:
    """Cubic ease-out. Motion that decelerates reads as weight."""
    return 1 - (1 - x) ** 3


def clamp01(x: float) -> float:
    return 0.0 if x < 0 else 1.0 if x > 1 else x


def seg(t, a, b) -> float:
    """Progress through the window a..b, clamped."""
    return clamp01((t - a) / (b - a)) if b > a else (1.0 if t >= b else 0.0)


def frame_svg(t: float, closing: bool) -> str:
    """One frame at time t in seconds."""
    g = []
    # --- CRT power-on: the picture unsqueezes vertically out of a line ----
    open_p = ease(seg(t, 0.10, 0.62))
    vis = max(0.004, open_p)
    g.append(f'<rect width="{W}" height="{H}" fill="#000"/>')
    g.append(
        '<defs><radialGradient id="warm" cx="50%" cy="-10%" r="95%">'
        '<stop offset="0%" stop-color="#322216"/>'
        f'<stop offset="60%" stop-color="{CABINET}"/>'
        '<stop offset="100%" stop-color="#0b0705"/></radialGradient>'
        '<filter id="glow" x="-60%" y="-60%" width="220%" height="220%">'
        '<feGaussianBlur stdDeviation="22"/></filter>'
        '<pattern id="scan" width="4" height="4" patternUnits="userSpaceOnUse">'
        '<rect width="4" height="2" fill="#000"/></pattern></defs>')

    g.append(f'<g transform="translate(0,{H / 2}) scale(1,{vis:.5f}) '
             f'translate(0,{-H / 2})">')
    g.append(f'<rect width="{W}" height="{H}" fill="url(#warm)"/>')

    # --- logo ------------------------------------------------------------
    lp = ease(seg(t, 0.55, 1.15))
    if lp > 0:
        lw = W * 0.30
        s = lw / 312
        # rises a little as it fades in; stops dead rather than drifting
        dy = (1 - lp) * H * 0.035
        x = W / 2 - lw / 2
        y = H * (0.40 if closing else 0.42) + dy
        g.append(f'<g opacity="{lp:.3f}">')
        g.append(logo_at(x, y, s, PADMINI, 0.30 * lp))   # bloom behind
        g.append(f'</g>')
        g.append(f'<g opacity="{lp:.3f}" filter="url(#glow)">'
                 f'{logo_at(x, y, s, PADMINI, 0.5 * lp)}</g>')
        g.append(f'<g opacity="{lp:.3f}">{logo_at(x, y, s, PADMINI)}</g>')

    # --- brass rail draws across ------------------------------------------
    rp = ease(seg(t, 0.95, 1.60))
    if rp > 0:
        rw = W * 0.52 * rp
        ry = H * 0.615
        g.append(f'<rect x="{W / 2 - rw / 2}" y="{ry}" width="{rw}" height="2" '
                 f'fill="{BRASS}" opacity="0.85"/>')

    # --- strapline / address ----------------------------------------------
    tp = ease(seg(t, 1.25, 1.85))
    if tp > 0:
        label = "AIMTV.PAGES.DEV" if closing else "TELEVISION FROM A FUTURE THAT REMEMBERS US"
        fs = H * (0.040 if closing else 0.036)
        if closing:
            g.append(f'<text x="{W / 2}" y="{H * 0.695}" font-family="{MONO}" '
                     f'font-size="{fs}" fill="{PADMINI}" text-anchor="middle" '
                     f'letter-spacing="{fs * 0.22:.1f}" opacity="{tp:.3f}">'
                     f'{label}</text>')
        else:
            g.append(f'<text x="{W / 2}" y="{H * 0.700}" font-family="{DISPLAY}" '
                     f'font-size="{fs * 1.25}" fill="{PAPER}" text-anchor="middle" '
                     f'opacity="{tp:.3f}">{label}</text>')

    # --- on-air pip, breathing --------------------------------------------
    pp = seg(t, 1.45, 1.70)
    if pp > 0:
        a = 0.55 + 0.45 * math.sin(t * 7.0)
        g.append(f'<circle cx="{W / 2}" cy="{H * 0.775}" r="7" '
                 f'fill="{SAFFRON}" opacity="{pp * a:.3f}"/>')

    g.append("</g>")
    # scanlines sit above the unsqueeze so they do not stretch with it
    g.append(f'<rect width="{W}" height="{H}" fill="url(#scan)" opacity="0.05"/>')
    # the power-on flash
    fl = max(0.0, 1.0 - seg(t, 0.0, 0.28)) * 0.5
    if fl > 0.01:
        g.append(f'<rect width="{W}" height="{H}" fill="#fff" opacity="{fl:.3f}"/>')
    return "".join(g)


def sonic(path: Path, closing: bool) -> None:
    """A brass swell over a soft thump. Synthesised, so it is ours outright."""
    sr = 48000
    n = int(sr * DUR)
    t = np.arange(n) / sr
    a = np.zeros(n)

    # CRT thump at the power-on
    th = np.exp(-t * 26) * np.sin(2 * np.pi * 58 * t)
    a += 0.55 * th

    # brass swell: a stack of harmonics rising to the logo landing
    base = 146.83 if closing else 110.0            # D3 / A2
    env = np.clip((t - 0.45) / 0.55, 0, 1) ** 1.5
    env *= np.exp(-np.clip(t - 1.3, 0, None) * 1.6)
    for k, amp in ((1, 1.0), (2, 0.45), (3, 0.22), (4, 0.10), (6, 0.05)):
        a += 0.20 * amp * env * np.sin(2 * np.pi * base * k * t)

    # a bright tick as the rail lands
    tick = np.exp(-np.clip(t - 1.0, 0, None) * 38) * (t > 1.0)
    a += 0.18 * tick * np.sin(2 * np.pi * 2100 * t)

    a *= np.clip((DUR - t) / 0.45, 0, 1)           # tail out
    a = np.tanh(a * 1.2) * 0.72
    pcm = (a * 32767).astype("<i2")
    raw = path.with_suffix(".raw")
    raw.write_bytes(pcm.tobytes())
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "s16le", "-ar", str(sr),
                    "-ac", "1", "-i", str(raw), "-ac", "2", str(path)], check=True)
    raw.unlink()


def build(name: str, closing: bool) -> Path:
    work = OUT / f"_{name}"
    if work.exists():
        shutil.rmtree(work)
    work.mkdir()
    for i in range(N):
        t = i / FPS
        (work / f"f{i:04d}.svg").write_text(
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" '
            f'viewBox="0 0 {W} {H}">{frame_svg(t, closing)}</svg>')
        subprocess.run(["rsvg-convert", "-w", str(W), "-h", str(H), "-o",
                        str(work / f"f{i:04d}.png"), str(work / f"f{i:04d}.svg")],
                       check=True)
        (work / f"f{i:04d}.svg").unlink()

    wav = work / "s.wav"
    sonic(wav, closing)
    out = OUT / f"{name}.mp4"
    subprocess.run([
        "ffmpeg", "-y", "-v", "error",
        "-framerate", str(FPS), "-i", str(work / "f%04d.png"),
        "-i", str(wav),
        "-c:v", "libx264", "-preset", "slow", "-crf", "17",
        "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k",
        "-shortest", str(out)], check=True)
    shutil.rmtree(work)
    return out


if __name__ == "__main__":
    for nm, cl in (("ident-open", False), ("ident-close", True)):
        p = build(nm, cl)
        print(f"  {p.name:18} {p.stat().st_size // 1024:5d} KB")
