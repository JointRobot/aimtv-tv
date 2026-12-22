#!/usr/bin/env python3
"""Align every Katha lyric file against its audio, resumably.

Run on the render box: the model download needs network, and the transcribe
is the slow part, so it wants the cores.
"""
import json, os, subprocess, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
LYR = HERE / "lyrics"
MUS = HERE.parent.parent / "site" / "music"
OUT = HERE / "timings"


def main() -> None:
    model = sys.argv[1] if len(sys.argv) > 1 else "small"
    OUT.mkdir(parents=True, exist_ok=True)
    jobs = sorted(LYR.glob("*.txt"))
    print(f"  {len(jobs)} songs, model={model}, {os.cpu_count()} cores",
          flush=True)
    ok = fail = skip = 0
    for f in jobs:
        key = f.stem
        dest = OUT / f"{key}.json"
        if dest.is_file() and dest.stat().st_size > 50:
            skip += 1
            continue
        audio = MUS / f"{key}.mp3"
        if not audio.is_file():
            print(f"  NO AUDIO {key}", flush=True)
            fail += 1
            continue
        t0 = time.time()
        r = subprocess.run(
            [sys.executable, str(HERE / "align_lyrics.py"), str(audio), str(f),
             "--model", model, "--threads", str(max(2, (os.cpu_count() or 4) // 2)),
             "--out", str(dest)],
            capture_output=True, text=True)
        if r.returncode != 0:
            print(f"  FAIL {key}: {r.stderr.strip().splitlines()[-1][:120]}",
                  flush=True)
            fail += 1
            continue
        rows = json.loads(dest.read_text())
        print(f"  ok   {key}  {len(rows):3} lines  {time.time()-t0:5.0f}s  "
              f"{r.stderr.strip().splitlines()[-1][-46:]}", flush=True)
        ok += 1
    print(f"\n  aligned {ok}, failed {fail}, already had {skip}")


if __name__ == "__main__":
    main()
