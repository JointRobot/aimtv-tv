#!/usr/bin/env python3
"""Render the whole catalogue, resumably.

Writes each track to a .part file and renames on success, so a run that is
cut short never leaves a truncated mp4 that a later run would mistake for
finished work. Two workers: the box has two cores and a single render leaves
one of them idle through the filter graph.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
WORK = Path(os.environ.get("AIMTV_WORK", HERE))
OUT = WORK / "videos"
BUDGET = float(sys.argv[1]) if len(sys.argv) > 1 else 540.0

songs = json.load(open(WORK / "songs.json", encoding="utf-8"))
for s in songs:
    mm, ss = s["d"].split(":")
    s["seconds"] = int(mm) * 60 + int(ss)
albums = json.load(open(WORK / "albums.json", encoding="utf-8"))

sys.path.insert(0, str(WORK))
import render_v2

def album_of(title):
    for k, v in albums.items():
        if title in v:
            return k
    return "guards"

# Shortest first: more finished videos sooner, and a part-run wastes less.
todo = sorted(songs, key=lambda s: s["seconds"])
started = time.time()
done, skipped, failed = [], [], []

def one(song):
    at = "".join(c for c in song["t"] if c.isascii() and (c.isalnum() or c in "-_ "))
    slug = at.strip().replace(" ", "-").lower().strip("-")
    name = slug if len(slug) >= 3 else song["k"]
    final = OUT / f"{name}.mp4"
    if final.is_file() and final.stat().st_size > 200_000:
        skipped.append(name)
        return
    if time.time() - started + song["seconds"] * 2.8 > BUDGET:
        return                      # not enough budget left to finish cleanly
    style = render_v2.ALBUM_STYLE.get(album_of(song["t"]), "SLAB")
    t = time.time()
    try:
        render_v2.render(song, style, 1920, 1080, "veryfast", 21)
        done.append((name, style, time.time() - t))
    except SystemExit as e:
        failed.append((name, str(e)))

with ThreadPoolExecutor(max_workers=2) as pool:
    list(pool.map(one, todo))

for n, st, el in done:
    print(f"  done     {n:34} {st:7} {el:5.0f}s")
for n, e in failed:
    print(f"  FAILED   {n:34} {e}")
print(f"\n  rendered {len(done)}, already had {len(skipped)}, failed {len(failed)}, "
      f"remaining {len(songs)-len(done)-len(skipped)}")
