#!/usr/bin/env python3
"""Render a Short per track, resumably."""
import json, sys, time
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import render_short as RS, render_v2 as R

songs = json.loads((HERE / "songs.json").read_text())
for s in songs:
    mm, ss = s["d"].split(":"); s["secs"] = int(mm)*60 + int(ss)
todo = [s for s in songs if s["lyrics"]]
done = skipped = 0
for s in todo:
    out = RS.OUT / f"{R.slug_of(s)}-short.mp4"
    if out.is_file() and out.stat().st_size > 300_000:
        skipped += 1; continue
    t = time.time()
    RS.render(s, "veryfast", 24)
    print(f"      {time.time()-t:.0f}s  {out.stat().st_size/1024**2:.0f} MB")
    done += 1
print(f"\n  rendered {done}, already had {skipped}, of {len(todo)}")
