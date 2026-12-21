#!/usr/bin/env python3
"""Render the Static album, resumably. Same .part discipline as batch.py."""
import json, sys, time
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import render_static as RS

tracks = json.loads((HERE / "static_album.json").read_text())
done = skipped = 0
for t in tracks:
    slug = "".join(c for c in t["title"].lower() if c.isalnum() or c == " ").strip().replace(" ", "-")
    out = RS.OUT / f"static-{slug}.mp4"
    if out.is_file() and out.stat().st_size > 500_000:
        print(f"  have    {t['title']}")
        skipped += 1
        continue
    s = time.time()
    RS.render(t, 1920, 1080, "veryfast", 26)
    print(f"      done in {time.time()-s:.0f}s  {out.stat().st_size/1024**2:.0f} MB")
    done += 1
print(f"\n  rendered {done}, already had {skipped}, of {len(tracks)}")
