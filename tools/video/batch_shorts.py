#!/usr/bin/env python3
"""Render a Short per track, resumably, several at a time.

FFmpeg's filter stage here (avectorscope + ass + gblur) is effectively
single-threaded, so one render never uses more than about 2.5 cores no matter
how many the machine has. Running several renders side by side is what
actually uses a 16-core box. Concurrency defaults to cores//3, which keeps
each job's ~2.5 threads fed without oversubscribing.
"""
import argparse, json, os, sys, time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import render_short as RS, render_v2 as R


def one(song: dict) -> tuple[str, float, float, str]:
    """Render a single Short. Returns (title, seconds, MB, error)."""
    t = time.time()
    try:
        out = RS.render(song, "veryfast", 24)
    except SystemExit as e:                     # render() raises this on failure
        return song["t"], time.time() - t, 0.0, str(e)
    except Exception as e:
        return song["t"], time.time() - t, 0.0, f"{type(e).__name__}: {e}"
    return song["t"], time.time() - t, out.stat().st_size / 1024**2, ""


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--jobs", type=int, default=0, help="0 = cores//3")
    a = ap.parse_args()
    jobs = a.jobs or max(1, (os.cpu_count() or 2) // 3)

    songs = json.loads((HERE / "songs.json").read_text())
    for s in songs:
        mm, ss = s["d"].split(":")
        s["secs"] = int(mm) * 60 + int(ss)

    todo, skipped = [], 0
    for s in (x for x in songs if x["lyrics"]):
        out = RS.OUT / f"{R.slug_of(s)}-short.mp4"
        if out.is_file() and out.stat().st_size > 300_000:
            skipped += 1
            continue
        todo.append(s)

    RS.OUT.mkdir(parents=True, exist_ok=True)
    print(f"  shorts: {len(todo)} to render, {skipped} already done, "
          f"{jobs} at a time on {os.cpu_count()} cores", flush=True)

    done = failed = 0
    t0 = time.time()
    with ProcessPoolExecutor(max_workers=jobs) as ex:
        futs = {ex.submit(one, s): s for s in todo}
        for f in as_completed(futs):
            title, secs, mb, err = f.result()
            if err:
                failed += 1
                print(f"  FAIL  {title[:30]:32} {secs:5.0f}s  {err}", flush=True)
            else:
                done += 1
                print(f"  ok    {title[:30]:32} {secs:5.0f}s  {mb:5.1f} MB "
                      f"[{done + failed}/{len(todo)}]", flush=True)

    print(f"\n  rendered {done}, failed {failed}, already had {skipped}, "
          f"of {len(todo) + skipped} in {(time.time()-t0)/60:.1f} min")
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
